//! The `spatial` command: create, check, build and test programs.
mod fabric;
mod preview;
mod project;
mod simulator;

use clap::{Parser, Subcommand};
use project::Project;
use std::collections::BTreeMap;
use std::{
    fs,
    io::{self, IsTerminal},
    path::{Path, PathBuf},
};

type AppResult<T> = Result<T, Box<dyn std::error::Error>>;

#[derive(Parser)]
#[command(
    version,
    about = "Compile and test programs for the spatial protocol chip"
)]
struct Cli {
    #[command(subcommand)]
    command: Command,
}

#[derive(Subcommand)]
enum Command {
    /// Export the existing Rust frontend's unallocated program to registered MLIR operations.
    FrontendMlir { file: PathBuf },
    /// Extract logical program IR without allocating target resources.
    ModelIr { file: PathBuf },
    /// Assess logical state machines against a hypothetical control tile.
    ModelProtocol {
        /// Spatial source program.
        file: PathBuf,
        /// Maximum minimized state count per tile.
        #[arg(long)]
        max_states: usize,
        /// Maximum one-bit inputs per tile.
        #[arg(long)]
        max_inputs: usize,
        /// Maximum one-based action identifier per tile.
        #[arg(long)]
        max_action: usize,
        /// Hypothetical input-sample-to-action latency in cycles.
        #[arg(long)]
        response_cycles: Option<u64>,
        /// Maximum permitted input-sample-to-action latency in cycles.
        #[arg(long)]
        response_deadline: Option<u64>,
    },
    /// Compare abstract memory organizations using an explicit request graph.
    ModelMemory {
        /// JSON file describing candidate banks and causal memory requests.
        file: PathBuf,
    },
    /// Compare host-fed vector output with single-row and ping-pong storage.
    ModelStream {
        /// Output cells in each visible line.
        #[arg(long, default_value_t = 80)]
        cells: u64,
        /// Number of visible scanlines.
        #[arg(long, default_value_t = 480)]
        visible_lines: u64,
        /// Scanlines that repeat each logical input row.
        #[arg(long, default_value_t = 8)]
        row_repeat: u64,
        /// Independent payload bits emitted simultaneously at each cell.
        #[arg(long, default_value_t = 6)]
        independent_data_lanes: u64,
        /// Pads assigned to payload, including duplicated values.
        #[arg(long, default_value_t = 6)]
        data_pads: u64,
        /// Pads assigned to sync or other sideband signals.
        #[arg(long, default_value_t = 2)]
        sideband_pads: u64,
        /// Total available GPIO pads.
        #[arg(long, default_value_t = 8)]
        total_pads: u64,
        /// Cycles between output cells.
        #[arg(long, default_value_t = 16)]
        cell_cycles: u64,
        /// Non-active cycles per line.
        #[arg(long, default_value_t = 320)]
        horizontal_blank: u64,
        /// Total lines in a frame, including vertical blanking.
        #[arg(long, default_value_t = 525)]
        frame_lines: u64,
        /// Host cycles per transferred byte.
        #[arg(long, default_value_t = 10)]
        host_cycles_per_byte: u64,
        /// Existing output FIFO capacity in bytes.
        #[arg(long, default_value_t = 8)]
        fifo_depth: u64,
        /// Bytes per frame required by a competing host-fed stream.
        #[arg(long, default_value_t = 0)]
        concurrent_host_bytes: u64,
    },
    /// Print the program's tests and invariants as a hardware-independent plan.
    /// A backend's chip runner replays them at its own pins.
    TestPlan { file: PathBuf },
    /// Create a new project directory with a starter `main.spt`.
    New { name: PathBuf },
    /// Check that the program fits the chip, without writing anything.
    Check {
        file: Option<PathBuf>,
        /// Choose a family member: `--set BITS=7` (repeatable; see `param`).
        #[arg(long = "set", value_name = "NAME=VALUE")]
        set: Vec<String>,
    },
    /// Compile into `target/image.bin`.
    Build {
        file: Option<PathBuf>,
        /// Choose a family member: `--set BITS=7` (repeatable).
        #[arg(long = "set", value_name = "NAME=VALUE")]
        set: Vec<String>,
    },
    /// Build, then talk to the program on a simulated chip; `--test` runs its tests instead.
    Run {
        /// Run the tests; `--test=NAME` runs only that one.
        #[arg(long, num_args = 0..=1, require_equals = true, default_missing_value = "")]
        test: Option<String>,
        file: Option<PathBuf>,
        /// Choose a family member: `--set BITS=7` (repeatable).
        #[arg(long = "set", value_name = "NAME=VALUE")]
        set: Vec<String>,
    },
    /// Compile every member of the program's family (its `param` values) and
    /// classify each failure; `--test` also runs each member's tests.
    Family {
        file: Option<PathBuf>,
        /// Also run every member's tests at the chip's pins (one at a time).
        #[arg(long)]
        test: bool,
        /// Refuse families with more members than this.
        #[arg(long, default_value_t = 256)]
        max: usize,
        /// Members compiled at once.
        #[arg(long, default_value_t = 8)]
        jobs: usize,
        /// Write the results as JSON here.
        #[arg(long)]
        json: Option<PathBuf>,
    },
    /// Show the Klein bottle animation.
    Preview {
        /// Print one frame instead of animating.
        #[arg(long)]
        snapshot: bool,
    },
}

