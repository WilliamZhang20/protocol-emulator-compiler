//! The locked Python environment (cocotb) the chip's test runner needs.
//!
//! `sim/pyproject.toml` and `sim/uv.lock` are embedded in the binary and
//! unpacked into `target/sim`, so an installed `spatial` works anywhere;
//! `uv` provides the environment. (The legacy backend's own simulator,
//! harness and peers were removed on 2026-11-30.)
use crate::AppResult;
use std::{
    fs,
    path::{Path, PathBuf},
    process::Command,
};

const FILES: [(&str, &str); 2] = [
    ("pyproject.toml", include_str!("../../sim/pyproject.toml")),
    ("uv.lock", include_str!("../../sim/uv.lock")),
];

/// Shared by every project; upstream makefiles break on paths with spaces,
/// which a project directory may have.
pub(crate) fn cache() -> AppResult<PathBuf> {
    Ok(std::env::var_os("XDG_CACHE_HOME")
        .map(PathBuf::from)
        .or_else(|| std::env::var_os("HOME").map(|home| PathBuf::from(home).join(".cache")))
        .ok_or("cannot find a cache directory; set HOME")?
        .join("spatial"))
}

/// Unpack the locked Python environment (cocotb) into `target/sim` and
/// return `uv run` in it, for the caller to append a command to (the mesh
/// runner, `fabric.rs`).
pub(crate) fn uv_project(target: &Path) -> AppResult<Command> {
    let sim = target.join("sim");
    for (name, content) in FILES {
        let path = sim.join(name);
        fs::create_dir_all(path.parent().expect("files live in a directory"))?;
        fs::write(path, content)?;
    }
    let mut command = Command::new("uv");
    command
        .env_remove("VIRTUAL_ENV")
        // An OSS CAD Suite environment exports PYTHONHOME (its own Python);
        // the simulator's embedded interpreter would then miss cocotb's pygpi.
        .env_remove("PYTHONHOME")
        .env("UV_PROJECT_ENVIRONMENT", cache()?.join("python"))
        .args([
            "run",
            "--quiet",
            "--locked",
            "--python",
            "3.12",
            "--project",
        ])
        .arg(&sim);
    Ok(command)
}
