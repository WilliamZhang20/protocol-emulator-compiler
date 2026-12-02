// Inline private source functions on MLIR attributes, before window lowering.
#pragma once
#include "mlir/IR/BuiltinOps.h"
#include "mlir/IR/BuiltinAttributes.h"
#include <map>
#include <set>
#include <string>
#include <vector>

namespace spatial {
using namespace mlir;
class HelperExpansion {
  MLIRContext *ctx;
  std::map<std::string, DictionaryAttr> helpers;
  std::string error;
  static StringRef text(DictionaryAttr d, StringRef key) {
    auto s = d ? d.getAs<StringAttr>(key) : StringAttr();
    return s ? s.getValue() : StringRef();
  }
  Attribute substitute(Attribute value, const std::map<std::string, Attribute> &bindings) {
    if (auto d = dyn_cast<DictionaryAttr>(value)) {
      if (text(d, "kind") == "name") {
        auto it = bindings.find(text(d, "name").str());
        if (it != bindings.end()) return it->second;
      }
      SmallVector<NamedAttribute> entries;
      for (auto entry : d) entries.emplace_back(entry.getName(), substitute(entry.getValue(), bindings));
      return DictionaryAttr::get(ctx, entries);
    }
    if (auto array = dyn_cast<ArrayAttr>(value)) {
      SmallVector<Attribute> values;
      for (auto item : array) values.push_back(substitute(item, bindings));
      return ArrayAttr::get(ctx, values);
    }
    return value;
  }
  ArrayAttr expand(ArrayAttr body, const std::set<std::string> &stack) {
    if (!body) { error = "malformed frontend IR: function body"; return {}; }
    SmallVector<Attribute> result;
    for (auto raw : body) {
      auto stmt = dyn_cast<DictionaryAttr>(raw);
      if (!stmt) { error = "malformed frontend IR: statement"; return {}; }
      auto expr = text(stmt, "op") == "evaluate" ? stmt.getAs<DictionaryAttr>("expression") : DictionaryAttr();
      auto callee = text(expr, "kind") == "call" ? expr.getAs<DictionaryAttr>("callee") : DictionaryAttr();
      auto name = text(callee, "kind") == "name" ? text(callee, "name").str() : std::string();
      auto helper = helpers.find(name);
      if (helper != helpers.end()) {
        if (stack.count(name)) { error = "function " + name + " calls itself; recursion has no lowering"; return {}; }
        auto params = helper->second.getAs<ArrayAttr>("params"), args = expr.getAs<ArrayAttr>("args");
        if (!params || !args) { error = "malformed frontend IR: function arguments"; return {}; }
        std::vector<std::string> names;
        for (auto rawParam : params) {
          auto pair = dyn_cast<ArrayAttr>(rawParam);
          auto param = pair && !pair.empty() ? dyn_cast<StringAttr>(pair[0]) : StringAttr();
          if (!param) { error = "malformed frontend IR: parameter name"; return {}; }
          names.push_back(param.getValue().str());
        }
        std::map<std::string, Attribute> bindings;
        size_t pos = 0;
        for (auto rawArg : args) {
          auto arg = dyn_cast<DictionaryAttr>(rawArg);
          if (!arg) { error = "malformed frontend IR: argument"; return {}; }
          auto named = arg.getAs<StringAttr>("name");
          std::string key;
          if (named) key = named.getValue().str();
          else {
            if (pos >= names.size()) { error = name + ": too many arguments"; return {}; }
            key = names[pos++];
          }
          if (std::find(names.begin(), names.end(), key) == names.end()) { error = name + ": unknown argument " + key; return {}; }
          auto value = arg.get("value");
          if (!value) { error = "malformed frontend IR: argument value"; return {}; }
          if (!bindings.emplace(key, value).second) { error = name + ": duplicate argument " + key; return {}; }
        }
        std::string missing;
        for (auto &param : names) if (!bindings.count(param)) {
          if (!missing.empty()) missing += ", ";
          missing += "'" + param + "'";
        }
        if (!missing.empty()) { error = name + ": missing arguments [" + missing + "]"; return {}; }
        auto helperBody = helper->second.getAs<ArrayAttr>("body");
        if (!helperBody) { error = "malformed frontend IR: function body"; return {}; }
        auto replaced = cast<ArrayAttr>(substitute(helperBody, bindings));
        auto nested = stack;
        nested.insert(name);
        auto expanded = expand(replaced, nested);
        if (!expanded) return {};
        result.append(expanded.begin(), expanded.end());
      } else {
        SmallVector<NamedAttribute> entries;
        for (auto entry : stmt) {
          auto key = entry.getName().strref();
          auto nestedBody = dyn_cast<ArrayAttr>(entry.getValue());
          if ((key == "body" || key == "then" || key == "else") && nestedBody) {
            auto expanded = expand(nestedBody, stack);
            if (!expanded) return {};
            entries.emplace_back(entry.getName(), expanded);
          } else entries.push_back(entry);
        }
        result.push_back(DictionaryAttr::get(ctx, entries));
      }
    }
    return ArrayAttr::get(ctx, result);
  }
public:
  explicit HelperExpansion(MLIRContext *context) : ctx(context) {}
  StringRef message() const { return error; }
  bool run(Operation *root) {
    auto enabled = root->getAttrOfType<BoolAttr>("inline_helpers");
    if (!enabled || !enabled.getValue()) return true;
    auto &body = root->getRegion(0).front();
    for (Operation &op : body) {
      if (op.getName().getStringRef() != "spatial.frontend_item") continue;
      auto item = op.getAttrOfType<DictionaryAttr>("item");
      auto exported = item ? item.getAs<BoolAttr>("exported") : BoolAttr();
      if (text(item, "kind") == "function" && (!exported || !exported.getValue()))
        helpers[text(item, "name").str()] = item;
    }
    SmallVector<Operation *> remove;
    for (Operation &op : body) {
      if (op.getName().getStringRef() != "spatial.frontend_item") continue;
      auto item = op.getAttrOfType<DictionaryAttr>("item");
      if (text(item, "kind") != "function") continue;
      auto exported = item.getAs<BoolAttr>("exported");
      if (!exported || !exported.getValue()) { remove.push_back(&op); continue; }
      auto bodyAttr = expand(item.getAs<ArrayAttr>("body"), {});
      if (!bodyAttr) return false;
      NamedAttrList attrs(item);
      attrs.set("body", bodyAttr);
      op.setAttr("item", attrs.getDictionary(ctx));
    }
    for (Operation *op : remove) op->erase();
    return true;
  }
};
}
