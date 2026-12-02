//! Protocol families (docs/PROGRAMMING_MODEL.md section 3, item 2): a
//! program's `param` declarations span a space of programs, one per choice
//! of values. A plain compile uses every parameter's default; `--set` picks
//! one member; `spatial family` enumerates them all.
//!
//! A member is made by rewriting each `param NAME = d in DOMAIN` into
//! `const NAME = v`, so every later stage (frontend, fabric flow, tests) sees
//! an ordinary program.
use crate::diagnostic::{Error, Result};
use crate::syntax::ast::{Domain, Item};
use crate::syntax::parse;
use crate::value::{Env, Value};
use std::collections::HashMap;

/// A family parameter and its values, in declaration order.
#[derive(Clone, Debug)]
pub(crate) struct Param {
    pub name: String,
    /// Each value's source text (what a member's `const` says) and its value.
    pub values: Vec<(String, Value)>,
    /// Index of the default in `values`.
    pub default: usize,
    /// The domain as written, for messages.
    pub domain: String,
}

/// A range wider than this is a mistake, not a family to enumerate.
const MAX_RANGE: i128 = 4096;

/// The program's parameters. Fails, at the declaration, when a domain is
/// empty or not enumerable, or the default is not one of its values.
pub(crate) fn params(source: &str) -> Result<Vec<Param>> {
    let items = parse(source)?;
    let mut env = Env::default();
    let mut out = Vec::new();
    for item in &items {
        match item {
            Item::Clock(expr) => {
                if let Value::Hertz(hz) = env.eval(expr)?
                    && let Some(hz) = hz.whole()
                {
                    env.clock_hz = hz;
                }
            }
            Item::Const {
                name,
                value,
                domain,
                ..
            } => {
                let default = env.eval(value)?;
                if let Some(domain) = domain {
                    let values = match domain {
                        Domain::Set(list) => list
                            .iter()
                            .map(|e| {
                                Ok((source[e.span.start..e.span.end].to_owned(), env.eval(e)?))
                            })
                            .collect::<Result<Vec<_>>>()?,
                        Domain::Range(low, high) => {
                            let (lo, hi) = (env.eval(low)?, env.eval(high)?);
                            let whole = |v: &Value| match v {
                                Value::Number(r) => r.whole().map(|n| (n, "")),
                                Value::Cycles(r) => r.whole().map(|n| (n, " cycles")),
                                _ => None,
                            };
                            let (Some((a, unit)), Some((b, unit_b))) = (whole(&lo), whole(&hi))
                            else {
                                return Err(Error::new(
                                    low.span,
                                    "a range needs whole numbers or whole cycles at both ends; list the values instead: in [a, b, ...]",
                                ));
                            };
                            if unit != unit_b {
                                return Err(Error::new(
                                    high.span,
                                    "both ends of a range need the same kind (numbers or cycles)",
                                ));
                            }
                            if b < a || b - a >= MAX_RANGE {
                                return Err(Error::new(
                                    high.span,
                                    format!(
                                        "the range holds {} values; it must hold 1 to {MAX_RANGE}",
                                        (b - a + 1).max(0)
                                    ),
                                ));
                            }
                            (a..=b)
                                .map(|n| {
                                    let text = format!("{n}{unit}");
                                    let v = if unit.is_empty() {
                                        Value::Number(crate::value::Ratio::int(n))
                                    } else {
                                        Value::Cycles(crate::value::Ratio::int(n))
                                    };
                                    (text, v)
                                })
                                .collect()
                        }
                    };
                    let domain_text = match domain {
                        Domain::Set(list) => {
                            let (first, last) = (list[0].span.start, list[list.len() - 1].span.end);
                            format!("[{}]", &source[first..last])
                        }
                        Domain::Range(low, high) => {
                            source[low.span.start..high.span.end].to_owned()
                        }
                    };
                    let Some(index) = values.iter().position(|(_, v)| *v == default) else {
                        return Err(Error::new(
                            value.span,
                            format!(
                                "{}'s default is not one of its values {domain_text}",
                                name.text
                            ),
                        ));
                    };
                    out.push(Param {
                        name: name.text.clone(),
                        values,
                        default: index,
                        domain: domain_text,
                    });
                }
                env.consts.insert(name.text.clone(), default);
            }
            _ => {}
        }
    }
    Ok(out)
}

/// The program with each parameter fixed: `choice` maps a parameter's name to
/// one of its values' source text; parameters not named keep their default.
pub(crate) fn specialize(source: &str, choice: &HashMap<String, String>) -> Result<String> {
    let items = parse(source)?;
    let mut edits = Vec::new();
    for item in &items {
        if let Item::Const {
            name,
            value,
            domain: Some(_),
            span,
        } = item
        {
            let text = choice
                .get(&name.text)
                .cloned()
                .unwrap_or_else(|| source[value.span.start..value.span.end].to_owned());
            edits.push((
                span.start,
                span.end,
                format!("const {} = {text}", name.text),
            ));
        }
    }
    let mut out = source.to_owned();
    for (start, end, text) in edits.into_iter().rev() {
        out.replace_range(start..end, &text);
    }
    Ok(out)
}