/// A compile error already rendered with its source lines; printed as is.
#[derive(Debug)]
struct Reported(String);

impl std::fmt::Display for Reported {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str(&self.0)
    }
}

impl std::error::Error for Reported {}

/// Whether to color what goes to a stream: only a terminal, and never under
/// `NO_COLOR` (<https://no-color.org>).
fn color(terminal: bool) -> bool {
    terminal && std::env::var_os("NO_COLOR").is_none_or(|v| v.is_empty())
}

fn paint(on: bool, code: &str, text: &str) -> String {
    if on && !text.is_empty() {
        format!("\x1b[{code}m{text}\x1b[0m")
    } else {
        text.to_owned()
    }
}

/// `text` as one shell word: as is when that is safe, otherwise quoted.
fn shell_quote(text: &str) -> String {
    let safe = |c: char| c.is_ascii_alphanumeric() || "-_./=:,+@%".contains(c);
    if !text.is_empty() && text.chars().all(safe) {
        text.to_owned()
    } else if !text.contains(['"', '\\', '$', '`', '!']) {
        format!("\"{text}\"")
    } else {
        format!("'{}'", text.replace('\'', r"'\''"))
    }
}

/// The default backend: check the source with the frontend (rendered
/// errors), then compile it with the CIRCT fabric flow into `out`.
fn fabric_build(project: &Project, out: &Path) -> AppResult<fabric::Compiled> {
    let render = |e: spatial::Error| {
        let on = color(io::stderr().is_terminal());
        Reported(e.render(&project.display_path(), &project.text, on))
    };
    spatial::family(&project.text).map_err(render)?;
    spatial::test_plan(&project.text).map_err(render)?;
    let compiled = fabric::compile(project, out)?;
    print!("{}", compiled.report);
    Ok(compiled)
}

/// The family member `--set` chooses, written beside the project's outputs
/// (`target/members/<stem>.<NAME=VALUE,...>/<stem>.spt`): every later stage
/// reads an ordinary program. No `--set`: the project itself.
fn member(project: Project, set: &[String]) -> AppResult<Project> {
    if set.is_empty() {
        return Ok(project);
    }
    let text = spatial::family_member(&project.text, set)?;
    member_at(&project, &set.join(","), text)
}

