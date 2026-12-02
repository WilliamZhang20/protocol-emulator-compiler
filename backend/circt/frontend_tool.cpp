// Verify and export source IR; no placement, routing, or target configuration.
#include "dialect.h"
#include "helper_expansion.h"
#include "mlir/IR/BuiltinOps.h"
#include "mlir/IR/DialectRegistry.h"
#include "mlir/IR/Verifier.h"
#include "mlir/Parser/Parser.h"
#include "llvm/ADT/StringRef.h"
#include "llvm/Support/raw_ostream.h"

int main(int argc, char **argv) {
  if (argc != 3 || llvm::StringRef(argv[1]) != "--verify") {
    llvm::errs() << "usage: spatial-ir-tool --verify FILE\n";
    return 1;
  }
  mlir::DialectRegistry registry;
  registerSpatialDialect(registry);
  mlir::MLIRContext context(registry);
  auto module = mlir::parseSourceFile<mlir::ModuleOp>(argv[2], &context);
  if (!module || mlir::failed(mlir::verify(*module))) return 1;
  if (module->getBody()->getOperations().size() != 1) return 1;
  auto &root = module->getBody()->front();
  if (root.getName().getStringRef() == "spatial.window_topology") return 0;
  if (root.getName().getStringRef() != "spatial.frontend_program") return 1;
  spatial::HelperExpansion expansion(&context);
  if (!expansion.run(&root)) { llvm::errs() << expansion.message() << "\n"; return 1; }
  return 0;
}
