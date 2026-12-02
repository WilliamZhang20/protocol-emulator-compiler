// Source-level stream dependencies derived from verified CIRCT operations.
// These classifications describe the source model, not window-chip limits.
#pragma once
#include "mlir/IR/BuiltinAttributes.h"
#include "mlir/IR/Operation.h"
#include <map>
#include <string>
#include <vector>

namespace spatial {
using namespace mlir;
struct Reference {
  std::string name, output, resolution, signalKind;
  bool hasOutput;
};

class SourceGraph {
  std::map<std::string, std::string> symbols;
  static StringRef str(DictionaryAttr value, StringRef key) {
    auto attr = value ? value.getAs<StringAttr>(key) : StringAttr();
    return attr ? attr.getValue() : StringRef();
  }
  void declare(StringRef name, StringRef kind) {
    if (name.empty()) return;
    auto [it, inserted] = symbols.emplace(name.str(), kind.str());
    if (!inserted) it->second = "ambiguous";
  }
public:
  Reference reference(StringRef name, StringRef output, bool hasOutput) const {
    auto it = symbols.find(name.str());
    std::string resolution = it == symbols.end() ? "unresolved" : it->second;
    StringRef c(resolution);
    StringRef signal = "not_signal";
    if (c == "unresolved" || c == "ambiguous") signal = "unknown";
    else if (!hasOutput && (c == "pin" || c == "register" || c == "flag")) signal = "level";
    else if (!hasOutput && c == "event") signal = "pulse";
    else if (hasOutput) {
      if ((c == "pin" && (output == "rise" || output == "fall")) ||
          (c == "timer" && (output == "tick" || output == "rise" || output == "fall")) ||
          (c == "shifter" && (output == "word" || output == "done")) ||
          (c == "counter" && output == "reached") ||
          (c == "protocol" && (output == "action1" || output == "action2" || output == "action3")) ||
          (c == "compare" && (output == "match" || output == "mismatch"))) signal = "pulse";
      else if ((c == "timer" && output == "out") ||
               (c == "shifter" && (output == "out" || output == "busy")) ||
               (c == "counter" && output == "at_least") ||
               (c == "crc" && (output == "out" || output == "ok")) || c == "machine") signal = "level";
    }
    return {name.str(), output.str(), resolution, signal.str(), hasOutput};
  }
  explicit SourceGraph(Block &body) {
    for (Operation &op : body) {
      auto opName = op.getName().getStringRef();
      if (opName == "spatial.machine" || opName == "spatial.parallel_receive") {
        auto name = op.getAttrOfType<StringAttr>("name");
        if (name) declare(name.getValue(), opName == "spatial.machine" ? "machine" : "parallel_receive");
        continue;
      }
      if (opName != "spatial.frontend_item") continue;
      auto item = op.getAttrOfType<DictionaryAttr>("item");
      auto kind = str(item, "kind");
      if (kind == "events") {
        if (auto names = item.getAs<ArrayAttr>("names"))
          for (auto raw : names) if (auto n = dyn_cast<StringAttr>(raw)) declare(n.getValue(), "event");
      } else if (kind == "flags") {
        if (auto flags = item.getAs<ArrayAttr>("flags"))
          for (auto raw : flags) if (auto pair = dyn_cast<ArrayAttr>(raw); pair && !pair.empty())
            if (auto n = dyn_cast<StringAttr>(pair[0])) declare(n.getValue(), "flag");
      } else if (kind == "pin" || kind == "register" || kind == "protocol" || kind == "compare" || kind == "constant") {
        declare(str(item, "name"), kind);
      } else if (kind == "resource") declare(str(item, "name"), str(item, "resource_kind"));
    }
    symbols.emplace("host", "host");
  }
  void references(DictionaryAttr expr, std::vector<Reference> &out) const {
    if (!expr) return;
    auto kind = str(expr, "kind");
    auto sub = [&](StringRef key) { references(expr.getAs<DictionaryAttr>(key), out); };
    if (kind == "name") out.push_back(reference(str(expr, "name"), {}, false));
    else if (kind == "field") {
      auto object = expr.getAs<DictionaryAttr>("object");
      if (str(object, "kind") == "name") out.push_back(reference(str(object, "name"), str(expr, "field"), true));
      else references(object, out);
    } else if (kind == "call") {
      auto callee = expr.getAs<DictionaryAttr>("callee");
      auto name = str(callee, "name");
      if (!(str(callee, "kind") == "name" && (name == "ones" || name == "zeros" || name == "equal")))
        references(callee, out);
      if (auto args = expr.getAs<ArrayAttr>("args"))
        for (auto arg : args) if (auto dict = dyn_cast<DictionaryAttr>(arg)) references(dict.getAs<DictionaryAttr>("value"), out);
    } else if (kind == "list") {
      if (auto values = expr.getAs<ArrayAttr>("values"))
        for (auto v : values) references(dyn_cast<DictionaryAttr>(v), out);
    } else if (kind == "unary") sub("value");
    else if (kind == "binary") { sub("left"); sub("right"); }
    else if (kind == "if") { sub("condition"); sub("yes"); sub("no"); }
  }
};
}
