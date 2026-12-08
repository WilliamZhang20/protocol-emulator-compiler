//! The default backend: the fabric compiler for the window-switch actor chip.
//!
//! The flow's Python (standard library only) is embedded in the binary and
//! unpacked into `target/compiler`, so an installed `spatial` works anywhere:
//! `python3 build.py` lowers, places, routes, emits and checks the
//! program for [`CONTRACT`], and writes `NAME.hex`, `NAME.plan.json`,
//! `NAME.mesh.json` and `NAME.load.json` (the host's load sequence). Tests run at the mesh pins in the RTL's own runner
//! (`test/Makefile.mesh` at [`RTL_REVISION`]), inside the locked `uv`
//! environment `sim/` provides (cocotb, `simulator.rs`).
use crate::{AppResult, project::Project, simulator};
use std::{
    collections::BTreeMap,
    fs,
    hash::{DefaultHasher, Hash, Hasher},
    io::{BufRead, BufReader},
    path::{Path, PathBuf},
    process::{Command, Stdio},
};

/// The experimental chip with overlapping 2 x 2 window switches.
pub(crate) const CONTRACT: &str = "mesh_3x5_A3H_win";
/// Exact window-switch RTL revision used for the simulation runner.
pub(crate) const RTL_REVISION: &str = "4e46b44b7caf7836b6b01eab33a6aac4ff51c693";
const HARDWARE: &str = "https://github.com/WilliamZhang20/protocol-emulator.git";

// The pinned Makefile strips Verilog widths from parameters. That saturates
// the 128-bit GCELLS value when Verilator parses it as an unsized decimal.
// Override its flags with sized, shell-escaped literals instead.
fn mesh_parameter_flags(params: &serde_json::Value, sim: &str) -> AppResult<String> {
    let entries = params.as_object().ok_or("mesh params must be an object")?;
    let flag = if sim == "verilator" {
        "-G"
    } else {
        "-Pmesh_soc."
    };
    let mut result = Vec::new();
    for (key, value) in entries {
        if key.is_empty() || !key.bytes().all(|b| b.is_ascii_alphanumeric() || b == b'_') {
            return Err("invalid mesh parameter name".into());
        }
        let value = match value {
            serde_json::Value::Number(n) if n.is_u64() => n.to_string(),
            serde_json::Value::String(s)
                if s.bytes()
                    .all(|b| b.is_ascii_alphanumeric() || b == b'\'' || b == b'_')
                    && s.matches('\'').count() == 1 =>
            {
                s.replace('\'', "\\'")
            }
            _ => return Err(format!("invalid mesh parameter value for {key}").into()),
        };
        result.push(format!("{flag}{key}={value}"));
    }
    Ok(result.join(" "))
}

const FILES: [(&str, &str); 16] = [
    ("build.py", include_str!("../../backend/build.py")),
    (
        "hardware/__init__.py",
        include_str!("../../backend/hardware/__init__.py"),
    ),
    (
        "hardware/architecture.py",
        include_str!("../../backend/hardware/architecture.py"),
    ),
    (
        "hardware/targets.py",
        include_str!("../../backend/hardware/targets.py"),
    ),
    (
        "hardware/group.py",
        include_str!("../../backend/hardware/group.py"),
    ),
    (
        "hardware/overlap.py",
        include_str!("../../backend/hardware/overlap.py"),
    ),
    (
        "hardware/edge_targets.py",
        include_str!("../../backend/hardware/edge_targets.py"),
    ),
    (
        "hardware/chip_pins.py",
        include_str!("../../backend/hardware/chip_pins.py"),
    ),
    (
        "hardware/load_sequence.py",
        include_str!("../../backend/hardware/load_sequence.py"),
    ),
    (
        "lowering/__init__.py",
        include_str!("../../backend/lowering/__init__.py"),
    ),
    (
        "lowering/frontend.py",
        include_str!("../../backend/lowering/frontend.py"),
    ),
    (
        "lowering/circt_bridge.py",
        include_str!("../../backend/lowering/circt_bridge.py"),
    ),
    (
        "lowering/parallel.py",
        include_str!("../../backend/lowering/parallel.py"),
    ),
    (
        "lowering/logic.py",
        include_str!("../../backend/lowering/logic.py"),
    ),
    (
        "mapping/__init__.py",
        include_str!("../../backend/mapping/__init__.py"),
    ),
    (
        "mapping/router.py",
        include_str!("../../backend/mapping/router.py"),
    ),
];

/// A compiled program: its output files' common path (without suffix), the
/// compiler's placement report, and the source's test names.
pub(crate) struct Compiled {
    pub stem: PathBuf,
    pub report: String,
    pub tests: Vec<String>,
}

