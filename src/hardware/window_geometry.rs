//! Overlapping-switch geometry shared by placement studies and future mapping.
//! Input is the existing JSON hardware contract; output preserves selector order.
use serde_json::{Value, json};

const DIRECTIONS: [(isize, isize); 4] = [(-1, 0), (1, 0), (0, -1), (0, 1)];

fn number(v: &Value, name: &str) -> Result<usize, String> {
    v.as_u64()
        .and_then(|n| usize::try_from(n).ok())
        .ok_or_else(|| format!("{name} must be a nonnegative integer"))
}

fn neighbour(cell: usize, d: usize, rows: usize, cols: usize) -> Option<usize> {
    let (dr, dc) = DIRECTIONS[d];
    let r = (cell / cols) as isize + dr;
    let c = (cell % cols) as isize + dc;
    (r >= 0 && c >= 0 && r < rows as isize && c < cols as isize)
        .then(|| r as usize * cols + c as usize)
}

/// Produce the switch wire ordering and sink/wire selector lists for a contract.
pub fn overlap(contract: &Value) -> Result<Value, String> {
    let rows = number(&contract["rows"], "rows")?;
    let cols = number(&contract["cols"], "cols")?;
    let n = rows
        .checked_mul(cols)
        .filter(|n| *n > 0)
        .ok_or("empty or oversized grid")?;
    let group = &contract["layout"]["group"];
    if group["overlap"] != true {
        return Err("contract does not have overlapping switches".into());
    }
    let tracks = number(&group["T"], "group.T")?;
    let split = number(&group["split"], "group.split")?;
    let cells = group["cells"]
        .as_array()
        .ok_or("group.cells must be a list")?;
    let mut groups = Vec::<Vec<usize>>::new();
    for g in cells {
        let mut members = g
            .as_array()
            .ok_or("switch members must be a list")?
            .iter()
            .map(|x| number(x, "switch member"))
            .collect::<Result<Vec<_>, _>>()?;
        members.sort_unstable();
        if members.is_empty()
            || members.len() > 4
            || members.iter().any(|c| *c >= n)
            || members.windows(2).any(|w| w[0] == w[1])
        {
            return Err("switch must have 1–4 distinct cells inside the grid".into());
        }
        groups.push(members);
    }
    if (0..n).any(|c| !groups.iter().any(|g| g.contains(&c))) {
        return Err("switches must cover every cell".into());
    }
    let mut adj = Vec::<(usize, usize, usize)>::new();
    for (i, a) in groups.iter().enumerate() {
        for (j, b) in groups.iter().enumerate() {
            if i == j {
                continue;
            }
            let mut first = None;
            for &cell in a {
                if b.contains(&cell) {
                    continue;
                }
                for d in 0..4 {
                    if let Some(other) = neighbour(cell, d, rows, cols)
                        && b.contains(&other)
                        && !a.contains(&other)
                        && first.is_none()
                    {
                        first = Some(d);
                    }
                }
            }
            if let Some(d) = first {
                adj.push((i, j, d));
            }
        }
    }
    let wires: Vec<(usize, usize, usize)> = adj
        .iter()
        .flat_map(|&(i, j, _)| (0..tracks).map(move |t| (i, j, t)))
        .collect();
    let locals = |i: usize| -> Vec<Value> {
        groups[i]
            .iter()
            .flat_map(|&c| (0..4).map(move |k| json!(["local", c, k])))
            .collect()
    };
    let wire_value = |(i, j, t): (usize, usize, usize)| json!(["wire", i, j, t]);
    let mut sinks = Vec::new();
    for c in 0..n {
        let mut inputs = Vec::<Value>::new();
        for (i, g) in groups.iter().enumerate() {
            if !g.contains(&c) {
                continue;
            }
            for input in locals(i)
                .into_iter()
                .chain(wires.iter().filter(|w| w.1 == i).copied().map(wire_value))
            {
                if !inputs.contains(&input) {
                    inputs.push(input);
                }
            }
        }
        sinks.push(inputs);
    }
    let mut sources = Vec::new();
    for &(i, j, t) in &wires {
        let out_dir = adj.iter().find(|(a, b, _)| *a == i && *b == j).unwrap().2;
        let mut inputs = locals(i);
        for &w in &wires {
            if w.1 != i || w.2 != t || w.0 == j {
                continue;
            }
            let in_dir = adj.iter().find(|(a, b, _)| *a == w.0 && *b == i).unwrap().2;
            let straight = in_dir == out_dir;
            let reverse = in_dir == (out_dir ^ 1);
            let vertical = out_dir < 2;
            if straight || (!reverse && (t < split) == vertical) {
                inputs.push(wire_value(w));
            }
        }
        sources.push(inputs);
    }
    Ok(
        json!({"schema":"fabric.overlap.geometry.v1", "groups":groups, "wires":wires,
        "sink_sources":sinks, "wire_sources":sources}),
    )
}
