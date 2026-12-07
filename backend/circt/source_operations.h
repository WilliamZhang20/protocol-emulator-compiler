// Source operations validate MLIR attributes directly; JSON is not part of
// the CIRCT representation or verifier.
static bool sourceString(DictionaryAttr dict, StringRef key, StringRef expected) {
  auto value = dict ? dict.getAs<StringAttr>(key) : StringAttr();
  return value && value.getValue() == expected;
}
static bool sourceInteger(DictionaryAttr dict, StringRef key, int64_t expected) {
  auto value = dict ? dict.getAs<IntegerAttr>(key) : IntegerAttr();
  return value && value.getType().isInteger(64) && value.getInt() == expected;
}
static bool sourceDecimal(DictionaryAttr dict, StringRef key, int64_t expected) {
  auto value = dict ? dict.getAs<StringAttr>(key) : StringAttr();
  int64_t number = 0;
  return value && !value.getValue().getAsInteger(10, number) && number == expected;
}

// Reject attribute kinds that the source dialect does not define. This also
// prevents malformed IR from reaching either frontend bridge.
static bool isSourceValue(Attribute value) {
  if (!value) return false;
  if (isa<UnitAttr, BoolAttr, StringAttr>(value)) return true;
  if (auto number = dyn_cast<IntegerAttr>(value)) return number.getType().isInteger(64);
  if (auto values = dyn_cast<ArrayAttr>(value)) {
    for (auto child : values) if (!isSourceValue(child)) return false;
    return true;
  }
  if (auto values = dyn_cast<DictionaryAttr>(value)) {
    for (auto child : values) if (!isSourceValue(child.getValue())) return false;
    return true;
  }
  return false;
}

