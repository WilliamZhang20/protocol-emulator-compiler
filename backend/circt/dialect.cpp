#include "dialect.h"
#include "mlir/IR/BuiltinAttributes.h"
#include "mlir/IR/BuiltinTypes.h"
#include "mlir/IR/Dialect.h"
#include "mlir/IR/DialectRegistry.h"
#include "mlir/IR/OpDefinition.h"
#include "mlir/Tools/Plugins/DialectPlugin.h"
#include <set>
#include <map>
#include <cstdlib>
#include <string>
#include <tuple>
#include <vector>

using namespace mlir;

namespace {
static bool positiveI64(Operation *op, StringRef name) {
  auto a = op->getAttrOfType<IntegerAttr>(name);
  return a && a.getType().isInteger(64) && a.getInt() > 0;
}
static bool nonnegativeI64(Operation *op, StringRef name) {
  auto a = op->getAttrOfType<IntegerAttr>(name);
  return a && a.getType().isInteger(64) && a.getInt() >= 0;
}
#define SPATIAL_OP_COMMON(CLASS, NAME) \
  using Op::Op; \
  MLIR_DEFINE_EXPLICIT_INTERNAL_INLINE_TYPE_ID(CLASS) \
  static StringRef getOperationName() { return NAME; } \
  static ArrayRef<StringRef> getAttributeNames() { return {}; }

#ifdef SPATIAL_ENABLE_LEGACY_OPS
#include "legacy_operations.h"
#endif
#include "source_operations.h"
#include "fabric_operations.h"
#include "window_operations.h"

class SpatialDialect : public Dialect {
public:
  MLIR_DEFINE_EXPLICIT_INTERNAL_INLINE_TYPE_ID(SpatialDialect)
  explicit SpatialDialect(MLIRContext *ctx)
      : Dialect(getDialectNamespace(), ctx, TypeID::get<SpatialDialect>()) {
    addOperations<ProtocolOp, MachineOp, FrontendProgramOp, FrontendItemOp, WindowTopologyOp,
                  ParallelReceiveOp, WindowCaptureOp>();
#ifdef SPATIAL_ENABLE_LEGACY_OPS
    addOperations<FabricOp, SpiOp, ConfigWriteOp, PayloadOp, WorkloadGraphOp, GridRouteProblemOp, TargetGraphOp>();
#endif
  }
  static StringRef getDialectNamespace() { return "spatial"; }
};
} // namespace

void registerSpatialDialect(DialectRegistry &registry) { registry.insert<SpatialDialect>(); }
extern "C" LLVM_ATTRIBUTE_WEAK DialectPluginLibraryInfo mlirGetDialectPluginInfo() {
  return {MLIR_PLUGIN_API_VERSION, "SpatialDialect", "0.1", [](DialectRegistry *registry) {
    registerSpatialDialect(*registry);
  }};
}
