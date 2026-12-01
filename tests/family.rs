//! Protocol families: `param` declarations, member choice and enumeration
//! (docs/PROGRAMMING_MODEL.md section 5, step F1).

const UART: &str = include_str!("../examples/uart_family.spt");

#[test]
fn the_uart_family_has_eight_members() {
    let params = spatial::family(UART).unwrap();
    let names: Vec<_> = params.iter().map(|p| p.name.as_str()).collect();
    assert_eq!(names, ["BIT", "BITS"]);
    assert_eq!(
        params[0].values,
        ["16 cycles", "32 cycles", "64 cycles", "128 cycles"]
    );
    assert_eq!(params[0].values[params[0].default], "64 cycles");
    assert_eq!(params[1].values, ["7", "8"]);
    let members = spatial::family_members(UART, 256).unwrap().unwrap();
    assert_eq!(members.len(), 8);
    assert_eq!(members[0], ["BIT=16 cycles", "BITS=7"]);
    assert!(spatial::family_members(UART, 7).unwrap().is_none());
}

#[test]
fn a_member_is_an_ordinary_program() {
    let text = spatial::family_member(UART, &["BIT=32cycles".into(), "BITS=7".into()]).unwrap();
    assert!(text.contains("const BIT = 32 cycles\n"));
    assert!(text.contains("const BITS = 7\n"));
    assert!(spatial::family(&text).unwrap().is_empty());
    // The member compiles through the frontend like any program, and so
    // does the family itself (with its defaults).
    spatial::test_plan(&text).unwrap();
    spatial::test_plan(UART).unwrap();
}

#[test]
fn unnamed_parameters_keep_their_defaults() {
    let text = spatial::family_member(UART, &["BITS=7".into()]).unwrap();
    assert!(text.contains("const BIT = 64 cycles\n"));
}

#[test]
fn choices_outside_the_domain_are_refused() {
    let err = spatial::family_member(UART, &["BITS=9".into()]).unwrap_err();
    assert!(err.contains("not one of its values 7..=8"), "{err}");
    let err = spatial::family_member(UART, &["BIT=48cycles".into()]).unwrap_err();
    assert!(err.contains("not one of its values [16 cycles"), "{err}");
    let err = spatial::family_member(UART, &["WIDTH=8".into()]).unwrap_err();
    assert!(err.contains("parameters: BIT, BITS"), "{err}");
}

#[test]
fn a_default_outside_its_domain_is_an_error_at_the_declaration() {
    let src = "param BITS = 9 in 5..=8\n";
    let err = spatial::family(src).unwrap_err();
    assert!(
        err.message
            .contains("default is not one of its values 5..=8")
    );
    assert_eq!(&src[err.span.start..err.span.end], "9");
}

#[test]
fn a_range_must_be_whole_and_bounded() {
    assert!(spatial::family("param X = 1 in 1..=100000\n").is_err());
    assert!(spatial::family("param X = 2 in 3..=1\n").is_err());
    let ok = spatial::family("param X = 3 in 3..=3\n").unwrap();
    assert_eq!(ok[0].values, ["3"]);
}
