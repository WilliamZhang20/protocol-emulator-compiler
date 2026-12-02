// Serialization of verified source-level spatial operations.
#include "frontend_export.h"
#include "attribute_value.h"
#include "../../backend/circt/protocol_analysis.h"
#include "mlir/IR/BuiltinOps.h"
#include "llvm/Support/JSON.h"
#include "llvm/Support/FormatVariadic.h"
#include "llvm/Support/raw_ostream.h"
#include <algorithm>
#include <deque>
#include <map>
#include <set>
#include <vector>
using namespace mlir;

// Reconstruct the Rust frontend's serialized logical program and derived
// connection graph from verified MLIR operations. This preserves the input;
// it does not lower or claim to understand the source program semantics.
int spatial::exportFrontend(ModuleOp module) {
  Operation *root = nullptr;
  for (Operation &op : module.getBody()->getOperations()) {
    if (root || op.getName().getStringRef() != "spatial.frontend_program") return 1;
    root = &op;
  }
  if (!root) return 1;
  auto convert = [](Attribute value) -> llvm::json::Value {
    auto result = spatialAttributeValue(value);
    if (!result) llvm::report_fatal_error("verified source attribute became invalid");
    return std::move(*result);
  };
  llvm::json::Array items, inputs, streams, protocols;
  for (Operation &op : root->getRegion(0).front()) {
    auto kind = op.getName().getStringRef();
    if (kind == "spatial.frontend_item" || kind == "spatial.machine" || kind == "spatial.parallel_receive") items.push_back(convert(op.getAttrOfType<DictionaryAttr>("item")));
    else if (kind == "spatial.protocol") {
      auto value = convert(op.getAttrOfType<DictionaryAttr>("protocol"));
      auto *object = value.getAsObject();
      if (!object) return 1;
      auto analysis = analyzeProtocol(op);
      llvm::json::Array reachable, groups;
      for (auto state : analysis.reachable) reachable.push_back(state);
      for (const auto &group : analysis.groups) {
        llvm::json::Array entries;
        for (auto state : group) entries.push_back(state);
        groups.push_back(std::move(entries));
      }
      (*object)["analysis"] = llvm::json::Object{{"reachable_states", std::move(reachable)},
        {"unreachable_state_count", analysis.unreachable}, {"equivalence_classes", std::move(groups)}};
      protocols.push_back(std::move(value));
    }
    else if (kind == "spatial.frontend_input") inputs.push_back(convert(op.getAttrOfType<DictionaryAttr>("input")));
    else if (kind == "spatial.frontend_stream") streams.push_back(convert(op.getAttrOfType<DictionaryAttr>("stream")));
    else return 1;
  }
  llvm::json::Object graph{{"inputs", std::move(inputs)}, {"streams", std::move(streams)},
      {"limitations", convert(root->getAttrOfType<ArrayAttr>("connection_limitations"))}};
  llvm::json::Object result{{"schema", root->getAttrOfType<StringAttr>("schema").getValue()},
      {"clock_hz", root->getAttrOfType<StringAttr>("clock_hz").getValue()}, {"items", std::move(items)},
      {"protocols", std::move(protocols)},
      {"limitations", convert(root->getAttrOfType<ArrayAttr>("limitations"))},
      {"connections", std::move(graph)}};
  llvm::outs() << llvm::formatv("{0:2}\n", llvm::json::Value(std::move(result)));
  return 0;
}