/// `--set NAME=VALUE` arguments to a choice, each checked against its
/// parameter's domain (VALUE is compared by value: `32 cycles` and `32cycles`
/// name the same member).
pub(crate) fn choose(
    source: &str,
    sets: &[String],
) -> std::result::Result<HashMap<String, String>, String> {
    let params = params(source).map_err(|e| e.message.clone())?;
    let mut choice = HashMap::new();
    for set in sets {
        let Some((name, text)) = set.split_once('=') else {
            return Err(format!("--set {set}: expected NAME=VALUE"));
        };
        let (name, text) = (name.trim(), text.trim());
        let Some(param) = params.iter().find(|p| p.name == name) else {
            let known: Vec<_> = params.iter().map(|p| p.name.as_str()).collect();
            return Err(if known.is_empty() {
                format!("--set {name}: this program declares no `param`")
            } else {
                format!(
                    "--set {name}: no parameter named {name}; parameters: {}",
                    known.join(", ")
                )
            });
        };
        // `32cycles` as `32 cycles`: the shell form of a quantity.
        let digits = text.chars().take_while(|c| c.is_ascii_digit()).count();
        let text = if digits > 0
            && text[digits..]
                .chars()
                .next()
                .is_some_and(|c| c.is_ascii_alphabetic())
        {
            format!("{} {}", &text[..digits], &text[digits..])
        } else {
            text.to_owned()
        };
        let probe = format!("{}\nconst SET__ = {text}\n", clock_line(source));
        let value = params_value(&probe).map_err(|e| format!("--set {name}={text}: {e}"))?;
        let Some((member, _)) = param.values.iter().find(|(_, v)| *v == value) else {
            return Err(format!(
                "--set {name}={text}: not one of its values {}",
                param.domain
            ));
        };
        choice.insert(name.to_owned(), member.clone());
    }
    Ok(choice)
}

fn clock_line(source: &str) -> String {
    parse(source)
        .ok()
        .and_then(|items| {
            items.iter().find_map(|i| match i {
                Item::Clock(e) => Some(format!("clock {}", &source[e.span.start..e.span.end])),
                _ => None,
            })
        })
        .unwrap_or_default()
}

fn params_value(probe: &str) -> std::result::Result<Value, String> {
    let items = parse(probe).map_err(|e| e.message.clone())?;
    let mut env = Env::default();
    for item in &items {
        match item {
            Item::Clock(expr) => {
                if let Ok(Value::Hertz(hz)) = env.eval(expr) {
                    env.clock_hz = hz.whole().unwrap_or(0);
                }
            }
            Item::Const { value, .. } => return env.eval(value).map_err(|e| e.message.clone()),
            _ => {}
        }
    }
    Err("not a value".into())
}

/// Every member, as a choice per parameter, in declaration order (the last
/// parameter varies fastest). `None` when there are more than `max`.
pub(crate) fn members(params: &[Param], max: usize) -> Option<Vec<Vec<(String, String)>>> {
    let total = params
        .iter()
        .try_fold(1usize, |n, p| n.checked_mul(p.values.len()))?;
    if total > max {
        return None;
    }
    let mut out = vec![Vec::new()];
    for p in params {
        out = out
            .into_iter()
            .flat_map(|prefix| {
                p.values.iter().map(move |(text, _)| {
                    let mut m = prefix.clone();
                    m.push((p.name.clone(), text.clone()));
                    m
                })
            })
            .collect();
    }
    Some(out)
}

#[cfg(test)]
mod tests {
    use super::*;

    const SRC: &str = "clock 50 MHz\nparam BITS = 8 in 5..=8\nparam BIT = 64 cycles in [32 cycles, 64 cycles]\nconst HALF = BIT / 2\n";

    #[test]
    fn enumerates_a_family() {
        let p = params(SRC).unwrap();
        assert_eq!(p.len(), 2);
        assert_eq!(p[0].values.len(), 4);
        assert_eq!(p[0].values[p[0].default].0, "8");
        assert_eq!(p[1].values[p[1].default].0, "64 cycles");
        assert_eq!(members(&p, 100).unwrap().len(), 8);
        assert!(members(&p, 7).is_none());
    }

    #[test]
    fn specializes_to_consts() {
        let choice = choose(SRC, &["BITS=6".into(), "BIT=32cycles".into()]).unwrap();
        let out = specialize(SRC, &choice).unwrap();
        assert!(out.contains("const BITS = 6\n"));
        assert!(out.contains("const BIT = 32 cycles\n"));
        assert!(!out.contains("param"));
        assert!(params(&out).unwrap().is_empty());
    }

    #[test]
    fn refuses_values_outside_the_domain() {
        assert!(
            choose(SRC, &["BITS=9".into()])
                .unwrap_err()
                .contains("not one of its values 5..=8")
        );
        assert!(
            choose(SRC, &["NOPE=1".into()])
                .unwrap_err()
                .contains("parameters: BITS, BIT")
        );
        let bad = "param BITS = 9 in 5..=8\n";
        assert!(
            params(bad)
                .unwrap_err()
                .message
                .contains("default is not one of its values")
        );
    }
}
