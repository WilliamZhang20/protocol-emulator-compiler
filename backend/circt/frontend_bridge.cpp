// C ABI visitor over verified CIRCT source operations. No JSON serialization.
#include "dialect.h"
#include "protocol_analysis.h"
#include "source_graph.h"
#include "helper_expansion.h"
#include "mlir/IR/BuiltinOps.h"
#include "mlir/IR/DialectRegistry.h"
#include "mlir/IR/Verifier.h"
#include "mlir/Parser/Parser.h"
#include "llvm/ADT/StringRef.h"
#include <cstddef>
#include <cstdint>
#include <string>
using namespace mlir;

namespace {
enum Event { ObjectBegin = 1, ObjectEnd, ArrayBegin, ArrayEnd, Key, String, Integer, Boolean, Null };
using Callback = int (*)(int, const char *, size_t, void *);
struct Visitor {
  Callback callback;
  void *context;
  bool ok = true;
  void send(int kind, llvm::StringRef text = {}) {
    if (ok && callback(kind, text.data(), text.size(), context) != 0) ok = false;
  }
  void integer(int64_t value) { auto text = std::to_string(value); send(Integer, text); }
  void key(llvm::StringRef value) { send(Key, value); }
  void attribute(Attribute value) {
    if (!ok || !value) { ok = false; return; }
    if (isa<UnitAttr>(value)) return send(Null);
    if (auto b = dyn_cast<BoolAttr>(value)) return send(Boolean, b.getValue() ? "1" : "0");
    if (auto n = dyn_cast<IntegerAttr>(value)) {
      if (!n.getType().isInteger(64)) { ok = false; return; }
      return integer(n.getInt());
    }
    if (auto s = dyn_cast<StringAttr>(value)) return send(String, s.getValue());
    if (auto a = dyn_cast<ArrayAttr>(value)) {
      send(ArrayBegin); for (auto child : a) attribute(child); return send(ArrayEnd);
    }
    if (auto d = dyn_cast<DictionaryAttr>(value)) {
      send(ObjectBegin);
      for (auto child : d) { key(child.getName().strref()); attribute(child.getValue()); }
      return send(ObjectEnd);
    }
    ok = false;
  }
  void analysis(Operation &op) {
    auto result = analyzeProtocol(op);
    send(ObjectBegin);
    key("reachable_states"); send(ArrayBegin);
    for (auto state : result.reachable) integer(state);
    send(ArrayEnd); key("unreachable_state_count"); integer(result.unreachable);
    key("equivalence_classes"); send(ArrayBegin);
    for (const auto &group : result.groups) {
      send(ArrayBegin); for (auto state : group) integer(state); send(ArrayEnd);
    }
    send(ArrayEnd); send(ObjectEnd);
  }
  void protocol(Operation &op) {
    auto item = op.getAttrOfType<DictionaryAttr>("protocol");
    send(ObjectBegin);
    for (auto child : item) { key(child.getName().strref()); attribute(child.getValue()); }
    key("analysis"); analysis(op); send(ObjectEnd);
  }
  void parallel(Operation &op) {
    send(ObjectBegin);
    key("kind"); send(String, "parallel_receive");
    key("name"); attribute(op.getAttr("name"));
    key("clock"); attribute(op.getAttr("clock_expr"));
    key("data"); attribute(op.getAttr("input_exprs"));
    for (auto pair : {std::pair<const char *, const char *>{"min_period_cycles", "min_period"},
                      {"setup_cycles", "setup"}, {"hold_cycles", "hold"}}) {
      key(pair.first);
      auto value = op.getAttrOfType<IntegerAttr>(pair.second).getInt();
      auto text = std::to_string(value);
      send(String, text);
    }
    for (const char *name : {"arm_edges", "symbols", "drain_edges", "padding"}) {
      key(name); attribute(op.getAttr(name));
    }
    send(ObjectEnd);
  }
  void machine(Operation &op) {
    send(ObjectBegin); key("kind"); send(String, "machine");
    key("name"); attribute(op.getAttr("name"));
    key("states"); send(ArrayBegin);
    for (auto raw : op.getAttrOfType<ArrayAttr>("states")) {
      auto state = cast<DictionaryAttr>(raw);
      send(ObjectBegin); key("name"); attribute(state.get("name"));
      key("on"); attribute(state.get("transitions")); send(ObjectEnd);
    }
    send(ArrayEnd); send(ObjectEnd);
  }
  void references(const std::vector<spatial::Reference> &refs) {
    send(ArrayBegin);
    for (const auto &ref : refs) {
      send(ObjectBegin);
      key("name"); send(String, ref.name);
      key("output"); if (ref.hasOutput) send(String, ref.output); else send(Null);
      key("resolution"); send(String, ref.resolution);
      key("signal_kind"); send(String, ref.signalKind);
      send(ObjectEnd);
    }
    send(ArrayEnd);
  }
  void references(const spatial::SourceGraph &graph, DictionaryAttr expression) {
    std::vector<spatial::Reference> refs;
    graph.references(expression, refs);
    references(refs);
  }
  void input(const spatial::SourceGraph &graph, StringRef consumer, StringRef port,
             Attribute context, DictionaryAttr expression, DictionaryAttr signal = {}) {
    if (consumer.empty() || port.empty() || (!expression && !signal)) { ok = false; return; }
    send(ObjectBegin);
    key("consumer"); send(String, consumer);
    key("port"); send(String, port);
    key("context"); if (context) attribute(context); else send(Null);
    key("expression"); if (expression) attribute(expression); else send(Null);
    key("protocol_signal"); if (signal) attribute(signal); else send(Null);
    key("references");
    if (signal) {
      std::vector<spatial::Reference> refs;
      auto kind = signal.getAs<StringAttr>("kind");
      if (kind && kind.getValue() == "resource") {
        auto name = signal.getAs<StringAttr>("name");
        auto output = signal.getAs<StringAttr>("output");
        if (!name) { ok = false; return; }
        refs.push_back(graph.reference(name.getValue(), output ? output.getValue() : StringRef(), bool(output)));
      }
      references(refs);
    } else references(graph, expression);
    send(ObjectEnd);
  }
  void fields(const spatial::SourceGraph &graph, StringRef name, StringRef resource,
              ArrayAttr fields, Attribute context) {
    if (!fields) { ok = false; return; }
    for (auto raw : fields) {
      auto field = dyn_cast<DictionaryAttr>(raw);
      if (!field) { ok = false; return; }
      auto fieldName = field.getAs<StringAttr>("name");
      auto value = field.getAs<DictionaryAttr>("value");
      if (!fieldName) { ok = false; return; }
      if (!value) continue;
      auto f = fieldName.getValue();
      bool selected = (resource == "timer" && (f == "run" || f == "resync" || f == "hold")) ||
          (resource == "shifter" && (f == "start" || f == "shift" || f == "sample" || f == "end" || f == "abort" || f == "stuff_while")) ||
          (resource == "counter" && (f == "count" || f == "clear" || f == "streak")) ||
          (resource == "crc" && (f == "data" || f == "absorb" || f == "emit" || f == "restart" || f == "absorb_while" || f == "emit_while" || f == "link")) ||
          (resource == "stage" && (f == "end" || f == "error"));
      if (!selected) continue;
      auto kind = value.getAs<StringAttr>("kind"), op = value.getAs<StringAttr>("op");
      if (kind && kind.getValue() == "binary" && op &&
          ((resource == "timer" && f == "run" && op.getValue() == "until") ||
           (resource == "shifter" && f == "sample" && op.getValue() == "at"))) {
        auto left = value.getAs<DictionaryAttr>("left"), right = value.getAs<DictionaryAttr>("right");
        if (!left || !right) { ok = false; return; }
        input(graph, name, resource == "timer" ? "timer.start" : "shifter.sample_data", context, left);
        input(graph, name, resource == "timer" ? "timer.stop" : "shifter.sample_at", context, right);
      } else input(graph, name, (resource + "." + f).str(), context, value);
    }
  }
  void itemInputs(const spatial::SourceGraph &graph, DictionaryAttr item, Attribute context = {}) {
    if (!item) { ok = false; return; }
    auto k = item.getAs<StringAttr>("kind");
    if (!k) { ok = false; return; }
    auto kind = k.getValue();
    auto n = item.getAs<StringAttr>("name");
    auto name = n ? n.getValue() : StringRef();
    if (kind == "pin") {
      if (auto source = item.getAs<DictionaryAttr>("source")) {
        input(graph, name, "pin.drive", context, source);
        if (auto enable = item.getAs<DictionaryAttr>("enable")) input(graph, name, "pin.enable", context, enable);
      }
    } else if (kind == "resource") {
      auto resource = item.getAs<StringAttr>("resource_kind");
      if (!resource) { ok = false; return; }
      fields(graph, name, resource.getValue(), item.getAs<ArrayAttr>("fields"), context);
    } else if (kind == "parallel_receive") {
      input(graph, name, "parallel_receive.clock", context, item.getAs<DictionaryAttr>("clock"));
      auto data = item.getAs<ArrayAttr>("data");
      if (!data) { ok = false; return; }
      for (size_t i = 0; i < data.size(); ++i)
        input(graph, name, "parallel_receive.data" + std::to_string(i), context, dyn_cast<DictionaryAttr>(data[i]));
    } else if (kind == "register") {
      input(graph, name, "register.value", context, item.getAs<DictionaryAttr>("value"));
      if (auto enable = item.getAs<DictionaryAttr>("clock_enable")) input(graph, name, "register.enable", context, enable);
    } else if (kind == "context_selector") {
      input(graph, "$context", "context.select", {}, item.getAs<DictionaryAttr>("signal"));
    } else if (kind == "machine") {
      auto states = item.getAs<ArrayAttr>("states");
      if (!states) { ok = false; return; }
      for (auto raw : states) {
        auto state = dyn_cast<DictionaryAttr>(raw);
        auto lines = state ? state.getAs<ArrayAttr>("on") : ArrayAttr();
        if (!lines) { ok = false; return; }
        for (auto line : lines) {
          auto transition = dyn_cast<DictionaryAttr>(line);
          if (!transition) { ok = false; return; }
          input(graph, name, "machine.on", context, transition.getAs<DictionaryAttr>("event"));
        }
      }
    } else if (kind == "context") {
      auto body = item.getAs<ArrayAttr>("body");
      if (!body) { ok = false; return; }
      for (auto nested : body) itemInputs(graph, dyn_cast<DictionaryAttr>(nested), item.get("index"));
    } else if (kind == "stream") {
      auto stages = item.getAs<ArrayAttr>("stages");
      if (!stages) { ok = false; return; }
      for (size_t i = 0; i < stages.size(); ++i) {
        auto stage = dyn_cast<DictionaryAttr>(stages[i]);
        if (!stage) { ok = false; return; }
        fields(graph, (name + ".stage" + std::to_string(i)).str(), "stage", stage.getAs<ArrayAttr>("fields"), context);
      }
    }
  }
  void operationInputs(const spatial::SourceGraph &graph, Operation &op) {
    auto kind = op.getName().getStringRef();
    if (kind == "spatial.frontend_item") return itemInputs(graph, op.getAttrOfType<DictionaryAttr>("item"));
    if (kind == "spatial.machine") {
      auto name = op.getAttrOfType<StringAttr>("name").getValue();
      for (auto raw : op.getAttrOfType<ArrayAttr>("states")) {
        auto state = cast<DictionaryAttr>(raw);
        for (auto line : state.getAs<ArrayAttr>("transitions"))
          input(graph, name, "machine.on", {}, cast<DictionaryAttr>(line).getAs<DictionaryAttr>("event"));
      }
    } else if (kind == "spatial.parallel_receive") {
      auto name = op.getAttrOfType<StringAttr>("name").getValue();
      input(graph, name, "parallel_receive.clock", {}, op.getAttrOfType<DictionaryAttr>("clock_expr"));
      auto data = op.getAttrOfType<ArrayAttr>("input_exprs");
      for (size_t i = 0; i < data.size(); ++i)
        input(graph, name, "parallel_receive.data" + std::to_string(i), {}, dyn_cast<DictionaryAttr>(data[i]));
    }
  }
  void stream(const spatial::SourceGraph &graph, DictionaryAttr item) {
    auto kind = item.getAs<StringAttr>("kind");
    if (!kind) { ok = false; return; }
    if (kind.getValue() == "context") {
      auto body = item.getAs<ArrayAttr>("body");
      if (!body) { ok = false; return; }
      for (auto nested : body) {
        auto dict = dyn_cast<DictionaryAttr>(nested);
        if (!dict) { ok = false; return; }
        stream(graph, dict);
      }
    } else if (kind.getValue() == "stream") {
      auto source = item.getAs<DictionaryAttr>("from");
      auto destination = item.getAs<DictionaryAttr>("to");
      if (!source || !destination) { ok = false; return; }
      send(ObjectBegin);
      key("name"); attribute(item.get("name"));
      key("source"); attribute(source);
      key("destination"); attribute(destination);
      key("source_references"); references(graph, source);
      key("destination_references"); references(graph, destination);
      key("element_width_bits"); attribute(item.get("element_width_bits"));
      key("packets"); attribute(item.get("packets"));
      key("stages"); attribute(item.get("stages"));
      send(ObjectEnd);
    }
  }
  void program(ModuleOp module) {
    Operation *root = nullptr;
    for (Operation &child : module.getBody()->getOperations()) {
      if (root || child.getName().getStringRef() != "spatial.frontend_program") { ok = false; return; }
      root = &child;
    }
    if (!root || root->getRegion(0).empty()) { ok = false; return; }
    auto &body = root->getRegion(0).front();
    spatial::SourceGraph graph(body);
    send(ObjectBegin);
    key("schema"); attribute(root->getAttr("schema"));
    key("clock_hz"); attribute(root->getAttr("clock_hz"));
    key("items"); send(ArrayBegin);
    for (Operation &child : body) {
      auto kind = child.getName().getStringRef();
      if (kind == "spatial.frontend_item") attribute(child.getAttr("item"));
      else if (kind == "spatial.machine") machine(child);
      else if (kind == "spatial.parallel_receive") parallel(child);
    }
    send(ArrayEnd); key("protocols"); send(ArrayBegin);
    for (Operation &child : body) if (child.getName().getStringRef() == "spatial.protocol") protocol(child);
    send(ArrayEnd); key("limitations"); attribute(root->getAttr("limitations"));
    key("connections"); send(ObjectBegin);
    key("inputs"); send(ArrayBegin);
    for (Operation &child : body) operationInputs(graph, child);
    for (Operation &child : body) if (child.getName().getStringRef() == "spatial.protocol") {
      auto protocol = child.getAttrOfType<DictionaryAttr>("protocol");
      auto signals = protocol.getAs<ArrayAttr>("inputs");
      auto name = child.getAttrOfType<StringAttr>("name").getValue();
      for (size_t i = 0; i < signals.size(); ++i)
        input(graph, name, "protocol.input" + std::to_string(i), {}, {}, dyn_cast<DictionaryAttr>(signals[i]));
    }
    send(ArrayEnd); key("streams"); send(ArrayBegin);
    for (Operation &child : body)
      if (child.getName().getStringRef() == "spatial.frontend_item") stream(graph, child.getAttrOfType<DictionaryAttr>("item"));
    send(ArrayEnd); key("limitations"); send(ArrayBegin);
    for (const char *line : {
        "Signal categories are source analysis and are not a window-hardware capability proof.",
        "Complex expressions, output availability and expression reachability can remain unknown.",
        "Contexts are alternate configuration overrides; base and override inputs must not be treated as simultaneous.",
        "Only explicit source inputs and streams are represented; runtime reconfiguration, implicit paths, routing and cycle timing are not included."}) send(String, line);
    send(ArrayEnd);
    send(ObjectEnd); send(ObjectEnd);
  }
};
}
extern "C" int spatial_visit_frontend(const char *data, size_t size, Callback callback, void *context) {
  if (!data || !callback) return 1;
  DialectRegistry registry;
  registerSpatialDialect(registry);
  MLIRContext mlir(registry);
  auto module = parseSourceString<ModuleOp>(llvm::StringRef(data, size), &mlir);
  if (!module || failed(verify(*module))) return 2;
  if (module->getBody()->getOperations().size() != 1) return 2;
  auto &root = module->getBody()->front();
  if (root.getName().getStringRef() != "spatial.frontend_program") return 2;
  spatial::HelperExpansion expansion(&mlir);
  if (!expansion.run(&root)) {
    auto message = expansion.message();
    callback(10, message.data(), message.size(), context);
    return 4;
  }
  Visitor visitor{callback, context};
  visitor.program(*module);
  return visitor.ok ? 0 : 3;
}