/// `stem` + `.ext`: the stem itself has dots (`main.mesh_3x5_A3G`), so
/// `Path::with_extension` would replace its last part.
pub(crate) fn suffixed(stem: &Path, ext: &str) -> PathBuf {
    let mut name = stem.as_os_str().to_owned();
    name.push(".");
    name.push(ext);
    PathBuf::from(name)
}

fn stem_name(project: &Project) -> String {
    project
        .source
        .file_stem()
        .map(|s| s.to_string_lossy().into_owned())
        .unwrap_or_else(|| "main".into())
}

/// Compile `project` into `out` (a directory). The frontend has already
/// accepted the source; failures here are the fabric's: a hardware limit
/// (proven by counting), a construct not lowered yet, or no routing found.
pub(crate) fn compile(project: &Project, out: &Path) -> AppResult<Compiled> {
    let flow = project.target().join("compiler");
    for (name, content) in FILES {
        let path = flow.join(name);
        fs::create_dir_all(path.parent().expect("module has a parent"))?;
        fs::write(path, content)?;
    }
    fs::create_dir_all(out)?;
    let stem = out.join(format!("{}.{CONTRACT}", stem_name(project)));
    let python = std::env::var_os("SPATIAL_PYTHON").unwrap_or_else(|| "python3".into());
    let output = Command::new(&python)
        .arg(flow.join("build.py"))
        .arg(CONTRACT)
        .arg(&project.source)
        .arg(&stem)
        .arg("--frontend")
        .arg(std::env::current_exe()?)
        .output()
        .map_err(|e| {
            format!(
                "cannot start python3 ({e}); the compiler's fabric flow needs Python 3.10 or newer"
            )
        })?;
    if !output.status.success() {
        let text = String::from_utf8_lossy(&output.stderr);
        let line = text
            .lines()
            .rev()
            .find(|l| l.starts_with("error: "))
            .map(|l| l.trim_start_matches("error: ").to_owned())
            .unwrap_or_else(|| text.trim().to_owned());
        return Err(format!("{CONTRACT}: {line}").into());
    }
    let plan: serde_json::Value = serde_json::from_slice(&fs::read(suffixed(&stem, "plan.json"))?)?;
    let tests = plan["tests"]
        .as_array()
        .map(|t| {
            t.iter()
                .filter_map(|x| x["name"].as_str().map(str::to_owned))
                .collect()
        })
        .unwrap_or_default();
    Ok(Compiled {
        stem,
        report: String::from_utf8_lossy(&output.stdout).into_owned(),
        tests,
    })
}

/// The RTL checkout: `SPATIAL_RTL_DIR`, or [`RTL_REVISION`] fetched once into
/// the cache.
fn hardware(status: &dyn Fn(&str)) -> AppResult<PathBuf> {
    if let Some(local) = std::env::var_os("SPATIAL_RTL_DIR") {
        let checkout = PathBuf::from(local).canonicalize()?;
        if !checkout.join("test/Makefile.mesh").is_file() {
            return Err(format!(
                "SPATIAL_RTL_DIR has no test/Makefile.mesh (the mesh runner): {}",
                checkout.display()
            )
            .into());
        }
        return Ok(checkout);
    }
    let cache = simulator::cache()?;
    let checkout = cache.join(format!("fabric-{}", &RTL_REVISION[..12]));
    if !checkout.exists() {
        status("fetching the chip's RTL (first run only)");
        let partial = cache.join("fabric.partial");
        let _ = fs::remove_dir_all(&partial);
        fs::create_dir_all(&partial)?;
        for args in [
            vec!["init", "--quiet"],
            vec!["fetch", "--quiet", "--depth=1", HARDWARE, RTL_REVISION],
            vec!["checkout", "--quiet", "--detach", "FETCH_HEAD"],
        ] {
            let ok = Command::new("git")
                .arg("-C")
                .arg(&partial)
                .args(&args)
                .status()
                .map_err(|e| format!("cannot start git ({e})"))?
                .success();
            if !ok {
                return Err(format!("`git {}` failed for the chip's RTL", args[0]).into());
            }
        }
        fs::rename(&partial, &checkout)?;
    }
    Ok(checkout)
}

/// The simulator: `SPATIAL_SIM` (icarus or verilator), else Icarus if
/// installed, else Verilator.
fn simulator_name() -> String {
    if let Ok(sim) = std::env::var("SPATIAL_SIM") {
        return sim;
    }
    let found = |tool: &str| {
        Command::new(tool)
            .arg("-V")
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .status()
            .is_ok()
    };
    if found("iverilog") {
        "icarus".into()
    } else {
        "verilator".into()
    }
}

