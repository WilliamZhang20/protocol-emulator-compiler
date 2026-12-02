//! Parse and evaluate source declarations for CIRCT emission.
use crate::diagnostic::{Error, Result};
use crate::syntax::ast::{Expr, ExprKind, Item};
use crate::value::Env;
use std::collections::BTreeMap;

/// Evaluate a source clock independently of any hardware target.
fn clock(expr: &Expr) -> Result<i128> {
    let probe = Env {
        clock_hz: 1,
        ..Env::default()
    };
    match probe.eval(expr)? {
        crate::value::Value::Hertz(hz) => hz.whole().filter(|hz| *hz > 0).ok_or_else(|| {
            Error::new(
                expr.span,
                "the clock must be a whole, positive number of Hz",
            )
        }),
        _ => Err(Error::new(
            expr.span,
            "expected a frequency, such as `clock 50 MHz`",
        )),
    }
}

pub(crate) fn environment(items: &[Item]) -> Result<Env> {
    let clock_hz = match items.iter().find_map(|item| match item {
        Item::Clock(expr) => Some(expr),
        _ => None,
    }) {
        Some(expr) => clock(expr)?,
        None => 50_000_000,
    };
    let mut env = Env {
        clock_hz,
        ..Env::default()
    };
    for item in items {
        if let Item::Const { name, value, .. } = item {
            let evaluated = env.eval(value)?;
            env.defs.insert(name.text.clone(), value.span);
            env.consts.insert(name.text.clone(), evaluated);
        }
    }
    Ok(env)
}

/// Walk source declarations without constructing a whole legacy program IR.
pub fn visit_frontend_items(source: &str, mut visit: impl FnMut(String)) -> Result<String> {
    let items = crate::syntax::parse(source)?;
    let env = environment(&items)?;
    validate_parallel(&items, &env)?;
    for source in &items {
        visit(crate::direct_mlir::emit(source, &env));
    }
    for source in &items {
        if let Some(protocol) = crate::direct_mlir::protocol(source, &env)? {
            visit(protocol);
        }
    }
    Ok(env.clock_hz.to_string())
}

pub(crate) fn validate_parallel(items: &[Item], env: &Env) -> Result<()> {
    for entry in items {
        if let Item::Context { body, .. } = entry {
            validate_parallel(body, env)?;
        }
        if let Item::ParallelReceive { name, fields } = entry {
            let mut values = BTreeMap::new();
            for field in fields {
                if ![
                    "clock",
                    "data",
                    "min_period",
                    "setup",
                    "hold",
                    "arm_edges",
                    "symbols",
                    "drain_edges",
                    "padding",
                ]
                .contains(&field.name.text.as_str())
                {
                    return Err(Error::new(
                        field.name.span,
                        "unknown parallel_receive field",
                    ));
                }
                let value = field
                    .value
                    .as_ref()
                    .ok_or_else(|| Error::new(field.name.span, "field needs a value"))?;
                if values.insert(field.name.text.as_str(), value).is_some() {
                    return Err(Error::new(
                        field.name.span,
                        "duplicate parallel_receive field",
                    ));
                }
            }
            let required = |key: &str| {
                values
                    .get(key)
                    .copied()
                    .ok_or_else(|| Error::new(name.span, format!("parallel_receive needs `{key}`")))
            };
            let clock = required("clock")?;
            if !matches!(&clock.kind, ExprKind::Field(base, edge) if matches!(&base.kind, ExprKind::Name(_)) && matches!(edge.text.as_str(), "rise" | "fall"))
            {
                return Err(Error::new(
                    clock.span,
                    "clock must be a named input pin's `.rise` or `.fall`",
                ));
            }
            let data = required("data")?;
            let ExprKind::List(lanes) = &data.kind else {
                return Err(Error::new(data.span, "data must be a list of input pins"));
            };
            if lanes.is_empty()
                || lanes
                    .iter()
                    .any(|lane| !matches!(lane.kind, ExprKind::Name(_)))
            {
                return Err(Error::new(
                    data.span,
                    "data must contain at least one named input pin",
                ));
            }
            let period = required("min_period")?;
            if !(1..=i64::MAX as i128).contains(&env.cycles(
                period,
                "parallel receive period",
                true,
            )?) {
                return Err(Error::new(
                    period.span,
                    "min_period must be a positive i64 number of cycles",
                ));
            }
            for key in ["setup", "hold"] {
                let value = required(key)?;
                if !(0..=i64::MAX as i128).contains(&env.cycles(
                    value,
                    "parallel receive timing",
                    false,
                )?) {
                    return Err(Error::new(
                        value.span,
                        format!("{key} must be a nonnegative i64 number of cycles"),
                    ));
                }
            }
            let padding = required("padding")?;
            if !(0..=1).contains(&env.integer(padding)?) {
                return Err(Error::new(padding.span, "padding must be 0 or 1"));
            }
            for key in ["arm_edges", "symbols", "drain_edges"] {
                let value = required(key)?;
                let n = env.integer(value)?;
                let minimum = if key == "symbols" { 1 } else { 0 };
                if !(minimum..=i64::MAX as i128).contains(&n) {
                    return Err(Error::new(value.span, format!("invalid {key} count")));
                }
            }
        }
    }
    Ok(())
}
