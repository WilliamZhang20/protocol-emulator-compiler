// Window-switch topology, independent of placement and encoded bitstream.
// Included inside the dialect implementation namespace.
class WindowTopologyOp : public Op<WindowTopologyOp, OpTrait::ZeroOperands,
                                   OpTrait::ZeroResults, OpTrait::ZeroRegions> {
public:
  SPATIAL_OP_COMMON(WindowTopologyOp, "spatial.window_topology")
  LogicalResult verify() {
    auto *op = getOperation();
    for (StringRef field : {"rows", "cols", "tracks"})
      if (!positiveI64(op, field))
        return emitOpError() << "requires positive i64 " << field;
    if (!nonnegativeI64(op, "turn_split"))
      return emitOpError("requires nonnegative i64 turn_split");
    auto rows = op->getAttrOfType<IntegerAttr>("rows").getInt();
    auto cols = op->getAttrOfType<IntegerAttr>("cols").getInt();
    auto tracks = op->getAttrOfType<IntegerAttr>("tracks").getInt();
    auto split = op->getAttrOfType<IntegerAttr>("turn_split").getInt();
    if (rows > 4096 || cols > 4096 || rows * cols > 65536)
      return emitOpError("grid is too large");
    if (split > tracks) return emitOpError("turn_split exceeds track count");
    auto windows = op->getAttrOfType<ArrayAttr>("windows");
    if (!windows || windows.empty()) return emitOpError("requires nonempty windows");
    std::set<int64_t> covered;
    std::set<std::vector<int64_t>> seenWindows;
    for (Attribute raw : windows) {
      auto window = dyn_cast<ArrayAttr>(raw);
      if (!window || window.empty() || window.size() > 4)
        return emitOpError("each window must contain one to four cells");
      std::set<int64_t> cells;
      for (Attribute member : window) {
        auto cell = dyn_cast<IntegerAttr>(member);
        if (!cell || !cell.getType().isInteger(64) || cell.getInt() < 0 ||
            cell.getInt() >= rows * cols)
          return emitOpError("window cell must be an in-range i64 index");
        if (!cells.insert(cell.getInt()).second)
          return emitOpError("window contains a duplicate cell");
        covered.insert(cell.getInt());
      }
      std::vector<int64_t> key(cells.begin(), cells.end());
      if (!seenWindows.insert(key).second)
        return emitOpError("duplicate window");
    }
    if (covered.size() != static_cast<size_t>(rows * cols))
      return emitOpError("windows must cover every cell");
    return success();
  }
};
