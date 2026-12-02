//! Parse Spatial programs (`.spt`) and build target-independent source models.

#[path = "frontend/diagnostic.rs"]
mod diagnostic;
#[path = "frontend/direct_mlir.rs"]
mod direct_mlir;
#[path = "frontend/family.rs"]
mod family;
#[path = "models/memory_model.rs"]
mod memory_model;
#[path = "frontend/source_frontend.rs"]
mod source_frontend;
#[path = "models/stream_model.rs"]
mod stream_model;
#[path = "frontend/syntax/mod.rs"]
mod syntax;
#[path = "frontend/test_plan/mod.rs"]
mod test_plan;
#[path = "frontend/value.rs"]
mod value;

pub use diagnostic::{Error, Span};

/// A family parameter (`param NAME = default in DOMAIN`).
#[derive(Clone, Debug)]
pub struct FamilyParam {
    /// The parameter's name.
    pub name: String,
    /// The domain as written: `5..=8` or `[32 cycles, 64 cycles]`.
    pub domain: String,
    /// Each value as source text, in domain order.
    pub values: Vec<String>,
    /// Index of the default in `values`.
    pub default: usize,
}

/// The program's family parameters, checked: each domain enumerable and
/// holding its default.
pub fn family(source: &str) -> Result<Vec<FamilyParam>, Error> {
    Ok(family::params(source)?
        .into_iter()
        .map(|p| FamilyParam {
            name: p.name,
            domain: p.domain,
            values: p.values.into_iter().map(|(text, _)| text).collect(),
            default: p.default,
        })
        .collect())
}

/// The member that `--set NAME=VALUE` arguments choose (unnamed parameters
/// keep their default), as program text with every `param` fixed.
pub fn family_member(source: &str, sets: &[String]) -> Result<String, String> {
    let choice = family::choose(source, sets)?;
    family::specialize(source, &choice).map_err(|e| e.message.clone())
}

/// Every member's choice (`NAME=VALUE` per parameter, declaration order), or
/// `None` when the family has more than `max` members.
pub fn family_members(source: &str, max: usize) -> Result<Option<Vec<Vec<String>>>, Error> {
    let params = family::params(source)?;
    Ok(family::members(&params, max).map(|ms| {
        ms.into_iter()
            .map(|m| m.into_iter().map(|(n, v)| format!("{n}={v}")).collect())
            .collect()
    }))
}
pub use memory_model::{
    MemoryAccessResult, MemoryCandidate, MemoryCandidateResult, MemoryExperiment, MemoryRequest,
};
pub use source_frontend::visit_frontend_items;
pub use stream_model::{VectorStreamCandidate, VectorStreamConfig, VectorStreamModel};
/// The program's tests and invariants as a hardware-independent plan
/// (`spatial test-plan`). Constructs that compile only for the reorganised
/// fabric (`machine`, `compare`, a stream's `gate` stage) are accepted: a
/// plan needs no image, so whatever reads them is left unconnected.
///
/// # Errors
/// Returns the first problem found, with the source range it concerns.
pub fn test_plan(source: &str) -> Result<serde_json::Value, Error> {
    let items = syntax::parse(source)?;
    let design = test_plan::from_source(&items)?;
    test_plan::render::plan(&design, source)
}