class FrontendItemOp : public Op<FrontendItemOp, OpTrait::ZeroOperands, OpTrait::ZeroResults, OpTrait::ZeroRegions> {
public:
  SPATIAL_OP_COMMON(FrontendItemOp, "spatial.frontend_item")
  LogicalResult verify() {
    auto kind = getOperation()->getAttrOfType<StringAttr>("kind");
    auto item = getOperation()->getAttrOfType<DictionaryAttr>("item");
    if (!kind || kind.getValue().empty() || !isSourceValue(item) || !sourceString(item, "kind", kind.getValue()))
      return emitOpError("requires kind matching the structured item");
    return success();
  }
};
class ProtocolOp : public Op<ProtocolOp, OpTrait::ZeroOperands, OpTrait::ZeroResults, OpTrait::ZeroRegions> {
public:
  SPATIAL_OP_COMMON(ProtocolOp, "spatial.protocol")
  LogicalResult verify() {
    auto *op = getOperation();
    auto name = op->getAttrOfType<StringAttr>("name");
    auto states = op->getAttrOfType<IntegerAttr>("states");
    auto initial = op->getAttrOfType<IntegerAttr>("initial_state");
    auto inputs = op->getAttrOfType<ArrayAttr>("inputs");
    auto rows = op->getAttrOfType<ArrayAttr>("rows");
    auto protocol = op->getAttrOfType<DictionaryAttr>("protocol");
    if (!name || name.getValue().empty() || !positiveI64(op, "states") || !nonnegativeI64(op, "initial_state") ||
        !states || !initial || initial.getInt() >= states.getInt() ||
        !inputs || inputs.empty() || inputs.size() > 8 || !rows || !isSourceValue(protocol))
      return emitOpError("requires valid name, state counts, inputs, rows and protocol");
    auto rawInputs = protocol.getAs<ArrayAttr>("inputs"), rawRows = protocol.getAs<ArrayAttr>("transitions");
    if (!sourceString(protocol, "name", name.getValue()) || !sourceInteger(protocol, "states", states.getInt()) ||
        !sourceInteger(protocol, "initial_state", initial.getInt()) || !rawInputs || rawInputs.size() != inputs.size() ||
        !rawRows || rawRows.size() != rows.size()) return emitOpError("protocol attributes do not match");
    for (size_t i = 0; i < inputs.size(); ++i) {
      auto input = dyn_cast<StringAttr>(inputs[i]);
      auto raw = dyn_cast<DictionaryAttr>(rawInputs[i]);
      if (!input || !raw) return emitOpError("invalid input");
      std::string expected;
      if (sourceString(raw, "kind", "constant")) {
        auto value = raw.getAs<BoolAttr>("value");
        if (!value) return emitOpError("constant input requires a Boolean");
        expected = value.getValue() ? "constant:1" : "constant:0";
      } else if (sourceString(raw, "kind", "resource")) {
        auto resource = raw.getAs<StringAttr>("name");
        if (!resource || resource.getValue().empty()) return emitOpError("resource input requires a name");
        expected = "resource:" + resource.getValue().str();
        if (auto output = raw.getAs<StringAttr>("output")) expected += "." + output.getValue().str();
      } else return emitOpError("unknown input kind");
      if (input.getValue() != expected) return emitOpError("input attributes do not match");
    }
    std::set<std::pair<int64_t, int64_t>> seen;
    for (size_t i = 0; i < rows.size(); ++i) {
      auto row = dyn_cast<DictionaryAttr>(rows[i]), raw = dyn_cast<DictionaryAttr>(rawRows[i]);
      if (!row || !raw) return emitOpError("invalid transition row");
      auto from = row.getAs<IntegerAttr>("from"), mask = row.getAs<IntegerAttr>("input_mask");
      auto to = row.getAs<IntegerAttr>("to"), action = row.getAs<IntegerAttr>("action");
      if (!from || !mask || !to || !action || !from.getType().isInteger(64) || !mask.getType().isInteger(64) ||
          !to.getType().isInteger(64) || !action.getType().isInteger(64) || from.getInt() < 0 || from.getInt() >= states.getInt() ||
          to.getInt() < 0 || to.getInt() >= states.getInt() || mask.getInt() < 0 || mask.getInt() >= (int64_t(1) << inputs.size()) ||
          action.getInt() < 0 || !seen.insert({from.getInt(), mask.getInt()}).second)
        return emitOpError("invalid or duplicate transition row");
      auto rawBits = raw.getAs<ArrayAttr>("inputs");
      if (!rawBits || rawBits.size() != inputs.size() || !sourceInteger(raw, "from", from.getInt()) || !sourceInteger(raw, "to", to.getInt()))
        return emitOpError("row attributes do not match");
      int64_t expectedMask = 0;
      for (size_t bit = 0; bit < rawBits.size(); ++bit) {
        auto value = dyn_cast<BoolAttr>(rawBits[bit]);
        if (!value) return emitOpError("row input must be Boolean");
        if (value.getValue()) expectedMask |= int64_t(1) << bit;
      }
      auto rawAction = raw.get("action");
      auto actionValue = dyn_cast_or_null<IntegerAttr>(rawAction);
      if (!rawAction || (!isa<UnitAttr>(rawAction) && !actionValue) || (actionValue && actionValue.getInt() <= 0) ||
          action.getInt() != (actionValue ? actionValue.getInt() : 0) || mask.getInt() != expectedMask)
        return emitOpError("action or input mask does not match");
    }
    return success();
  }
};
class MachineOp : public Op<MachineOp, OpTrait::ZeroOperands, OpTrait::ZeroResults, OpTrait::ZeroRegions> {
public:
  SPATIAL_OP_COMMON(MachineOp, "spatial.machine")
  LogicalResult verify() {
    auto name = getOperation()->getAttrOfType<StringAttr>("name");
    auto states = getOperation()->getAttrOfType<ArrayAttr>("states");
    if (!name || name.getValue().empty() || !states || states.empty() || !isSourceValue(states))
      return emitOpError("requires a name and states");
    std::set<std::string> names;
    for (Attribute raw : states) {
      auto st = dyn_cast<DictionaryAttr>(raw);
      auto n = st ? st.getAs<StringAttr>("name") : StringAttr();
      if (!n || n.getValue().empty() || !names.insert(n.getValue().str()).second)
        return emitOpError("states require unique nonempty names");
    }
    for (size_t i = 0; i < states.size(); ++i) {
      auto st = cast<DictionaryAttr>(states[i]);
      auto edges = st.getAs<ArrayAttr>("transitions");
      if (!edges) return emitOpError("state requires transitions");
      for (size_t j = 0; j < edges.size(); ++j) {
        auto edge = dyn_cast<DictionaryAttr>(edges[j]);
        auto to = edge ? edge.getAs<StringAttr>("to") : StringAttr();
        auto event = edge ? edge.getAs<DictionaryAttr>("event") : DictionaryAttr();
        if (!to || !names.count(to.getValue().str()) || !event)
          return emitOpError("invalid transition destination or event");
      }
    }
    return success();
  }
};
class ParallelReceiveOp : public Op<ParallelReceiveOp, OpTrait::ZeroOperands, OpTrait::ZeroResults, OpTrait::ZeroRegions> {
public:
  SPATIAL_OP_COMMON(ParallelReceiveOp, "spatial.parallel_receive")
  LogicalResult verify() {
    auto *op = getOperation();
    auto name = op->getAttrOfType<StringAttr>("name"), clock = op->getAttrOfType<StringAttr>("clock"), edge = op->getAttrOfType<StringAttr>("edge");
    auto inputs = op->getAttrOfType<ArrayAttr>("inputs");
    auto period = op->getAttrOfType<IntegerAttr>("min_period"), setup = op->getAttrOfType<IntegerAttr>("setup"), hold = op->getAttrOfType<IntegerAttr>("hold");
    auto clk = op->getAttrOfType<DictionaryAttr>("clock_expr");
    auto data = op->getAttrOfType<ArrayAttr>("input_exprs");
    auto arm = op->getAttrOfType<IntegerAttr>("arm_edges"), symbols = op->getAttrOfType<IntegerAttr>("symbols"), drain = op->getAttrOfType<IntegerAttr>("drain_edges"), padding = op->getAttrOfType<IntegerAttr>("padding");
    if (!positiveI64(op, "min_period") || !nonnegativeI64(op, "setup") || !nonnegativeI64(op, "hold") ||
        !nonnegativeI64(op, "arm_edges") || !positiveI64(op, "symbols") || !nonnegativeI64(op, "drain_edges") ||
        !nonnegativeI64(op, "padding") || padding.getInt() > 1)
      return emitOpError("invalid timing or framing counts");
    if (!name || name.getValue().empty() || !clock || clock.getValue().empty() || !edge ||
        (edge.getValue() != "rise" && edge.getValue() != "fall") || !inputs || inputs.empty() || !isSourceValue(clk) || !isSourceValue(data))
      return emitOpError("requires name, clock, edge and input pins");
    std::set<std::string> seen{clock.getValue().str()};
    for (Attribute raw : inputs) {
      auto pin = dyn_cast<StringAttr>(raw);
      if (!pin || pin.getValue().empty() || !seen.insert(pin.getValue().str()).second)
        return emitOpError("input pins and clock must be nonempty and distinct");
    }
    auto base = clk ? clk.getAs<DictionaryAttr>("object") : DictionaryAttr();
    if (!sourceString(clk, "kind", "field") || !sourceString(clk, "field", edge.getValue()) ||
        !sourceString(base, "kind", "name") || !sourceString(base, "name", clock.getValue()) ||
        !data || data.size() != inputs.size())
      return emitOpError("clock and input expressions must match typed pins");
    for (size_t i = 0; i < inputs.size(); ++i) {
      auto pin = dyn_cast<DictionaryAttr>(data[i]);
      if (!sourceString(pin, "kind", "name") || !sourceString(pin, "name", cast<StringAttr>(inputs[i]).getValue()))
        return emitOpError("inputs must match input expressions");
    }
    return success();
  }
};
class FrontendProgramOp : public Op<FrontendProgramOp, OpTrait::ZeroOperands, OpTrait::ZeroResults,
                                    OpTrait::OneRegion, OpTrait::SingleBlock, OpTrait::NoTerminator> {
public:
  SPATIAL_OP_COMMON(FrontendProgramOp, "spatial.frontend_program")
  LogicalResult verify() {
    auto *op = getOperation();
    auto source = op->getAttrOfType<StringAttr>("source"), schema = op->getAttrOfType<StringAttr>("schema"), clock = op->getAttrOfType<StringAttr>("clock_hz");
    uint64_t clockHz = 0;
    if (!source || source.getValue().empty() || !schema || schema.getValue() != "spatial.logical-program-ir.v1" ||
        !clock || clock.getValue().getAsInteger(10, clockHz) || clockHz == 0)
      return emitOpError("requires source, schema and positive integer clock_hz");
    for (StringRef field : {"limitations"})
      if (!isSourceValue(op->getAttrOfType<ArrayAttr>(field))) return emitOpError() << "requires source attribute array " << field;
    if (!op->getAttrOfType<BoolAttr>("inline_helpers")) return emitOpError("requires inline_helpers Boolean");
    if (op->getRegion(0).empty()) return emitOpError("requires a body block");
    std::set<std::string> inputPins;
    for (Operation &child : op->getRegion(0).front()) {
      if (!isa<FrontendItemOp>(child)) continue;
      auto kind = child.getAttrOfType<StringAttr>("kind");
      auto item = child.getAttrOfType<DictionaryAttr>("item");
      if (!kind || kind.getValue() != "pin") continue;
      if (!item) return emitOpError("pin declaration lacks item");
      if (sourceString(item, "mode", "in")) {
        auto name = item.getAs<StringAttr>("name");
        if (name) inputPins.insert(name.getValue().str());
      }
    }
    for (Operation &child : op->getRegion(0).front()) {
      if (isa<ParallelReceiveOp>(child)) {
        auto pin = child.getAttrOfType<StringAttr>("clock");
        auto inputs = child.getAttrOfType<ArrayAttr>("inputs");
        if (!pin || !inputs || !inputPins.count(pin.getValue().str()))
          return emitOpError("parallel receiver clock must be a declared input pin");
        for (auto raw : inputs) {
          auto input = dyn_cast<StringAttr>(raw);
          if (!input || !inputPins.count(input.getValue().str()))
            return emitOpError("parallel receiver inputs must be declared input pins");
        }
      } else if (child.getName().getStringRef() == "spatial.window.capture") {
        auto pin = child.getAttrOfType<StringAttr>("clock");
        auto inputs = child.getAttrOfType<ArrayAttr>("inputs");
        if (!pin || !inputs || !inputPins.count(pin.getValue().str()))
          return emitOpError("window capture clock must be a declared input pin");
        for (auto raw : inputs) {
          auto input = dyn_cast<StringAttr>(raw);
          if (!input || !inputPins.count(input.getValue().str()))
            return emitOpError("window capture inputs must be declared input pins");
        }
      } else if (!isa<FrontendItemOp, MachineOp, ProtocolOp>(child))
        return emitOpError("body contains an unsupported operation");
    }
    return success();
  }
};
