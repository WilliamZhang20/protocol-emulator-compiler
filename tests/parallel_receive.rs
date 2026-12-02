//! Source capture semantics are checked before target allocation.
use spatial::visit_frontend_items;

const SOURCE: &str = include_str!("../experiments/heldout/sd_parallel_receive.spt");

#[test]
fn emits_parallel_capture() {
    let mut operations = Vec::new();
    visit_frontend_items(SOURCE, |op| operations.push(op)).unwrap();
    let capture = operations
        .iter()
        .find(|op| op.contains("spatial.parallel_receive"))
        .unwrap();
    assert!(capture.contains("min_period = 60 : i64"));
    assert!(capture.contains("arm_edges = 1 : i64"));
    assert!(capture.contains("symbols = 8 : i64"));
    assert!(capture.contains("drain_edges = 3 : i64"));
}

#[test]
fn rejects_invalid_capture() {
    for bad in [
        SOURCE.replace("min_period: 60 cycles", "min_period: 0 cycles"),
        SOURCE.replace("symbols: 8", "symbols: 0"),
        SOURCE.replace("data: [dat0, dat1, dat2, dat3]", "data: []"),
        SOURCE.replace("clock: sd_clk.rise", "clock: sd_clk"),
        SOURCE.replace("drain_edges: 3", "missing: 3"),
        SOURCE.replace("padding: 0", "padding: 2"),
    ] {
        assert!(visit_frontend_items(&bad, |_| {}).is_err());
    }
}
