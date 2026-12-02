#ifndef SPATIAL_FRONTEND_EXPORT_H
#define SPATIAL_FRONTEND_EXPORT_H
namespace mlir { class ModuleOp; }
namespace spatial {
// Exports source IR only; this does not map to a chip or emit configuration.
int exportFrontend(mlir::ModuleOp module);
}
#endif
