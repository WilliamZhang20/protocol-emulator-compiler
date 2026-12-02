#ifndef SPATIAL_PROTOCOL_ANALYSIS_H
#define SPATIAL_PROTOCOL_ANALYSIS_H
#include "mlir/IR/BuiltinOps.h"
#include <algorithm>
#include <deque>
#include <map>
#include <set>
#include <vector>
using namespace mlir;
struct ProtocolAnalysis {
  std::vector<int64_t> reachable;
  int64_t unreachable;
  std::vector<std::vector<int64_t>> groups;
};
// Analysis is derived from the verified CIRCT graph, not serialized by Rust.
static ProtocolAnalysis analyzeProtocol(Operation &op) {
  auto states = op.getAttrOfType<IntegerAttr>("states").getInt();
  auto initial = op.getAttrOfType<IntegerAttr>("initial_state").getInt();
  auto inputs = op.getAttrOfType<ArrayAttr>("inputs");
  auto rows = op.getAttrOfType<ArrayAttr>("rows");
  std::map<std::pair<int64_t, int64_t>, std::pair<int64_t, int64_t>> table;
  for (Attribute value : rows) {
    auto row = cast<DictionaryAttr>(value);
    table[{row.getAs<IntegerAttr>("from").getInt(), row.getAs<IntegerAttr>("input_mask").getInt()}] =
        {row.getAs<IntegerAttr>("to").getInt(), row.getAs<IntegerAttr>("action").getInt()};
  }
  auto next = [&](int64_t state, int64_t input) {
    auto it = table.find({state, input});
    return it == table.end() ? std::make_pair(state, int64_t(0)) : it->second;
  };
  auto width = int64_t(1) << inputs.size();
  std::set<int64_t> reachable{initial};
  std::deque<int64_t> pending{initial};
  while (!pending.empty()) {
    auto state = pending.front(); pending.pop_front();
    for (int64_t input = 0; input < width; ++input) {
      auto destination = next(state, input).first;
      if (reachable.insert(destination).second) pending.push_back(destination);
    }
  }
  std::map<int64_t, int64_t> classes;
  for (auto state : reachable) classes[state] = 0;
  while (true) {
    std::map<std::vector<std::pair<int64_t, int64_t>>, int64_t> signatures;
    std::map<int64_t, int64_t> refined;
    for (auto state : reachable) {
      std::vector<std::pair<int64_t, int64_t>> signature;
      for (int64_t input = 0; input < width; ++input) {
        auto [destination, action] = next(state, input);
        signature.push_back({action, classes.at(destination)});
      }
      auto [it, inserted] = signatures.emplace(signature, signatures.size());
      refined[state] = it->second;
    }
    if (classes == refined) break;
    classes = std::move(refined);
  }
  int64_t count = 0;
  for (auto [state, group] : classes) count = std::max(count, group + 1);
  std::vector<std::vector<int64_t>> groups(count);
  for (auto [state, group] : classes) groups[group].push_back(state);
  return {std::vector<int64_t>(reachable.begin(), reachable.end()), states - static_cast<int64_t>(reachable.size()), std::move(groups)};
}
#endif
