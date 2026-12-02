//! Emit source declarations directly from syntax as MLIR attributes.
//! Constructs not yet implemented here temporarily use the legacy item walker.
use crate::diagnostic::{Error, Result};
use crate::syntax::ast::{Expr, ExprKind, Field, Item, Stmt, StmtKind, Type};
use crate::value::{Env, Value};
use std::collections::BTreeSet;

fn string(value: &str) -> String {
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
fn list(values: impl IntoIterator<Item = String>) -> String {
    format!("[{}]", values.into_iter().collect::<Vec<_>>().join(", "))
}
fn optional(value: Option<&Expr>) -> String {
    value.map_or_else(|| "unit".into(), expression)
}
fn expression(e: &Expr) -> String {
    let content = match &e.kind {
        ExprKind::Int(n) => format!("kind = \"integer\", value = {}", string(&n.to_string())),
        ExprKind::Quantity(n, unit) => format!(
            "kind = \"quantity\", value = {}, unit = {}",
            string(&n.to_string()),
            string(unit)
        ),
        ExprKind::Str(v) => format!("kind = \"string\", value = {}", string(v)),
        ExprKind::Name(v) => format!("kind = \"name\", name = {}", string(v)),
        ExprKind::Field(object, name) => format!(
            "kind = \"field\", object = {}, field = {}",
            expression(object),
            string(&name.text)
        ),
        ExprKind::Call(callee, args) => format!(
            "kind = \"call\", callee = {}, args = {}",
            expression(callee),
            list(args.iter().map(|a| {
                format!(
                    "{{name = {}, value = {}}}",
                    a.name
                        .as_ref()
                        .map_or_else(|| "unit".into(), |n| string(&n.text)),
                    expression(&a.value)
                )
            }))
        ),
        ExprKind::List(values) => format!(
            "kind = \"list\", values = {}",
            list(values.iter().map(expression))
        ),
        ExprKind::Unary(op, value) => format!(
            "kind = \"unary\", op = {}, value = {}",
            string(op),
            expression(value)
        ),
        ExprKind::Binary(op, left, right) => format!(
            "kind = \"binary\", op = {}, left = {}, right = {}",
            string(op),
            expression(left),
            expression(right)
        ),
        ExprKind::If(condition, yes, no) => format!(
            "kind = \"if\", condition = {}, yes = {}, no = {}",
            expression(condition),
            expression(yes),
            expression(no)
        ),
    };
    format!(
        "{{{content}, source_span = [{} : i64, {} : i64]}}",
        e.span.start, e.span.end
    )
}
fn fields(values: &[Field]) -> String {
    list(values.iter().map(|f| {
        format!(
            "{{name = {}, value = {}}}",
            string(&f.name.text),
            optional(f.value.as_ref())
        )
    }))
}
fn ty(t: &Type) -> String {
    let via = t
        .via
        .as_ref()
        .map_or_else(|| "unit".into(), |n| string(&n.text));
    let range = t.range.as_ref().map_or_else(
        || "unit".into(),
        |(a, b)| list([expression(a), expression(b)]),
    );
    format!(
        "{{name = {}, via = {via}, range = {range}}}",
        string(&t.name.text)
    )
}
fn operations(body: &[Stmt]) -> String {
    list(body.iter().map(|stmt| {
        let value = match &stmt.kind {
            StmtKind::Fire(n) => format!("op = \"fire\", event = {}", string(&n.text)),
            StmtKind::Wait { signal, next } => format!(
                "op = \"wait\", signal = {}, next = {next}",
                expression(signal)
            ),
            StmtKind::Repeat { count, body } => format!(
                "op = \"repeat\", count = {}, body = {}",
                expression(count),
                operations(body)
            ),
            StmtKind::For { var, iter, body } => format!(
                "op = \"for\", variable = {}, iterable = {}, body = {}",
                string(&var.text),
                expression(iter),
                operations(body)
            ),
            StmtKind::Parallel(body) => format!("op = \"parallel\", body = {}", operations(body)),
            StmtKind::If {
                condition,
                then,
                otherwise,
            } => format!(
                "op = \"if\", condition = {}, then = {}, otherwise = {}",
                expression(condition),
                operations(then),
                operations(otherwise)
            ),
            StmtKind::Reply(value) => format!("op = \"reply\", value = {}", expression(value)),
            StmtKind::Fail(message) => {
                format!("op = \"fail\", message = {}", string(&message.text))
            }
            StmtKind::Expect { condition, fails } => format!(
                "op = \"expect\", condition = {}, fails = {}",
                expression(condition),
                fails
                    .as_ref()
                    .map_or_else(|| "unit".into(), |n| string(&n.text))
            ),
            StmtKind::Attach { peer, alias } => format!(
                "op = \"attach\", peer = {}, alias = {}",
                expression(peer),
                alias
                    .as_ref()
                    .map_or_else(|| "unit".into(), |n| string(&n.text))
            ),
            StmtKind::Wire { from, to } => format!(
                "op = \"wire\", from = {}, to = {}",
                expression(from),
                expression(to)
            ),
            StmtKind::Set { target, fields: f } => format!(
                "op = \"set\", target = {}, fields = {}",
                expression(target),
                fields(f)
            ),
            StmtKind::Assign { target, value } => format!(
                "op = \"assign\", target = {}, value = {}",
                expression(target),
                expression(value)
            ),
            StmtKind::Expr(value) => {
                format!("op = \"evaluate\", expression = {}", expression(value))
            }
        };
        format!(
            "{{{value}, source_span = [{} : i64, {} : i64]}}",
            stmt.span.start, stmt.span.end
        )
    }))
}
fn item(kind: &str, content: String) -> String {
    format!(
        "    \"spatial.frontend_item\"() {{kind = {}, item = {{kind = {}, {content}}}}} : () -> ()\n",
        string(kind),
        string(kind)
    )
}

fn width(fields: &[Field], env: &Env, crc: bool) -> String {
    let field = fields
        .iter()
        .find(|f| f.name.text == if crc { "width" } else { "frame" });
    let Some(field) = field else {
        return if crc {
            "unit".into()
        } else {
            "{status = \"known\", bits = \"8\"}".into()
        };
    };
    let value = if crc {
        let Some(v) = field.value.as_ref() else {
            return "{status = \"invalid\", reason = \"width requires a value\"}".into();
        };
        v
    } else {
        let Some(Expr {
            kind: ExprKind::List(parts),
            ..
        }) = field.value.as_ref()
        else {
            return "{status = \"invalid\", reason = \"frame must be a list\"}".into();
        };
        let widths: Vec<_> = parts.iter().filter_map(|part| match &part.kind {
            ExprKind::Call(callee, args) if matches!(&callee.kind, ExprKind::Name(name) if name == "data") => Some(args.first()),
            _ => None,
        }).collect();
        if widths.len() != 1 {
            return "{status = \"invalid\", reason = \"frame must have exactly one data field\"}"
                .into();
        }
        let Some(arg) = widths[0] else {
            return "{status = \"invalid\", reason = \"data field requires a width\"}".into();
        };
        &arg.value
    };
    match env.integer(value) {
        Ok(bits) if bits > 0 => format!(
            "{{status = \"known\", bits = {}}}",
            string(&bits.to_string())
        ),
        Ok(_) => format!(
            "{{status = \"invalid\", reason = {}}}",
            string(if crc {
                "state width must be positive"
            } else {
                "data width must be positive"
            })
        ),
        Err(_) => format!(
            "{{status = \"symbolic\", expression = {}}}",
            expression(value)
        ),
    }
}
fn timings(fields: &[Field], env: &Env) -> String {
    list(fields.iter().filter_map(|f| {
        if f.name.text != "every" && f.name.text != "first" {
            return None;
        }
        let value = f.value.as_ref()?;
        let timing = match env.eval(value) {
            Ok(Value::Cycles(ratio)) => {
                let (n, d) = ratio.parts();
                format!(
                    "{{status = \"known\", numerator = {}, denominator = {}}}",
                    string(&n.to_string()),
                    string(&d.to_string())
                )
            }
            Ok(_) => format!(
                "{{status = \"invalid\", expression = {}}}",
                expression(value)
            ),
            Err(_) => format!(
                "{{status = \"unresolved\", expression = {}}}",
                expression(value)
            ),
        };
        Some(list([string(&f.name.text), timing]))
    }))
}

/// Emit the evaluated source protocol as a CIRCT operation, without building
/// the old Rust logical protocol model or serializing it through JSON.
pub(crate) fn protocol(source: &Item, env: &Env) -> Result<Option<String>> {
    let Item::Protocol {
        name,
        input,
        input2,
        transitions,
    } = source
    else {
        return Ok(None);
    };
    let signal = |expr: &Expr| -> Result<(String, String)> {
        match &expr.kind {
            ExprKind::Int(v @ (0 | 1)) => Ok((
                format!("constant:{v}"),
                format!("{{kind = \"constant\", value = {}}}", *v == 1),
            )),
            ExprKind::Name(n) => Ok((
                format!("resource:{n}"),
                format!(
                    "{{kind = \"resource\", name = {}, output = unit}}",
                    string(n)
                ),
            )),
            ExprKind::Field(object, output) => match &object.kind {
                ExprKind::Name(n) => Ok((
                    format!("resource:{n}.{}", output.text),
                    format!(
                        "{{kind = \"resource\", name = {}, output = {}}}",
                        string(n),
                        string(&output.text)
                    ),
                )),
                _ => Err(Error::new(
                    expr.span,
                    "a protocol input must be a named signal or constant 0/1",
                )),
            },
            _ => Err(Error::new(
                expr.span,
                "a protocol input must be a named signal or constant 0/1",
            )),
        }
    };
    let mut inputs = vec![signal(input)?];
    if let Some(other) = input2 {
        inputs.push(signal(other)?);
    }
    let mut states = 1usize;
    let mut seen = BTreeSet::new();
    let mut rows = Vec::new();
    let mut raw_rows = Vec::new();
    for transition in transitions {
        let state = |expr: &Expr| -> Result<usize> {
            usize::try_from(env.integer(expr)?)
                .ok()
                .and_then(|n| n.checked_add(1).map(|_| n))
                .ok_or_else(|| {
                    Error::new(expr.span, "protocol state must be a nonnegative integer")
                })
        };
        let from = state(&transition.from)?;
        let to = state(&transition.to)?;
        states = states.max(from + 1).max(to + 1);
        let action = transition
            .action
            .as_ref()
            .map(|expr| {
                usize::try_from(env.integer(expr)?)
                    .ok()
                    .filter(|n| *n > 0)
                    .ok_or_else(|| {
                        Error::new(expr.span, "protocol action must be a positive integer")
                    })
            })
            .transpose()?;
        let mut values = vec![transition.input_high];
        if input2.is_some() {
            values.push(transition.input2_high);
        }
        if !seen.insert((from, values.clone())) {
            return Err(Error::new(
                name.span,
                format!(
                    "state {from} has two transitions for input {}{}",
                    if transition.input_high { "high" } else { "low" },
                    input2.as_ref().map_or(String::new(), |_| format!(
                        ", second input {}",
                        if transition.input2_high {
                            "high"
                        } else {
                            "low"
                        }
                    ))
                ),
            ));
        }
        let mask = values
            .iter()
            .enumerate()
            .fold(0usize, |m, (i, b)| m | (usize::from(*b) << i));
        rows.push(format!("{{from = {from} : i64, input_mask = {mask} : i64, to = {to} : i64, action = {} : i64}}", action.unwrap_or(0)));
        raw_rows.push(format!(
            "{{from = {from} : i64, inputs = {}, to = {to} : i64, action = {}}}",
            list(values.iter().map(bool::to_string)),
            action.map_or_else(|| "unit".into(), |a| format!("{a} : i64"))
        ));
    }
    let raw_inputs = list(inputs.iter().map(|(_, raw)| raw.clone()));
    let input_names = list(inputs.iter().map(|(name, _)| string(name)));
    let raw = format!(
        "{{name = {}, states = {states} : i64, initial_state = 0 : i64, inputs = {raw_inputs}, transitions = {}}}",
        string(&name.text),
        list(raw_rows)
    );
    Ok(Some(format!(
        "    \"spatial.protocol\"() {{name = {}, states = {states} : i64, initial_state = 0 : i64, inputs = {input_names}, rows = {}, protocol = {raw}}} : () -> ()\n",
        string(&name.text),
        list(rows)
    )))
}

pub(crate) fn emit(source: &Item, env: &Env) -> String {
    emit_with_context(source, env, false)
}
fn emit_with_context(source: &Item, env: &Env, override_context: bool) -> String {
    match source {
        Item::Clock(value) => item("clock", format!("value = {}", expression(value))),
        Item::Tile {
            kind,
            name,
            fields: f,
        } => {
            let payload = if kind.text == "shifter"
                && (!override_context || f.iter().any(|x| x.name.text == "frame"))
            {
                width(f, env, false)
            } else {
                "unit".into()
            };
            let state = if kind.text == "crc" {
                width(f, env, true)
            } else {
                "unit".into()
            };
            let timing = if kind.text == "timer" {
                timings(f, env)
            } else {
                "[]".into()
            };
            item(
                "resource",
                format!(
                    "name = {}, resource_kind = {}, fields = {}, payload_width = {payload}, state_width = {state}, timings = {timing}",
                    string(&name.text),
                    string(&kind.text),
                    fields(f)
                ),
            )
        }
        Item::ParallelReceive { name, fields: f } => {
            let field = |key: &str| {
                f.iter()
                    .find(|x| x.name.text == key)
                    .and_then(|x| x.value.as_ref())
                    .expect("parallel receive validated")
            };
            let ExprKind::Field(clock, edge) = &field("clock").kind else {
                unreachable!()
            };
            let ExprKind::Name(clock_name) = &clock.kind else {
                unreachable!()
            };
            let ExprKind::List(pins) = &field("data").kind else {
                unreachable!()
            };
            let inputs = list(pins.iter().map(|p| match &p.kind {
                ExprKind::Name(n) => string(n),
                _ => unreachable!(),
            }));
            let timing = |key| {
                env.cycles(field(key), "parallel receive timing", key == "min_period")
                    .expect("validated")
            };
            let count = |key| env.integer(field(key)).expect("validated");
            format!(
                "    \"spatial.parallel_receive\"() {{name = {}, clock = {}, edge = {}, inputs = {inputs}, min_period = {} : i64, setup = {} : i64, hold = {} : i64, arm_edges = {} : i64, symbols = {} : i64, drain_edges = {} : i64, padding = {} : i64, clock_expr = {}, input_exprs = {}}} : () -> ()\n",
                string(&name.text),
                string(clock_name),
                string(&edge.text),
                timing("min_period"),
                timing("setup"),
                timing("hold"),
                count("arm_edges"),
                count("symbols"),
                count("drain_edges"),
                count("padding"),
                expression(field("clock")),
                list(pins.iter().map(expression))
            )
        }
        Item::Const { name, value, .. } => item(
            "constant",
            format!(
                "name = {}, value = {}",
                string(&name.text),
                expression(value)
            ),
        ),
        Item::Pin {
            name,
            pads,
            mode,
            source,
            enable,
        } => {
            let pads = pads
                .as_ref()
                .map_or_else(|| "unit".into(), |p| list(p.iter().map(expression)));
            let enable = enable
                .as_ref()
                .map_or_else(String::new, |v| format!(", enable = {}", expression(v)));
            item(
                "pin",
                format!(
                    "name = {}, pads = {pads}, mode = {}, source = {}{enable}",
                    string(&name.text),
                    string(&mode.text),
                    optional(source.as_ref())
                ),
            )
        }
        Item::Reg {
            name,
            init,
            on,
            value,
        } => item(
            "register",
            format!(
                "name = {}, initial = {}, clock_enable = {}, value = {}",
                string(&name.text),
                optional(init.as_ref()),
                optional(on.as_ref()),
                expression(value)
            ),
        ),
        Item::Event(names) => item(
            "events",
            format!("names = {}", list(names.iter().map(|n| string(&n.text)))),
        ),
        Item::Flag(flags) => item(
            "flags",
            format!(
                "flags = {}",
                list(
                    flags
                        .iter()
                        .map(|(n, v)| list([string(&n.text), optional(v.as_ref())]))
                )
            ),
        ),
        Item::Protocol { name, .. } => item("protocol", format!("name = {}", string(&name.text))),
        Item::Stream {
            name,
            from,
            to,
            packets,
            stages,
        } => item(
            "stream",
            format!(
                "name = {}, from = {}, to = {}, packets = {packets}, element_width_bits = 8 : i64, stages = {}",
                string(&name.text),
                expression(from),
                expression(to),
                list(stages.iter().map(|s| format!(
                    "{{operation = {}, fields = {}}}",
                    string(&s.kind.text),
                    fields(&s.fields)
                )))
            ),
        ),
        Item::Fn {
            exported,
            name,
            params,
            returns,
            body,
        } => item(
            "function",
            format!(
                "name = {}, exported = {exported}, params = {}, returns = {}, body = {}",
                string(&name.text),
                list(
                    params
                        .iter()
                        .map(|p| list([string(&p.name.text), ty(&p.ty)]))
                ),
                returns.as_ref().map_or_else(|| "unit".into(), ty),
                operations(body)
            ),
        ),
        Item::Test {
            name,
            body,
            step_timeout,
        } => item(
            "test",
            format!(
                "name = {}, timeout = {}, body = {}",
                string(&name.text),
                optional(step_timeout.as_ref()),
                operations(body)
            ),
        ),
        Item::Always { name, condition } => item(
            "invariant",
            format!(
                "name = {}, condition = {}",
                string(&name.text),
                expression(condition)
            ),
        ),
        Item::Compare {
            name,
            shifter,
            fields: f,
        } => item(
            "compare",
            format!(
                "name = {}, shifter = {}, fields = {}",
                string(&name.text),
                string(&shifter.text),
                fields(f)
            ),
        ),
        Item::Contexts(signal) => item(
            "context_selector",
            format!("signal = {}", expression(signal)),
        ),
        Item::Context { index, body } => {
            let mut nested = Vec::new();
            for entry in body {
                match entry {
                    Item::Machine { name, states } => nested.push(format!(
                        "{{kind = \"machine\", name = {}, states = {}}}",
                        string(&name.text),
                        list(states.iter().map(|st| format!(
                            "{{name = {}, on = {}}}",
                            string(&st.name.text),
                            list(st.on.iter().map(|(event, to)| format!(
                                "{{event = {}, to = {}}}",
                                expression(event),
                                string(&to.text)
                            )))
                        )))
                    )),
                    Item::ParallelReceive { name, fields: f } => {
                        let field = |key: &str| {
                            f.iter()
                                .find(|x| x.name.text == key)
                                .and_then(|x| x.value.as_ref())
                                .expect("parallel receive validated")
                        };
                        let ExprKind::List(data) = &field("data").kind else {
                            unreachable!()
                        };
                        let cycle = |key| {
                            string(
                                &env.cycles(
                                    field(key),
                                    "parallel receive timing",
                                    key == "min_period",
                                )
                                .expect("validated")
                                .to_string(),
                            )
                        };
                        let count = |key| env.integer(field(key)).expect("validated");
                        nested.push(format!("{{kind = \"parallel_receive\", name = {}, clock = {}, data = {}, min_period_cycles = {}, setup_cycles = {}, hold_cycles = {}, arm_edges = {} : i64, symbols = {} : i64, drain_edges = {} : i64, padding = {} : i64}}", string(&name.text), expression(field("clock")), list(data.iter().map(expression)), cycle("min_period"), cycle("setup"), cycle("hold"), count("arm_edges"), count("symbols"), count("drain_edges"), count("padding")));
                    }
                    _ => {
                        let op = emit_with_context(entry, env, true);
                        let (_, attr) = op.split_once(", item = ").expect("nested source item");
                        nested.push(
                            attr.strip_suffix("} : () -> ()\n")
                                .expect("nested source item end")
                                .to_owned(),
                        );
                    }
                }
            }
            item(
                "context",
                format!("index = {}, body = {}", expression(index), list(nested)),
            )
        }
        Item::Machine { name, states } => {
            let states = list(states.iter().map(|st| {
                format!(
                    "{{name = {}, transitions = {}}}",
                    string(&st.name.text),
                    list(st.on.iter().map(|(event, to)| format!(
                        "{{to = {}, event = {}}}",
                        string(&to.text),
                        expression(event)
                    )))
                )
            }));
            format!(
                "    \"spatial.machine\"() {{name = {}, states = {states}}} : () -> ()\n",
                string(&name.text)
            )
        }
    }
}