/// `cocotb-config` beside `tool` when `tool` comes from OSS CAD Suite (its
/// bin directory also holds the suite's Python, `tabbypy3`).
fn bundled_cocotb(tool: &str) -> Option<PathBuf> {
    let path = std::env::var_os("PATH")?;
    let dir = std::env::split_paths(&path).find(|d| d.join(tool).is_file())?;
    let config = dir.join("cocotb-config");
    (config.is_file() && dir.join("tabbypy3").is_file()).then_some(config)
}

/// One test's outcome at the pins: its name and, if it failed, the first
/// failure (`line N: message`).
pub(crate) struct Outcome {
    pub name: String,
    pub failure: Option<String>,
}

/// Parse the mesh runner's lines: `NAME: test "T" passed`, `... failed: ...`
/// and `... failed (host delay N): ...` (a program with functions runs every
/// test twice).
fn outcomes(log: &str, tests: &[String]) -> Vec<Outcome> {
    let mut seen: BTreeMap<String, Option<String>> = BTreeMap::new();
    for line in log.lines() {
        let Some(at) = line.find(": test \"") else {
            continue;
        };
        let rest = &line[at + 8..];
        let Some(end) = rest.find('"') else { continue };
        let (name, tail) = (&rest[..end], &rest[end + 1..]);
        let entry = seen.entry(name.to_owned()).or_insert(None);
        if let Some(why) = tail.trim_start().strip_prefix("failed")
            && entry.is_none()
        {
            *entry = Some(why.trim_start_matches([':', ' ']).trim().to_owned());
        }
    }
    tests
        .iter()
        .filter(|t| seen.contains_key(*t))
        .map(|t| Outcome {
            name: t.clone(),
            failure: seen[t].clone(),
        })
        .collect()
}