fn member_at(project: &Project, tag: &str, text: String) -> AppResult<Project> {
    let stem = project
        .source
        .file_stem()
        .map(|s| s.to_string_lossy().into_owned())
        .unwrap_or_else(|| "main".into());
    // Only characters safe in a make target and a shell word: the
    // simulation passes this path to make, which reads an argument holding
    // `=` as a variable assignment (and recursed forever on one).
    // `BIT=16 cycles,BITS=7` -> `BIT-16cycles_BITS-7`.
    let safe: String = tag
        .chars()
        .filter(|c| *c != ' ')
        .map(|c| match c {
            '=' => '-',
            c if c.is_ascii_alphanumeric() || c == '.' || c == '-' => c,
            _ => '_',
        })
        .collect();
    let dir = project
        .target()
        .join("members")
        .join(format!("{stem}.{safe}"));
    fs::create_dir_all(&dir)?;
    let source = dir.join(format!("{stem}.spt"));
    fs::write(&source, &text)?;
    Ok(Project { source, text })
}

/// How a member ended: `pass`, or the class of its first failure (the fabric
/// flow's own classes: hardware/resources = proven by counting, routing =
/// heuristic search, compiler/rules = not lowered or refused; `language` =
/// the frontend rejected it; `tests` = compiled, tests failed).
#[derive(serde::Serialize)]
struct MemberResult {
    member: Vec<String>,
    class: String,
    detail: String,
}

fn classify(error: &str) -> (String, String) {
    // fabric::compile: "<contract>: <class>: <message>"
    let rest = error.split_once(": ").map(|(_, r)| r).unwrap_or(error);
    match rest.split_once(": ") {
        Some((class, msg)) if !class.contains(' ') => (class.to_owned(), msg.to_owned()),
        _ => ("compiler".to_owned(), rest.to_owned()),
    }
}

