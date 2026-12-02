#ifndef SPATIAL_ATTRIBUTE_VALUE_H
#define SPATIAL_ATTRIBUTE_VALUE_H
#include "mlir/IR/BuiltinAttributes.h"
#include "llvm/Support/JSON.h"
#include "llvm/Support/Error.h"

// MLIR source attributes are the representation. JSON is produced only at
// the temporary compatibility boundary for the existing Python mapper.
inline llvm::Expected<llvm::json::Value> spatialAttributeValue(mlir::Attribute attr) {
  if (!attr) return llvm::createStringError(llvm::inconvertibleErrorCode(), "missing attribute");
  if (mlir::isa<mlir::UnitAttr>(attr)) return llvm::json::Value(nullptr);
  if (auto value = mlir::dyn_cast<mlir::BoolAttr>(attr)) return llvm::json::Value(value.getValue());
  if (auto value = mlir::dyn_cast<mlir::IntegerAttr>(attr)) {
    if (!value.getType().isInteger(64)) return llvm::createStringError(llvm::inconvertibleErrorCode(), "expected i64");
    return llvm::json::Value(value.getInt());
  }
  if (auto value = mlir::dyn_cast<mlir::StringAttr>(attr)) return llvm::json::Value(value.getValue());
  if (auto values = mlir::dyn_cast<mlir::ArrayAttr>(attr)) {
    llvm::json::Array array;
    for (mlir::Attribute value : values) {
      auto converted = spatialAttributeValue(value);
      if (!converted) return converted.takeError();
      array.push_back(std::move(*converted));
    }
    return llvm::json::Value(std::move(array));
  }
  if (auto values = mlir::dyn_cast<mlir::DictionaryAttr>(attr)) {
    llvm::json::Object object;
    for (mlir::NamedAttribute value : values) {
      auto converted = spatialAttributeValue(value.getValue());
      if (!converted) return converted.takeError();
      object[value.getName().str()] = std::move(*converted);
    }
    return llvm::json::Value(std::move(object));
  }
  return llvm::createStringError(llvm::inconvertibleErrorCode(), "unsupported source attribute");
}
#endif
