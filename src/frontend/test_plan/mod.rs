//! Source-level test interface. No target instructions or physical resources.
pub(crate) mod render;
use crate::diagnostic::{Error, Result};
use crate::syntax::ast::{Expr, ExprKind, Item, Name, Stmt, StmtKind};
use crate::value::Env;
use serde_json::{Value as Json, json};
use std::collections::{BTreeMap, HashMap};

#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Direction {
    ToChip,
    FromChip,
}
pub(crate) struct Stream {
    pub direction: Direction,
    pub packets: bool,
}
#[derive(Default)]
pub(crate) struct Exports {
    pub functions: BTreeMap<String, Json>,
    pub fails: Vec<String>,
}
pub(crate) struct TestContext<'a> {
    pub env: Env,
    pub pins: BTreeMap<String, usize>,
    pub streams: BTreeMap<String, Stream>,
    pub exports: Exports,
    pub tests: Vec<(&'a Name, &'a [Stmt], Option<&'a Expr>)>,
    pub invariants: Vec<(&'a Name, &'a Expr)>,
}

fn pads(pins: &[(&Name, Vec<usize>)]) -> Result<BTreeMap<String, usize>> {
    fn augment(
        i: usize,
        pins: &[(&Name, Vec<usize>)],
        owner: &mut [Option<usize>; 8],
        seen: &mut [bool; 8],
    ) -> bool {
        if let Some(&p) = pins[i].1.iter().find(|&&p| owner[p].is_none()) {
            owner[p] = Some(i);
            return true;
        }
        for &p in &pins[i].1 {
            if !seen[p] {
                seen[p] = true;
                if owner[p].is_none_or(|j| augment(j, pins, owner, seen)) {
                    owner[p] = Some(i);
                    return true;
                }
            }
        }
        false
    }
    let mut owner = [None; 8];
    for (i, (name, _)) in pins.iter().enumerate() {
        if !augment(i, pins, &mut owner, &mut [false; 8]) {
            return Err(Error::new(
                name.span,
                format!("no free pad left for `{}`", name.text),
            ));
        }
    }
    Ok(owner
        .iter()
        .enumerate()
        .filter_map(|(p, i)| i.map(|i| (pins[i].0.text.clone(), p)))
        .collect())
}

fn failures(body: &[Stmt], found: &mut Vec<String>) {
    for stmt in body {
        match &stmt.kind {
            StmtKind::Fail(name) if !found.contains(&name.text) => {
                found.push(name.text.clone());
            }
            StmtKind::Repeat { body, .. }
            | StmtKind::For { body, .. }
            | StmtKind::Parallel(body) => failures(body, found),
            StmtKind::If {
                then, otherwise, ..
            } => {
                failures(then, found);
                failures(otherwise, found);
            }
            _ => {}
        }
    }
}

pub(crate) fn from_source<'a>(items: &'a [Item]) -> Result<TestContext<'a>> {
    let env = crate::source_frontend::environment(items)?;
    let mut allowed = Vec::new();
    let mut streams = BTreeMap::new();
    let mut exports = Exports::default();
    let mut tests = Vec::new();
    let mut invariants = Vec::new();
    let mut names = HashMap::new();
    for item in items {
        let name = match item {
            Item::Pin { name, .. }
            | Item::Tile { name, .. }
            | Item::ParallelReceive { name, .. }
            | Item::Reg { name, .. }
            | Item::Protocol { name, .. }
            | Item::Const { name, .. }
            | Item::Stream { name, .. }
            | Item::Fn { name, .. }
            | Item::Machine { name, .. }
            | Item::Compare { name, .. } => Some(name),
            _ => None,
        };
        if let Some(name) = name
            && names.insert(&name.text, name.span).is_some()
        {
            return Err(Error::new(
                name.span,
                format!("`{}` is already declared", name.text),
            ));
        }
        match item {
            Item::ParallelReceive { name, .. } => {
                streams.insert(
                    name.text.clone(),
                    Stream {
                        direction: Direction::FromChip,
                        packets: false,
                    },
                );
            }
            Item::Pin { name, pads, .. } => {
                let choices = match pads {
                    None => (0..8).collect(),
                    Some(list) => list
                        .iter()
                        .map(|e| {
                            let n = env.integer(e)?;
                            if !(0..8).contains(&n) {
                                return Err(Error::new(e.span, "pad must be in 0..7"));
                            }
                            Ok(n as usize)
                        })
                        .collect::<Result<Vec<_>>>()?,
                };
                allowed.push((name, choices));
            }
            Item::Stream {
                name,
                from,
                to,
                packets,
                ..
            } => {
                let host = |e: &Expr| matches!(&e.kind, ExprKind::Name(n) if n == "host");
                let direction = match (host(from), host(to)) {
                    (true, false) => Direction::ToChip,
                    (false, true) => Direction::FromChip,
                    _ => {
                        return Err(Error::new(
                            name.span,
                            "a stream connects the host and a shifter",
                        ));
                    }
                };
                streams.insert(
                    name.text.clone(),
                    Stream {
                        direction,
                        packets: *packets,
                    },
                );
            }
            Item::Fn {
                exported: true,
                name,
                params,
                body,
                ..
            } => {
                let mut args = Vec::new();
                for p in params {
                    let ty = p.ty.name.text.as_str();
                    if ty == "bytes" {
                        args.push(json!({"name": p.name.text, "type": "bytes"}));
                        continue;
                    }
                    let (mut min, mut max) = match ty {
                        "bit" => (0, 1),
                        "u7" => (0, 127),
                        "u8" => (0, 255),
                        _ => {
                            return Err(Error::new(
                                p.ty.name.span,
                                format!("unknown parameter type `{ty}`"),
                            ));
                        }
                    };
                    if let Some((a, b)) = &p.ty.range {
                        let (lo, hi) = (env.integer(a)?, env.integer(b)?);
                        if lo < min || hi > max || lo > hi {
                            return Err(Error::new(
                                a.span.to(b.span),
                                "parameter range is invalid",
                            ));
                        }
                        min = lo;
                        max = hi;
                    }
                    args.push(json!({"name": p.name.text, "type": "int", "min": min, "max": max}));
                }
                exports
                    .functions
                    .insert(name.text.clone(), json!({"params": args}));
                failures(body, &mut exports.fails);
            }
            Item::Fn { body, .. } => failures(body, &mut exports.fails),
            Item::Test {
                name,
                body,
                step_timeout,
            } => tests.push((name, body.as_slice(), step_timeout.as_ref())),
            Item::Always { name, condition } => invariants.push((name, condition)),
            _ => {}
        }
    }
    Ok(TestContext {
        env,
        pins: pads(&allowed)?,
        streams,
        exports,
        tests,
        invariants,
    })
}