fn family(
    project: &Project,
    test: bool,
    max: usize,
    jobs: usize,
    json: Option<&Path>,
) -> AppResult<bool> {
    let render = |e: spatial::Error| {
        let on = color(io::stderr().is_terminal());
        Reported(e.render(&project.display_path(), &project.text, on))
    };
    let params = spatial::family(&project.text).map_err(render)?;
    if params.is_empty() {
        return Err("this program declares no `param`; a family needs at least one (`param BITS = 8 in 5..=8`)".into());
    }
    let Some(members) = spatial::family_members(&project.text, max).map_err(render)? else {
        let total: usize = params.iter().map(|p| p.values.len()).product();
        return Err(format!("the family has {total} members, more than --max {max}").into());
    };
    let described: Vec<String> = params
        .iter()
        .map(|p| format!("{} {}", p.name, p.domain))
        .collect();
    println!(
        "  family {}: {} members on {} ({})",
        project.display_path(),
        members.len(),
        fabric::CONTRACT,
        described.join(", ")
    );
    // Compile every member, `jobs` at a time.
    let projects: Vec<Result<Project, String>> = members
        .iter()
        .map(|m| {
            let text = spatial::family_member(&project.text, m)?;
            member_at(project, &m.join(","), text).map_err(|e| e.to_string())
        })
        .collect();
    let next = std::sync::atomic::AtomicUsize::new(0);
    let compiled: Vec<std::sync::Mutex<Option<Result<fabric::Compiled, String>>>> = (0..members
        .len())
        .map(|_| std::sync::Mutex::new(None))
        .collect();
    std::thread::scope(|scope| {
        for _ in 0..jobs.max(1) {
            scope.spawn(|| {
                loop {
                    let i = next.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
                    if i >= members.len() {
                        break;
                    }
                    let result = match &projects[i] {
                        Err(e) => Err(e.clone()),
                        Ok(p) => match spatial::test_plan(&p.text) {
                            Err(e) => Err(format!("{}: language: {}", fabric::CONTRACT, e.message)),
                            Ok(_) => fabric::compile(p, &p.target()).map_err(|e| e.to_string()),
                        },
                    };
                    *compiled[i].lock().unwrap() = Some(result);
                }
            });
        }
    });
    let width = members
        .iter()
        .map(|m| m.join(" ").chars().count())
        .max()
        .unwrap_or(0);
    let on = color(io::stdout().is_terminal());
    let mut results = Vec::new();
    for (i, m) in members.iter().enumerate() {
        let outcome = compiled[i]
            .lock()
            .unwrap()
            .take()
            .expect("every member ran");
        let (class, detail) = match outcome {
            Err(e) => classify(&e),
            Ok(c) if test && !c.tests.is_empty() => {
                let p = projects[i].as_ref().expect("compiled");
                match fabric::run(p, &c, None, &|_| {}) {
                    Err(e) => ("tests".to_owned(), e.to_string()),
                    Ok(outcomes) => {
                        let failed: Vec<&str> = outcomes
                            .iter()
                            .filter(|o| o.failure.is_some())
                            .map(|o| o.name.as_str())
                            .collect();
                        if failed.is_empty() {
                            (
                                "pass".to_owned(),
                                format!(
                                    "{} test{}",
                                    outcomes.len(),
                                    if outcomes.len() == 1 { "" } else { "s" }
                                ),
                            )
                        } else {
                            ("tests".to_owned(), format!("failed: {}", failed.join(", ")))
                        }
                    }
                }
            }
            Ok(_) => (
                "pass".to_owned(),
                if test {
                    "no tests".into()
                } else {
                    "compiles".into()
                },
            ),
        };
        let name = m.join(" ");
        let dots = ".".repeat(width - name.chars().count() + 2);
        let tag = if class == "pass" {
            paint(on, "32", "pass")
        } else {
            paint(on, "1;31", &class)
        };
        println!("  {name} {dots} {tag}  {detail}");
        results.push(MemberResult {
            member: m.clone(),
            class,
            detail,
        });
    }
    let mut tally: BTreeMap<&str, usize> = BTreeMap::new();
    for r in &results {
        *tally.entry(r.class.as_str()).or_default() += 1;
    }
    let passed = tally.get("pass").copied().unwrap_or(0);
    let others: Vec<String> = tally
        .iter()
        .filter(|(c, _)| **c != "pass")
        .map(|(c, n)| format!("{n} {c}"))
        .collect();
    println!();
    println!(
        "  {passed} of {} members {}{}",
        results.len(),
        if test { "pass their tests" } else { "compile" },
        if others.is_empty() {
            String::new()
        } else {
            format!("; {}", others.join(", "))
        }
    );
    if let Some(path) = json {
        fs::write(
            path,
            serde_json::to_vec_pretty(&serde_json::json!({
                "source": project.display_path(),
                "contract": fabric::CONTRACT,
                "tested": test,
                "params": params.iter().map(|p| serde_json::json!({
                    "name": p.name, "domain": p.domain, "values": p.values, "default": p.values[p.default],
                })).collect::<Vec<_>>(),
                "members": results,
            }))?,
        )?;
        println!("  wrote  {}", path.display());
    }
    Ok(passed == results.len())
}