/// Run the program's tests (or only one) at the mesh pins.
pub(crate) fn run(
    project: &Project,
    compiled: &Compiled,
    only: Option<&str>,
    status: &dyn Fn(&str),
) -> AppResult<Vec<Outcome>> {
    let rtl = hardware(status)?;
    let plan_path = suffixed(&compiled.stem, "plan.json");
    if let Some(name) = only {
        let mut plan: serde_json::Value = serde_json::from_slice(&fs::read(&plan_path)?)?;
        if let Some(tests) = plan["tests"].as_array_mut() {
            tests.retain(|t| t["name"].as_str() == Some(name));
        }
        fs::write(&plan_path, serde_json::to_vec_pretty(&plan)?)?;
    }
    let sim = simulator_name();
    // Absolute: the simulation runs make in the RTL checkout, where a
    // relative results path does not exist (cocotb then fails to write it).
    let target = project.target();
    fs::create_dir_all(&target)?;
    let target = target.canonicalize()?;
    let log_path = target.join("simulation.log");
    // A local checkout can be newer or modified; never reuse a simulator
    // binary built from different RTL or a different set of mesh parameters.
    let mut rtl_sources = fs::read_dir(rtl.join("src"))?
        .map(|entry| entry.map(|e| e.path()))
        .collect::<Result<Vec<_>, _>>()?;
    rtl_sources.retain(|path| path.extension().is_some_and(|ext| ext == "v"));
    rtl_sources.sort();
    let mut fingerprint = DefaultHasher::new();
    // Generated simulator makefiles also bake in tool and cocotb paths.
    for key in [
        "PATH",
        "VERILATOR_ROOT",
        "SPATIAL_COCOTB_CONFIG",
        "PYTHONPATH",
    ] {
        std::env::var_os(key).hash(&mut fingerprint);
    }
    for source in rtl_sources {
        source.file_name().hash(&mut fingerprint);
        fs::read(source)?.hash(&mut fingerprint);
    }
    let interface: serde_json::Value =
        serde_json::from_slice(&fs::read(suffixed(&compiled.stem, "mesh.json"))?)?;
    let mesh_flags = mesh_parameter_flags(&interface["params"], &sim)?;
    serde_json::to_vec(&interface["params"])?.hash(&mut fingerprint);
    mesh_flags.hash(&mut fingerprint);
    let build =
        simulator::cache()?.join(format!("fabric-build-{sim}-{:016x}", fingerprint.finish()));
    status("running at the chip's pins");
    // SPATIAL_COCOTB_CONFIG: a cocotb installation of the user's own instead
    // of the locked uv environment. OSS CAD Suite's simulators are wrappers
    // that set PYTHONHOME to the suite's own Python, so with its Icarus only
    // its bundled cocotb can load: use that one when it is there.
    let own = std::env::var_os("SPATIAL_COCOTB_CONFIG").or_else(|| {
        (sim == "icarus")
            .then(|| bundled_cocotb("iverilog"))
            .flatten()
            .map(Into::into)
    });
    let mut command = match &own {
        Some(_) => Command::new("make"),
        None => {
            let mut uv = simulator::uv_project(&target)?;
            uv.arg("make");
            uv
        }
    };
    let config = own
        .map(|c| c.to_string_lossy().into_owned())
        .unwrap_or_else(|| "cocotb-config".into());
    command
        .arg("-s")
        .arg("-C")
        .arg(rtl.join("test"))
        .arg("-f")
        .arg("Makefile.mesh")
        .arg(format!("SIM={sim}"))
        .arg(format!("COCOTB_CONFIG={config}"))
        .arg(format!("MESH_PARAMS={mesh_flags}"))
        .arg(format!(
            "MESH={}",
            compiled
                .stem
                .parent()
                .unwrap_or(Path::new("."))
                .canonicalize()?
                .join(compiled.stem.file_name().expect("a stem has a name"))
                .display()
        ))
        .arg(format!("SIM_BUILD={}", build.display()))
        .arg(format!(
            "COCOTB_RESULTS_FILE={}",
            target.join("results.xml").display()
        ))
        .stdout(Stdio::piped())
        .stderr(Stdio::piped());
    let mut child = command.spawn().map_err(|e| {
        format!(
            "cannot start the simulation ({e}); it needs uv (https://docs.astral.sh/uv/) and make"
        )
    })?;
    let stderr = child.stderr.take().expect("piped");
    let err_thread = std::thread::spawn(move || {
        let mut text = String::new();
        for line in BufReader::new(stderr).lines().map_while(Result::ok) {
            text.push_str(&line);
            text.push('\n');
        }
        text
    });
    let mut log = String::new();
    for line in BufReader::new(child.stdout.take().expect("piped"))
        .lines()
        .map_while(Result::ok)
    {
        if line.contains(": test \"") && line.contains(" passed") {
            status(line.rsplit(": ").next().unwrap_or(""));
        }
        log.push_str(&line);
        log.push('\n');
    }
    child.wait()?;
    log.push_str(&err_thread.join().unwrap_or_default());
    fs::write(&log_path, &log)?;
    let tests: Vec<String> = match only {
        Some(name) => vec![name.to_owned()],
        None => compiled.tests.clone(),
    };
    let found = outcomes(&log, &tests);
    if found.len() < tests.len() {
        // The simulator's own last words (a build error, a missing tool).
        let tail: Vec<&str> = log.lines().rev().take(15).collect();
        let tail: Vec<&str> = tail.into_iter().rev().collect();
        return Err(format!(
            "the simulation did not report every test; see {}\n{}",
            log_path.display(),
            tail.join("\n")
        )
        .into());
    }
    Ok(found)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn simulator_flags_preserve_wide_sized_values() {
        let params = serde_json::json!({"GCELLS": "128'd315820737012406088945624054412624356624", "ROWS": 3});
        let flags = mesh_parameter_flags(&params, "verilator").unwrap();
        assert!(flags.contains("-GGCELLS=128\\'d315820737012406088945624054412624356624"));
        assert!(flags.contains("-GROWS=3"));
        assert!(mesh_parameter_flags(&serde_json::json!({"X": "1;rm"}), "verilator").is_err());
    }

    #[test]
    fn embedded_backend_includes_window_target_dependencies() {
        let dir =
            std::env::temp_dir().join(format!("spatial-fabric-modules-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        for (name, content) in FILES {
            let path = dir.join(name);
            std::fs::create_dir_all(path.parent().unwrap()).unwrap();
            std::fs::write(path, content).unwrap();
        }
        let script = "from build import contract_named; from hardware.architecture import config_bits; from mapping.router import make_arch; c=contract_named('mesh_3x5_A3H_win'); assert c['layout']['group']['overlap']; assert config_bits(c)>0; assert make_arch(c).__class__.__name__ == 'OverlapRRG'";
        let python = std::env::var_os("SPATIAL_PYTHON").unwrap_or_else(|| "python3".into());
        let output = Command::new(&python)
            .current_dir(&dir)
            .arg("-c")
            .arg(script)
            .output()
            .unwrap();
        std::fs::remove_dir_all(dir).unwrap();
        assert!(
            output.status.success(),
            "{}",
            String::from_utf8_lossy(&output.stderr)
        );
    }

    #[test]
    fn reads_the_mesh_runners_outcomes() {
        let log = "x INFO a.mesh: test \"loopback\" passed\n\
                   x ERROR a.mesh: test \"talks\" failed: line 43: transfer returned [1], expected [2]\n\
                   x ERROR a.mesh: test \"talks\" failed (host delay 997): line 43: again\n";
        let got = outcomes(log, &["loopback".into(), "talks".into()]);
        assert_eq!(got.len(), 2);
        assert!(got[0].failure.is_none());
        assert_eq!(
            got[1].failure.as_deref(),
            Some("line 43: transfer returned [1], expected [2]")
        );
    }
}
