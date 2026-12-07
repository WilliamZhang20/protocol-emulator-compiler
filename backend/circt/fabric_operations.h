// Typed operations at the source-to-window-fabric lowering boundary.
class WindowCaptureOp : public Op<WindowCaptureOp, OpTrait::ZeroOperands,
                                  OpTrait::ZeroResults, OpTrait::ZeroRegions> {
public:
  SPATIAL_OP_COMMON(WindowCaptureOp, "spatial.window.capture")
  LogicalResult verify() {
    auto *op = getOperation();
    auto name = op->getAttrOfType<StringAttr>("name");
    auto clock = op->getAttrOfType<StringAttr>("clock");
    auto edge = op->getAttrOfType<StringAttr>("edge");
    auto inputs = op->getAttrOfType<ArrayAttr>("inputs");
    auto streams = op->getAttrOfType<ArrayAttr>("streams");
    auto resources = op->getAttrOfType<DictionaryAttr>("resources");
    if (!name || name.getValue().empty() || !clock || clock.getValue().empty() ||
        !edge || edge.getValue() != "rise" || !inputs || inputs.size() != 4 || !streams || streams.size() != 3 ||
        !resources || resources.size() != 5)
      return emitOpError("requires a name, rising-edge clock, four data pins, three host streams and five resource requests");
    std::set<std::string> pins{clock.getValue().str()};
    for (Attribute value : inputs) {
      auto pin = dyn_cast<StringAttr>(value);
      if (!pin || pin.getValue().empty() || !pins.insert(pin.getValue().str()).second)
        return emitOpError("clock and four data pins must be distinct nonempty names");
    }
    const std::string prefix = "_parallel_" + name.getValue().str() + "_";
    const StringRef suffixes[] = {"d0", "d1", "d23"};
    std::set<std::string> streamNames;
    for (size_t i = 0; i < streams.size(); ++i) {
      auto stream = dyn_cast<StringAttr>(streams[i]);
      if (!stream || stream.getValue() != prefix + suffixes[i].str() ||
          !streamNames.insert(stream.getValue().str()).second)
        return emitOpError("host streams must be the unique d0, d1 and d23 outputs in order");
    }
    for (auto request : {std::pair<StringRef, StringRef>{"lane0_shifter", "lane0"},
                         {"lane1_shifter", "lane1"}, {"paired_shifter", "paired"},
                         {"timer", "twice"}, {"counter", "samples"}}) {
      auto resource = resources.getAs<StringAttr>(request.first);
      if (!resource || resource.getValue() != prefix + request.second.str())
        return emitOpError() << "resource request " << request.first << " must use the " << request.second << " role name";
    }
    for (StringRef field : {"min_period", "setup", "hold", "arm_edges", "symbols",
                            "drain_edges", "padding"})
      if (!nonnegativeI64(op, field)) return emitOpError() << "requires nonnegative i64 " << field;
    if (!positiveI64(op, "min_period") || !positiveI64(op, "symbols"))
      return emitOpError("period and symbol count must be positive");
    if (op->getAttrOfType<IntegerAttr>("min_period").getInt() < 60 ||
        op->getAttrOfType<IntegerAttr>("setup").getInt() < 30 ||
        op->getAttrOfType<IntegerAttr>("hold").getInt() < 30 ||
        op->getAttrOfType<IntegerAttr>("arm_edges").getInt() != 1 ||
        op->getAttrOfType<IntegerAttr>("symbols").getInt() != 8 ||
        op->getAttrOfType<IntegerAttr>("drain_edges").getInt() != 3 ||
        op->getAttrOfType<IntegerAttr>("padding").getInt() != 0)
      return emitOpError("schedule v1 supports >=60-cycle period, >=30-cycle setup/hold, and 1/8/3/0 framing");
    auto schedule = op->getAttrOfType<StringAttr>("schedule");
    if (!schedule || schedule.getValue() != "four_lane_probe_v1")
      return emitOpError("requires the four_lane_probe_v1 schedule");
    return success();
  }
};