/// One line per test, then a tally. Why a test failed is printed when only
/// that test ran or only that test failed, or when the output is a log rather
/// than a terminal; otherwise the last lines say how to run each failed test
/// on its own.
///
/// ```text
///   running 2 tests
///   test loopback ............. pass  (39.6 us)
///   test talks to a terminal .. FAIL  (52.7 us)
///
///   1 passed, 1 failed
///
///   To see why a test failed, run it on its own:
///     spatial run --test="talks to a terminal" examples/uart.spt
/// ```
/// Print the default backend's test outcomes; true if every test passed.
fn fabric_report(outcomes: &[fabric::Outcome], total: usize) -> bool {
    let on = color(io::stdout().is_terminal());
    let tests = |n: usize| if n == 1 { "test" } else { "tests" };
    if outcomes.len() < total {
        println!("  running 1 of {total} tests on {}", fabric::CONTRACT);
    } else {
        println!(
            "  running {} {} on {}",
            outcomes.len(),
            tests(outcomes.len()),
            fabric::CONTRACT
        );
    }
    let width = outcomes
        .iter()
        .map(|o| o.name.chars().count())
        .max()
        .unwrap_or(0);
    for outcome in outcomes {
        let dots = ".".repeat(width - outcome.name.chars().count() + 2);
        match &outcome.failure {
            None => println!("  test {} {dots} {}", outcome.name, paint(on, "32", "pass")),
            Some(why) => {
                println!(
                    "  test {} {dots} {}",
                    outcome.name,
                    paint(on, "1;31", "FAIL")
                );
                println!("       {why}");
            }
        }
    }
    let failed = outcomes.iter().filter(|o| o.failure.is_some()).count();
    println!();
    if failed == 0 {
        println!("  {} {} passed", outcomes.len(), tests(outcomes.len()));
    } else {
        println!(
            "  {failed} of {} {} failed",
            outcomes.len(),
            tests(outcomes.len())
        );
    }
    failed == 0
}

// MLIR string literals use hexadecimal byte escapes, including for quotes,
// backslashes and non-ASCII UTF-8 bytes. Never interpolate unescaped source.
fn mlir_string(value: &str) -> String {
    let mut out = String::from("\"");
    for byte in value.bytes() {
        if (0x20..=0x7e).contains(&byte) && byte != b'"' && byte != b'\\' {
            out.push(char::from(byte));
        } else {
            out.push_str(&format!("\\{byte:02X}"));
        }
    }
    out.push('"');
    out
}

fn frontend_mlir(program: &spatial::LogicalProgram, source_name: &str) -> AppResult<String> {
    let protocols = serde_json::to_string(&program.protocols)?;
    let limitations = serde_json::to_string(&program.limitations)?;
    let mut out = String::from("module {\n  \"spatial.frontend_program\"() ({\n");
    for item in &program.items {
        let value = serde_json::to_value(item)?;
        let kind = value["kind"]
            .as_str()
            .ok_or_else(|| io::Error::other("frontend item lacks a kind"))?;
        out.push_str(&format!(
            "    \"spatial.frontend_item\"() {{kind = {}, item_json = {}}} : () -> ()\n",
            mlir_string(kind),
            mlir_string(&serde_json::to_string(&value)?)
        ));
    }
    for protocol in &program.protocols {
        let inputs: Vec<String> = protocol
            .inputs
            .iter()
            .map(|input| match input {
                spatial::LogicalSignal::Constant { value } => {
                    mlir_string(if *value { "constant:1" } else { "constant:0" })
                }
                spatial::LogicalSignal::Resource { name, output } => {
                    let suffix = output
                        .as_ref()
                        .map_or(String::new(), |out| format!(".{out}"));
                    mlir_string(&format!("resource:{name}{suffix}"))
                }
            })
            .collect();
        let rows: Vec<String> = protocol
            .transitions
            .iter()
            .map(|row| {
                let mask = row
                    .inputs
                    .iter()
                    .enumerate()
                    .fold(0usize, |acc, (i, bit)| acc | (usize::from(*bit) << i));
                format!(
                    "{{from = {} : i64, input_mask = {} : i64, to = {} : i64, action = {} : i64}}",
                    row.from,
                    mask,
                    row.to,
                    row.action.unwrap_or(0)
                )
            })
            .collect();
        out.push_str(&format!(
            "    \"spatial.protocol\"() {{name = {}, states = {} : i64, initial_state = {} : i64, inputs = [{}], rows = [{}], protocol_json = {}}} : () -> ()\n",
            mlir_string(&protocol.name),
            protocol.states,
            protocol.initial_state,
            inputs.join(", "),
            rows.join(", "),
            mlir_string(&serde_json::to_string(protocol)?)
        ));
    }
    let graph = serde_json::to_value(program.connection_graph())?;
    let inputs = graph["inputs"]
        .as_array()
        .ok_or_else(|| io::Error::other("frontend connection graph lacks inputs"))?;
    for input in inputs {
        let consumer = input["consumer"]
            .as_str()
            .ok_or_else(|| io::Error::other("frontend input lacks a consumer"))?;
        let port = input["port"]
            .as_str()
            .ok_or_else(|| io::Error::other("frontend input lacks a port"))?;
        out.push_str(&format!(
            "    \"spatial.frontend_input\"() {{consumer = {}, port = {}, input_json = {}}} : () -> ()\n",
            mlir_string(consumer),
            mlir_string(port),
            mlir_string(&serde_json::to_string(input)?)
        ));
    }
    let streams = graph["streams"]
        .as_array()
        .ok_or_else(|| io::Error::other("frontend connection graph lacks streams"))?;
    for stream in streams {
        let name = stream["name"]
            .as_str()
            .ok_or_else(|| io::Error::other("frontend stream lacks a name"))?;
        out.push_str(&format!(
            "    \"spatial.frontend_stream\"() {{name = {}, stream_json = {}}} : () -> ()\n",
            mlir_string(name),
            mlir_string(&serde_json::to_string(stream)?)
        ));
    }
    out.push_str(&format!(
        "  }}) {{source = {}, schema = {}, clock_hz = {}, protocols_json = {}, limitations_json = {}, connection_limitations_json = {}}} : () -> ()\n}}\n",
        mlir_string(source_name),
        mlir_string(program.schema),
        mlir_string(&program.clock_hz),
        mlir_string(&protocols),
        mlir_string(&limitations),
        mlir_string(&serde_json::to_string(&graph["limitations"])?),
    ));
    Ok(out)
}

