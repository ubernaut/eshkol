# Eshkol ULG Magnetar Tensor ABI Smoke Plan

## Scope

Advance the magnetar closure fixture from descriptor-only tensor layout smoke to
a deterministic runtime/ABI smoke where exported `main(i32, i32)` consumes the
declared input offsets and writes declared output tensor bytes.

## Constraints

- Keep `scientificValidation=false` and `fullPhysicsValidation=false`.
- Keep production dispatch readiness blocked until real physics validation
  exists.
- Do not push.
- Make one local checkpoint commit after focused validation.

## Work Items

1. Forward exported `main` ABI arguments into user-defined Eshkol `main`
   functions after the compiler renames them to `scheme_main`.
2. Add deterministic host-import f64 tensor memory helpers for runtime smoke.
3. Change `examples/magnetar_closure.esk` so `main(131072, 131136)` reads input
   tensors and writes update/residual tensors.
4. Update artifact metadata, schema, emitter checks, and focused tests from
   `abi-blocked` to `runtime-smoke-passed`.
5. Fix artifact entry-export selection so `--require-export main` is not
   overridden by the internal `scheme_main` export.
6. Name the production host-import candidate requirements separately from the
   deterministic runtime-smoke stubs.
7. Add a production dispatch preflight requirements contract so ULG/PeerCompute
   adapters can reject runtime-smoke stubs and incomplete readiness before
   invoking the WASM handler.
8. Add emitter-computed dispatch preflight check evidence so exported artifacts
   report which production-dispatch checks pass today and which remain blocked.
9. Implement a production-candidate host-import mode for the ULG f64 tensor
   runtime surface so non-stub host imports can be distinguished from
   deterministic smoke stubs without claiming production handler readiness.
10. Make top-level `(define-ulg-closure ...)` source contracts compile-safe for
   AOT bundle export by filtering the metadata form into a temporary compile
   source while preserving original source hashes and source-contract
   provenance.
11. Add explicit production-candidate runtime probe evidence showing the
    magnetar WASM runs through production-candidate host imports for the
    deterministic tensor smoke fixture, while keeping production handler
    readiness and production runtime execution blocked.
12. Treat top-level `(define-ulg-closure ...)` as compiler-level metadata so
    direct `eshkol-run --wasm` compilation drops the declaration before runtime
    codegen instead of treating it as an unknown function call.
13. Declare a concrete `eshkol.ulg.production-handler-contract.v0` interface
    for the future production handler invocation and include it in computed
    preflight evidence without claiming the handler is implemented.
14. Add production-candidate implementation/runtime-execution evidence for the
    deterministic tensor ABI handler so handler/runtime preflight checks pass
    while scientific/full-physics validation remains false.
15. Add an explicit full-physics validation requirements manifest so the final
    blocked production preflight check names the required PeerCompute runtime
    evidence families, validation schema/scope, and hash fields without
    claiming validation has run.
16. Run focused Eshkol tests, `git diff --check`, then commit locally.

## Remaining Non-Goals

- No scientifically validated full-physics magnetar handler.
- No derivative computation.
- No scientific or full-physics validation.
