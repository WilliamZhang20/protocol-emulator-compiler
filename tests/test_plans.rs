//! Test plans must preserve the source-level interface independently of mapping.

#[test]
fn protocol_test_plans_match_source_interface_fixtures() {
    let examples = ["uart", "spi", "i2c", "swd", "usb_device_rx", "ethernet_rx"];
    for name in examples {
        let source = std::fs::read_to_string(format!("examples/{name}.spt")).unwrap();
        let expected =
            std::fs::read_to_string(format!("tests/fixtures/plans/examples_{name}.spt.json"))
                .unwrap();
        assert_eq!(
            spatial::test_plan(&source).unwrap(),
            serde_json::from_str::<serde_json::Value>(&expected).unwrap(),
            "{name}"
        );
    }
    let source = std::fs::read_to_string("examples/fabric/i2c_target.spt").unwrap();
    let expected =
        std::fs::read_to_string("tests/fixtures/plans/examples_fabric_i2c_target.spt.json")
            .unwrap();
    assert_eq!(
        spatial::test_plan(&source).unwrap(),
        serde_json::from_str::<serde_json::Value>(&expected).unwrap()
    );
}

#[test]
fn constrained_pads_are_matched_and_invalid_assignments_are_rejected() {
    let plan = spatial::test_plan("pin a @ [0, 1]: in pin b @ [0]: in").unwrap();
    assert_eq!(plan["pins"]["a"], 1);
    assert_eq!(plan["pins"]["b"], 0);
    assert!(spatial::test_plan("pin a @ [8]: in").is_err());
    assert!(spatial::test_plan("pin a @ [0]: in pin b @ [0]: in").is_err());
}