fn run() -> AppResult<bool> {
    let cli = Cli::parse();
    match cli.command {
        Command::FrontendMlir { file } => {
            let source = fs::read_to_string(&file)?;
            let program = spatial::extract_logical_program(&source).map_err(|error| {
                Reported(error.render(&file.display().to_string(), &source, false))
            })?;
            print!("{}", frontend_mlir(&program, &file.to_string_lossy())?);
        }
        Command::TestPlan { file } => {
            let source = fs::read_to_string(&file)?;
            let full = spatial::test_plan(&source).map_err(|error| {
                Reported(error.render(&file.display().to_string(), &source, false))
            })?;
            let mut plan = serde_json::Map::new();
            for key in ["clock_hz", "pins", "calls", "tests", "invariants"] {
                plan.insert(key.into(), full[key].clone());
            }
            println!(
                "{}",
                serde_json::to_string_pretty(&serde_json::Value::Object(plan))?
            );
        }
        Command::ModelIr { file } => {
            let source = fs::read_to_string(&file)?;
            let program = spatial::extract_logical_program(&source).map_err(|error| {
                Reported(error.render(&file.display().to_string(), &source, false))
            })?;
            let mut document = serde_json::to_value(&program)?;
            document["requirements"] = serde_json::to_value(program.requirements())?;
            document["connections"] = serde_json::to_value(program.connection_graph())?;
            // Each protocol's Mealy machine with its reachability and state
            // classes, for backends that lower protocols themselves.
            let protocols = spatial::extract_logical_protocols(&source).map_err(|error| {
                Reported(error.render(&file.display().to_string(), &source, false))
            })?;
            document["protocols"] = protocols
                .iter()
                .map(|protocol| {
                    let mut value = serde_json::to_value(protocol)?;
                    value["analysis"] =
                        serde_json::to_value(protocol.analyze().map_err(io::Error::other)?)?;
                    Ok::<_, io::Error>(value)
                })
                .collect::<Result<Vec<_>, _>>()?
                .into();
            println!("{}", serde_json::to_string_pretty(&document)?);
        }
        Command::ModelProtocol {
            file,
            max_states,
            max_inputs,
            max_action,
            response_cycles,
            response_deadline,
        } => {
            let source = fs::read_to_string(&file)?;
            let protocols = spatial::extract_logical_protocols(&source).map_err(|error| {
                Reported(error.render(&file.display().to_string(), &source, false))
            })?;
            let candidate = spatial::ProtocolCandidate {
                max_states,
                max_inputs,
                max_action,
                response_cycles,
                response_deadline_cycles: response_deadline,
            };
            let results: Vec<_> = protocols
                .iter()
                .map(|protocol| {
                    let assessment = protocol.assess(&candidate).map_err(io::Error::other)?;
                    Ok::<_, io::Error>(
                        serde_json::json!({"protocol": protocol.name, "assessment": assessment}),
                    )
                })
                .collect::<Result<_, _>>()?;
            println!(
                "{}",
                serde_json::to_string_pretty(&serde_json::json!({
                    "schema": "spatial.protocol-candidate-assessment.v1",
                    "candidate": {"max_states": max_states, "max_inputs": max_inputs,
                        "max_action": max_action, "response_cycles": response_cycles,
                        "response_deadline_cycles": response_deadline},
                    "limitations": "Per-machine capacity and optional response latency only; no signal validation, placement, routing, interaction, throughput, or RTL equivalence proof.",
                    "results": results,
                }))?
            );
        }
        Command::ModelMemory { file } => {
            let experiment: spatial::MemoryExperiment = serde_json::from_slice(&fs::read(file)?)?;
            let results = experiment.evaluate().map_err(std::io::Error::other)?;
            println!(
                "{}",
                serde_json::to_string_pretty(&serde_json::json!({
                    "model": "abstract_memory_timing_v1",
                    "limitations": "Explicit request graph only; not an RTL replay or correctness, area, or physical timing proof.",
                    "candidates": results,
                }))?
            );
        }
        Command::ModelStream {
            cells,
            visible_lines,
            row_repeat,
            independent_data_lanes,
            data_pads,
            sideband_pads,
            total_pads,
            cell_cycles,
            horizontal_blank,
            frame_lines,
            host_cycles_per_byte,
            fifo_depth,
            concurrent_host_bytes,
        } => {
            let model = spatial::VectorStreamModel::evaluate(spatial::VectorStreamConfig {
                cells_per_line: cells,
                visible_lines,
                row_repeat,
                independent_data_lanes,
                data_pads,
                sideband_pads,
                total_pads,
                cell_cycles,
                horizontal_blank_cycles: horizontal_blank,
                frame_lines,
                host_cycles_per_byte,
                fifo_depth_bytes: fifo_depth,
                concurrent_host_bytes_per_frame: concurrent_host_bytes,
            })
            .map_err(std::io::Error::other)?;
            let host_capacity = model.frame_cycles as f64 / host_cycles_per_byte as f64;
            println!(
                "Periodic vector stream: {} output bytes/frame, {} frame cycles",
                model.output_bytes_per_frame, model.frame_cycles
            );
            println!(
                "Payload: {} independent data lane(s)/cell, {} useful bits/frame, {:.4} active bits/cycle, GPIO pads {}/{} ({:.1}%)",
                independent_data_lanes,
                model.useful_data_bits_per_frame,
                independent_data_lanes as f64 / cell_cycles as f64,
                model.pads_used,
                model.total_pads,
                100.0 * model.pads_used as f64 / model.total_pads as f64,
            );
            println!(
                "Primary-stream-only FIFO phase sweep (excludes competing host bytes): worst underflows={}, passing phases={}/{}, (one byte every {} cycles; full FIFO preload).",
                model.direct_fifo_worst_underflows,
                model.direct_fifo_passing_phases,
                model.direct_fifo_phases_swept,
                host_cycles_per_byte,
            );
            println!(
                "Remaining estimates are analytic: no channel-switch cost, instruction traffic, mapped resource contention, or physical timing model."
            );
            for candidate in [&model.direct_fifo, &model.single_row, &model.ping_pong] {
                println!(
                    "  {:<11} host={:>6} primary + {:>6} other = {:>6}/{:>7.1} B/frame ({:>5.1}%), frame_fit={}, local R/W={:>6}/{:>5}, storage={:>4} B, port R/W={:>4.1}/{:>4.1}%, primary_only_window_slack={:>6} cycles",
                    candidate.name,
                    candidate.primary_host_bytes_per_frame,
                    concurrent_host_bytes,
                    candidate.host_bytes_per_frame,
                    host_capacity,
                    100.0 * candidate.host_bytes_per_frame as f64 / host_capacity,
                    if candidate.host_bytes_per_frame as f64 <= host_capacity {
                        "yes"
                    } else {
                        "no"
                    },
                    candidate.local_reads_per_frame,
                    candidate.local_writes_per_frame,
                    candidate.storage_bytes,
                    100.0 * candidate.local_reads_per_frame as f64 / model.frame_cycles as f64,
                    100.0 * candidate.local_writes_per_frame as f64 / model.frame_cycles as f64,
                    candidate.refill_slack_cycles,
                );
            }
        }
        Command::New { name } => {
            project::new(&name)?;
            println!(
                "Created {}/{}\n\n  cd {}\n  spatial run --test",
                name.display(),
                project::SOURCE,
                shell_quote(&name.display().to_string())
            );
        }
        Command::Check { file, set } => {
            let project = member(Project::find(file.as_deref())?, &set)?;
            let scratch = project.target().join("check");
            let compiled = fabric_build(&project, &scratch);
            let _ = fs::remove_dir_all(&scratch);
            compiled?;
        }
        Command::Build { file, set } => {
            let base = Project::find(file.as_deref())?;
            let out = base.target();
            let project = member(base, &set)?;
            let compiled = fabric_build(&project, &out)?;
            for ext in ["hex", "plan.json", "mesh.json"] {
                println!(
                    "  wrote  {}",
                    fabric::suffixed(&compiled.stem, ext).display()
                );
            }
        }
        Command::Family {
            file,
            test,
            max,
            jobs,
            json,
        } => {
            let project = Project::find(file.as_deref())?;
            return family(&project, test, max, jobs, json.as_deref());
        }
        Command::Run { test, file, set } => {
            let Some(test) = test else {
                return Err("`spatial run` needs --test (the interactive console belonged to the removed legacy backend)".into());
            };
            let project = member(Project::find(file.as_deref())?, &set)?;
            let compiled = fabric_build(&project, &project.target())?;
            println!();
            let only = Some(test.as_str()).filter(|name| !name.is_empty());
            if let Some(name) = only.filter(|name| !compiled.tests.iter().any(|t| t == name)) {
                return Err(format!(
                    "no test named \"{name}\"; tests: {}",
                    compiled.tests.join(", ")
                )
                .into());
            }
            if compiled.tests.is_empty() {
                return Err("this program has no tests; add `test \"name\" { ... }`".into());
            }
            let animation = preview::Animation::start("spatial run --test", "running on the RTL");
            let outcomes = fabric::run(&project, &compiled, only, &|s| animation.status(s));
            drop(animation);
            return Ok(fabric_report(&outcomes?, compiled.tests.len()));
        }
        Command::Preview { snapshot } => {
            if snapshot {
                println!("{}", preview::snapshot());
            } else {
                preview::run()?;
            }
        }
    }
    Ok(true)
}

fn main() {
    match run() {
        Ok(true) => {}
        Ok(false) => std::process::exit(1),
        Err(error) => {
            match error.downcast_ref::<Reported>() {
                Some(Reported(text)) => eprintln!("{text}"),
                None => {
                    let on = color(io::stderr().is_terminal());
                    eprintln!("{}: {error}", paint(on, "1;31", "error"));
                }
            }
            std::process::exit(1);
        }
    }
}
