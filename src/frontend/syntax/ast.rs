//! The parsed program, before names are resolved or hardware is assigned.
use crate::diagnostic::Span;

#[derive(Clone, Debug)]
pub(crate) struct Name {
    pub text: String,
    pub span: Span,
}

#[derive(Clone, Debug)]
pub(crate) enum Item {
    /// Internal selector lowered from `contexts(phase) { ... }`.
    Contexts(Expr),
    /// `context 1 { pin tx: out = other.out }`: override existing resources.
    Context { index: Expr, body: Vec<Item> },
    /// `clock 50 MHz`
    Clock(Expr),
    /// `const BIT = 64 cycles`, or a family parameter `param BITS = 8 in
    /// 5..=8` / `param BIT = 64 cycles in [32 cycles, 64 cycles]`: a constant
    /// whose value is its default unless a member is chosen (`--set`,
    /// `spatial family`). `span` covers the whole declaration.
    Const {
        name: Name,
        value: Expr,
        domain: Option<Domain>,
        span: Span,
    },
    /// `pin tx @ [1, 2]: out = sender.out`, or `pin dp: out = d_plus while
    /// sending`: driven only while the fabric level after `while` is high
    /// (the mesh's pad enable), and read as an input otherwise.
    Pin {
        name: Name,
        pads: Option<Vec<Expr>>,
        mode: Name,
        source: Option<Expr>,
        enable: Option<Expr>,
    },
    /// `timer bit { ... }`, `shifter sender { ... }`, `counter sent { ... }`
    Tile {
        kind: Name,
        name: Name,
        fields: Vec<Field>,
    },
    /// Capture parallel input bits on an external clock edge.
    ParallelReceive { name: Name, fields: Vec<Field> },
    /// `reg selected init 1 = begin || selected`; with `on bit.tick` it
    /// updates only on that pulse instead of every cycle.
    Reg {
        name: Name,
        init: Option<Expr>,
        on: Option<Expr>,
        value: Expr,
    },
    /// `event begin, finish`
    Event(Vec<Name>),
    /// `flag sending = 0, ending = 1`: controller levels, zero by default.
    Flag(Vec<(Name, Option<Expr>)>),
    /// A protocol transition table mapped to one spatial control actor.
    Protocol {
        name: Name,
        input: Expr,
        input2: Option<Expr>,
        transitions: Vec<ProtocolTransition>,
    },
    /// `export stream send: host -> sender` or `export packets ...`
    Stream {
        name: Name,
        from: Expr,
        to: Expr,
        packets: bool,
        stages: Vec<ByteStage>,
    },
    /// `export fn transfer(...) -> bytes { ... }` or a private `fn`.
    Fn {
        exported: bool,
        name: Name,
        params: Vec<Param>,
        returns: Option<Type>,
        body: Vec<Stmt>,
    },
    /// `test "loopback" [step_timeout duration] { ... }`
    Test {
        name: Name,
        body: Vec<Stmt>,
        step_timeout: Option<Expr>,
    },
    /// `always "cs idles high" { expr }`
    Always { name: Name, condition: Expr },
    /// `machine bus { state IDLE { on start -> ADDRESS } ... }`: a state
    /// machine described by behaviour (README, State machines).
    Machine {
        name: Name,
        states: Vec<MachineState>,
    },
    /// `compare addressed on rx { value: 0x90, mask: 0xFE }`: each word the
    /// shifter receives pulses `.match` or `.mismatch`.
    Compare {
        name: Name,
        shifter: Name,
        fields: Vec<Field>,
    },
}

/// One state of a `machine`: its `on EVENT -> STATE` lines in priority order.
#[derive(Clone, Debug)]
pub(crate) struct MachineState {
    pub name: Name,
    pub on: Vec<(Expr, Name)>,
}

/// A state/input row in a protocol actor's transition table.
#[derive(Clone, Debug)]
pub(crate) struct ProtocolTransition {
    pub from: Expr,
    pub input_high: bool,
    pub input2_high: bool,
    pub to: Expr,
    pub action: Option<Expr>,
}

/// `name: value`, or a bare flag such as `pulse`.
#[derive(Clone, Debug)]
pub(crate) struct Field {
    pub name: Name,
    pub value: Option<Expr>,
}

#[derive(Clone, Debug)]
pub(crate) struct Param {
    pub name: Name,
    pub ty: Type,
}

/// `u8`, `bytes via bits`, `u8 in 1..=16`
#[derive(Clone, Debug)]
pub(crate) struct Type {
    pub name: Name,
    pub via: Option<Name>,
    pub range: Option<(Expr, Expr)>,
}

#[derive(Clone, Debug)]
pub(crate) struct Stmt {
    pub kind: StmtKind,
    pub span: Span,
}

#[derive(Clone, Debug)]
pub(crate) enum StmtKind {
    Fire(Name),
    /// `wait x`, or `wait next x` to ignore events that happened earlier.
    Wait {
        signal: Expr,
        next: bool,
    },
    Repeat {
        count: Expr,
        body: Vec<Stmt>,
    },
    For {
        var: Name,
        iter: Expr,
        body: Vec<Stmt>,
    },
    /// Explicitly interleave two static shifter transfers from one SRAM table.
    Parallel(Vec<Stmt>),
    If {
        condition: Expr,
        then: Vec<Stmt>,
        otherwise: Vec<Stmt>,
    },
    Reply(Expr),
    Fail(Name),
    /// `expect a == b`, or `expect call fails "reason"`.
    Expect {
        condition: Expr,
        fails: Option<Name>,
    },
    Attach {
        peer: Expr,
        alias: Option<Name>,
    },
    Wire {
        from: Expr,
        to: Expr,
    },
    /// `sender.set { frame: [...] }`
    Set {
        target: Expr,
        fields: Vec<Field>,
    },
    Assign {
        target: Expr,
        value: Expr,
    },
    Expr(Expr),
}

/// A family parameter's values: `lo..=hi` (whole numbers or durations) or
/// an explicit list.
#[derive(Clone, Debug)]
pub(crate) enum Domain {
    Range(Expr, Expr),
    Set(Vec<Expr>),
}

#[derive(Clone, Debug)]
pub(crate) struct Expr {
    pub kind: ExprKind,
    pub span: Span,
}

#[derive(Clone, Debug)]
pub(crate) enum ExprKind {
    Int(i128),
    /// `64 cycles`, `50 MHz`, `2 us`
    Quantity(i128, String),
    Str(String),
    Name(String),
    Field(Box<Expr>, Name),
    Call(Box<Expr>, Vec<Arg>),
    List(Vec<Expr>),
    Unary(&'static str, Box<Expr>),
    Binary(&'static str, Box<Expr>, Box<Expr>),
    If(Box<Expr>, Box<Expr>, Box<Expr>),
}

#[derive(Clone, Debug)]
pub(crate) struct Arg {
    pub name: Option<Name>,
    pub value: Expr,
}

/// An ordered hardware byte stage on an exported connection.
#[derive(Clone, Debug)]
pub(crate) struct ByteStage {
    pub kind: Name,
    pub fields: Vec<Field>,
}
