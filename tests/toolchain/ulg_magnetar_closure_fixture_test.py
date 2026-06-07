#!/usr/bin/env python3
"""Regression test for the magnetar-oriented ULG closure fixture."""

from __future__ import annotations

import argparse
import copy
import hashlib
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path


DEFAULT_SCHEMA = (
    Path(__file__).resolve().parents[2]
    / "schemas"
    / "ulg"
    / "closure_artifact.schema.json"
)
DEFAULT_CONTRACT_SCHEMA = (
    Path(__file__).resolve().parents[2]
    / "schemas"
    / "ulg"
    / "magnetar_closure_contract.schema.json"
)
FIXED_CREATED_AT = "2026-06-06T12:34:56Z"
PRODUCTION_HOST_IMPORT_REQUIRED_NON_STUB_IMPORTS = [
    "eshkol_is_bignum_tagged",
    "eshkol_rational_to_double",
    "eshkol_bignum_to_double",
    "eshkol_bignum_binary_tagged",
    "eshkol_is_rational_tagged_ptr",
    "eshkol_rational_binary_tagged_ptr",
    "eshkol_bignum_from_overflow",
    "arena_allocate",
    "arena_allocate_vector_with_header",
    "eshkol_shapes_equal",
    "arena_allocate_tensor_with_header",
    "eshkol_broadcast_elementwise_f64",
    "arena_allocate_ad_node_with_header",
    "arena_tape_add_node",
    "eshkol_make_exception_with_header",
    "eshkol_raise",
    "eshkol_intern_symbol_lookup",
    "arena_allocate_cons_with_header",
    "arena_tagged_cons_set_ptr",
    "arena_tagged_cons_set_int64",
    "arena_tagged_cons_set_double",
    "arena_tagged_cons_set_null",
    "eshkol_lambda_registry_add",
]
PRODUCTION_HOST_IMPORT_READINESS_REQUIRES = [
    "non-stub-host-runtime-imports",
    "validated-f64-tensor-memory-imports",
    "full-physics-validation-pass",
]
PRODUCTION_HANDLER_REQUIRED_BLOCKERS = [
    "full-physics-validation-not-run",
]
PRODUCTION_DISPATCH_PREFLIGHT_REQUIRED_CHECKS = [
    "artifact-module-sha256-matches-module-ref",
    "entry-export-main-signature-i32-i32-to-i32",
    "production-handler-contract-declared",
    "non-stub-host-imports-present",
    "f64-tensor-memory-binding-validated",
    "production-candidate-runtime-probe-passed",
    "runtime-smoke-stubs-rejected-for-production",
    "handler-ready-flag-true",
    "runtime-execution-flag-true",
    "full-physics-validation-evidence-present",
]
PRODUCTION_DISPATCH_PREFLIGHT_PASSED_CHECKS = [
    "artifact-module-sha256-matches-module-ref",
    "entry-export-main-signature-i32-i32-to-i32",
    "production-handler-contract-declared",
    "non-stub-host-imports-present",
    "f64-tensor-memory-binding-validated",
    "production-candidate-runtime-probe-passed",
    "runtime-smoke-stubs-rejected-for-production",
    "handler-ready-flag-true",
    "runtime-execution-flag-true",
]
PRODUCTION_DISPATCH_PREFLIGHT_BLOCKED_CHECKS = [
    "full-physics-validation-evidence-present",
]
FULL_PHYSICS_RUNTIME_EVIDENCE_FAMILIES = [
    "magnetosphere-mhd",
    "pic-kinetic-plasma",
    "radiation-transport",
    "relativistic-correction",
    "cross-family-conservation-coupling",
]
FULL_PHYSICS_RUNTIME_EVIDENCE_SCHEMAS = [
    "peercompute.multiscale.magnetosphere-mhd.runtime-validation.v0",
    "peercompute.multiscale.pic-kinetic-plasma.runtime-validation.v0",
    "peercompute.multiscale.radiation-transport.runtime-validation.v0",
    "peercompute.multiscale.relativistic-correction.runtime-validation.v0",
    "peercompute.multiscale.cross-family-conservation-coupling.runtime-validation.v0",
]
FULL_PHYSICS_REQUIRED_HASH_FIELDS = [
    "referenceHash",
    "toleranceHash",
    "runtimeOutputHash",
    "evidenceHash",
]


def fail(message: str) -> int:
    print(f"FAIL: {message}", file=sys.stderr)
    return 1


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def run(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        command,
        check=False,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--eshkol-run", type=Path, required=True)
    parser.add_argument("--schema", type=Path, default=DEFAULT_SCHEMA)
    parser.add_argument("--contract-schema", type=Path, default=DEFAULT_CONTRACT_SCHEMA)
    return parser.parse_args(argv)


def read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def compute_contract_hash(contract: dict[str, object]) -> str:
    canonical = json.loads(json.dumps(contract))
    canonical.pop("contractHash", None)
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def validate_entry_export_offset_probe(binding: dict[str, object]) -> str | None:
    probe = binding.get("entryExportOffsetProbe", {})
    if probe.get("schema") != "eshkol.ulg.tensor-entry-export-offset-probe.v0":
        return "magnetar entry export offset probe schema is wrong"
    if probe.get("status") != "runtime-smoke-passed":
        return "magnetar entry export offset probe status is wrong"
    if probe.get("runtimeScope") != "deterministic-host-runtime-smoke-stubs":
        return "magnetar entry export offset probe runtime scope is wrong"
    if probe.get("entryExport") != "main":
        return "magnetar entry export offset probe entry export is wrong"
    signature = probe.get("entrySignature", {})
    if signature.get("parameters") != ["i32", "i32"] or signature.get("results") != ["i32"]:
        return "magnetar entry export offset probe signature is wrong"
    host_options = probe.get("hostImportOptions", {})
    if host_options.get("factory") != "createEshkolHostImportObject":
        return "magnetar entry export offset probe host factory is wrong"
    if host_options.get("runtimeSmokeStubs") is not True:
        return "magnetar entry export offset probe did not require smoke stubs"
    if host_options.get("stubScope") != "deterministic-f64-linear-memory-smoke":
        return "magnetar entry export offset probe smoke stub scope is wrong"
    if host_options.get("f64TensorMemoryImports") is not True:
        return "magnetar entry export offset probe did not require f64 tensor memory imports"
    expected_attempts = [
        ("declared-input-byte-offsets", [131072, 131136]),
    ]
    attempts = probe.get("attemptedEntryArgs", [])
    if len(attempts) != len(expected_attempts):
        return "magnetar entry export offset probe attempt count is wrong"
    for attempt, (label, args) in zip(attempts, expected_attempts):
        if attempt.get("label") != label or attempt.get("args") != args:
            return "magnetar entry export offset probe attempted args are wrong"
        if attempt.get("expectedEntryResult") != 0:
            return "magnetar entry export offset probe expected result is wrong"
    if probe.get("observedStdoutInvariantAcrossArgs") is not False:
        return "magnetar entry export offset probe stdout invariant is wrong"
    if probe.get("changedBytesInDeclaredTensorRange") != 64:
        return "magnetar entry export offset probe changed tensor byte count is wrong"
    if probe.get("outputTensorsProducedByEntryExport") is not True:
        return "magnetar entry export offset probe did not record output production"
    expected_output_tensors = probe.get("expectedOutputTensors", {})
    if expected_output_tensors.get("magnetar-closure-update") != [
        0.010900000000000002,
        -0.0092,
        0.00062,
        -0.00046000000000000007,
        0.0044,
        -0.00020000000000000017,
        0.0001,
        0,
    ]:
        return "magnetar entry export offset probe expected update tensor is wrong"
    if expected_output_tensors.get("closure-residual") != [0.10800000000000001]:
        return "magnetar entry export offset probe expected residual tensor is wrong"
    if probe.get("blocker") != "none-for-deterministic-runtime-smoke-production-physics-unvalidated":
        return "magnetar entry export offset probe blocker is wrong"
    if probe.get("entryExportConsumesOffsets") is not True:
        return "magnetar entry export offset probe did not record offset consumption"
    if probe.get("scientificValidation") is not False or probe.get("fullPhysicsValidation") is not False:
        return "magnetar entry export offset probe overstates physics validation"
    return None


def validate_linear_memory_binding(contract: dict[str, object]) -> str | None:
    binding = contract.get("linearMemoryBinding", {})
    if binding.get("schema") != "eshkol.ulg.tensor-linear-memory-binding.v0":
        return "magnetar linear memory binding schema is wrong"
    if binding.get("status") != "entry-export-runtime-smoke-passed":
        return "magnetar linear memory binding status is wrong"
    if binding.get("runtimeStatus") != "deterministic-host-runtime-smoke-executed":
        return "magnetar linear memory binding runtime status is wrong"
    if binding.get("executionClaim") != "deterministic-tensor-runtime-smoke-only":
        return "magnetar linear memory binding execution claim is wrong"
    if binding.get("entryExportConsumesOffsets") is not True:
        return "magnetar linear memory binding did not record entry export consumption"
    if binding.get("scientificValidation") is not False or binding.get("fullPhysicsValidation") is not False:
        return "magnetar linear memory binding overstates physics validation"
    memory_import = binding.get("memoryImport", {})
    expected_memory = {
        "module": "env",
        "name": "__linear_memory",
        "pageSizeBytes": 65536,
        "minimumPages": 3,
        "baseOffset": 131072,
        "totalByteLength": 168,
        "byteOrder": "little-endian",
    }
    for key, value in expected_memory.items():
        if memory_import.get(key) != value:
            return f"magnetar linear memory import {key} is wrong"
    if binding.get("elementType") != "f64" or binding.get("elementByteLength") != 8:
        return "magnetar linear memory element ABI is wrong"
    if binding.get("alignmentBytes") != 8:
        return "magnetar linear memory alignment is wrong"

    expected_ranges = [
        ("magnetar-state-vector", "input", [8], 131072, 64, 16384, 8),
        ("closure-control-vector", "input", [4], 131136, 32, 16392, 4),
        ("magnetar-closure-update", "output", [8], 131168, 64, 16396, 8),
        ("closure-residual", "output", [1], 131232, 8, 16404, 1),
    ]
    tensors = binding.get("tensors", [])
    if len(tensors) != len(expected_ranges):
        return "magnetar linear memory tensor range count is wrong"
    descriptors = contract.get("tensorDescriptors", {})
    occupied: list[tuple[int, int, str]] = []
    for tensor, expected in zip(tensors, expected_ranges):
        tensor_id, direction, shape, byte_offset, byte_length, element_offset, element_count = expected
        descriptor = descriptors.get(tensor_id, {})
        if tensor.get("id") != tensor_id:
            return "magnetar linear memory tensor id order is wrong"
        if tensor.get("direction") != direction:
            return f"magnetar linear memory {tensor_id} direction is wrong"
        if tensor.get("dtype") != "f64" or tensor.get("layout") != "dense-row-major":
            return f"magnetar linear memory {tensor_id} dtype/layout is wrong"
        if tensor.get("shape") != shape:
            return f"magnetar linear memory {tensor_id} shape is wrong"
        if tensor.get("byteOffset") != byte_offset or tensor.get("byteLength") != byte_length:
            return f"magnetar linear memory {tensor_id} byte range is wrong"
        if tensor.get("elementOffset") != element_offset or tensor.get("elementCount") != element_count:
            return f"magnetar linear memory {tensor_id} element range is wrong"
        if tensor.get("consumedByEntryExport") is not True:
            return f"magnetar linear memory {tensor_id} did not record entry export consumption"
        if descriptor.get("byteLength") != byte_length or descriptor.get("componentCount") != element_count:
            return f"magnetar linear memory {tensor_id} diverges from tensor descriptor"
        occupied.append((byte_offset, byte_offset + byte_length, tensor_id))
    for previous, current in zip(sorted(occupied), sorted(occupied)[1:]):
        if previous[1] > current[0]:
            return f"magnetar linear memory ranges overlap: {previous[2]} and {current[2]}"
    if max(end for _, end, _ in occupied) - memory_import.get("baseOffset") != memory_import.get("totalByteLength"):
        return "magnetar linear memory total byte length is wrong"
    probe_error = validate_entry_export_offset_probe(binding)
    if probe_error:
        return probe_error
    smoke_binding = binding.get("smokeBinding", {})
    if smoke_binding.get("status") != "entry-export-runtime-smoke-passed":
        return "magnetar linear memory smoke binding status is wrong"
    if smoke_binding.get("outputInitialization") != "entry-export-produced":
        return "magnetar linear memory smoke output initialization is wrong"
    if smoke_binding.get("entryExportConsumesOffsets") is not True:
        return "magnetar linear memory smoke binding did not record entry export consumption"
    if smoke_binding.get("scientificValidation") is not False:
        return "magnetar linear memory smoke binding overstates scientific validation"
    return None


def load_artifact_helper(repo_root: Path):
    helper_path = repo_root / "scripts" / "emit_ulg_closure_artifact.py"
    spec = importlib.util.spec_from_file_location("emit_ulg_closure_artifact", helper_path)
    if spec is None or spec.loader is None:
        raise RuntimeError(f"could not load artifact helper: {helper_path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def schema_validation_error(schema: dict[str, object], artifact: dict[str, object]) -> str | None:
    try:
        from jsonschema import Draft202012Validator
        from jsonschema.exceptions import SchemaError, ValidationError
    except ImportError as exc:
        return f"jsonschema is required to validate magnetar fixture artifact: {exc}"

    try:
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(artifact)
    except SchemaError as exc:
        return f"ULG closure artifact schema is invalid: {exc.message}"
    except ValidationError as exc:
        path = ".".join(str(item) for item in exc.path)
        location = f" at {path}" if path else ""
        return f"magnetar fixture artifact failed ULG schema validation{location}: {exc.message}"
    return None


def validate_artifact(artifact: dict[str, object], source_path: Path) -> str | None:
    if artifact.get("closureKind") != "magnetar-closure-descriptor-fixture":
        return "magnetar closureKind was not emitted"
    if artifact.get("sourceService") != "eshkol":
        return "sourceService is not eshkol"

    execution = artifact.get("execution", {})
    if execution.get("target") != "wasm32-unknown-unknown":
        return "magnetar fixture target is not wasm32-unknown-unknown"
    if execution.get("serviceWorkerSafe") is not True:
        return "magnetar fixture is not service-worker safe"
    if execution.get("entryExport") != "main":
        return "magnetar fixture entryExport is not main"
    if execution.get("entrySignature") != {"parameters": ["i32", "i32"], "results": ["i32"]}:
        return "magnetar fixture entry signature is not the current smoke ABI"

    validity = artifact.get("validity", {})
    if validity.get("requiresDynamicCode") is not False:
        return "magnetar fixture unexpectedly requires dynamic code"
    if validity.get("requiredExports") != ["main"]:
        return "magnetar fixture did not preserve required export metadata"
    if validity.get("missingRequiredExports") != []:
        return "magnetar fixture reports missing required exports"
    if validity.get("domain") != "dimensionless magnetar closure descriptor fixture":
        return "magnetar fixture domain was not merged"

    inputs = artifact.get("inputs", [])
    if len(inputs) != 2:
        return "magnetar fixture input descriptors were not emitted"
    if inputs[0].get("id") != "magnetar-state-vector":
        return "magnetar state input id is wrong"
    if inputs[0].get("dtype") != "f64" or inputs[0].get("shape") != [8]:
        return "magnetar state descriptor type or shape is wrong"
    if inputs[1].get("id") != "closure-control-vector":
        return "magnetar control input id is wrong"

    outputs = artifact.get("outputs", [])
    if len(outputs) != 2:
        return "magnetar fixture output descriptors were not emitted"
    if outputs[0].get("id") != "magnetar-closure-update":
        return "magnetar update output id is wrong"
    if outputs[1].get("id") != "closure-residual":
        return "magnetar residual output id is wrong"

    validation = artifact.get("validation", {})
    if validation.get("status") != "runtime-smoke":
        return "magnetar fixture validation status is not runtime-smoke"
    output_semantics = validation.get("outputSemantics", {})
    if output_semantics.get("schema") != "eshkol.ulg.closure-output-semantics.v0":
        return "magnetar runtime-smoke output semantics schema is wrong"
    if output_semantics.get("semanticScope") != "smoke-fixture":
        return "magnetar runtime-smoke output semantics scope is wrong"
    if output_semantics.get("scientificScope") != "none":
        return "magnetar runtime-smoke output semantics scientific scope is wrong"
    if output_semantics.get("scientificValidation") is not False:
        return "magnetar runtime-smoke output semantics overstates scientific validation"
    if output_semantics.get("entryExport") != "main":
        return "magnetar runtime-smoke entry export is wrong"
    if output_semantics.get("entryArgs") != [131072, 131136]:
        return "magnetar runtime-smoke entry args are wrong"
    if output_semantics.get("expectedEntryResult") != 0:
        return "magnetar runtime-smoke expected entry result is wrong"
    stdout = output_semantics.get("stdout", {})
    if stdout.get("expectedText") != "":
        return "magnetar runtime-smoke expected stdout text is wrong"
    if stdout.get("sha256") != "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855":
        return "magnetar runtime-smoke stdout hash is wrong"
    if stdout.get("byteLength") != 0:
        return "magnetar runtime-smoke stdout byte length is wrong"
    descriptor = validation.get("closureDescriptor", {})
    if descriptor.get("schema") != "eshkol.ulg.magnetar-closure-descriptor.v0":
        return "magnetar descriptor schema id is wrong"
    if descriptor.get("descriptorRole") != "magnetar-closure-contract-seed":
        return "magnetar descriptor role is wrong"
    if descriptor.get("fixtureChecksum") != 50:
        return "magnetar descriptor checksum is wrong"
    if descriptor.get("scientificValidation") is not False:
        return "magnetar descriptor overstates scientific validation"
    tensor_contract = descriptor.get("tensorContract", {})
    if tensor_contract.get("inputIds") != ["magnetar-state-vector", "closure-control-vector"]:
        return "magnetar tensor input contract is wrong"
    if tensor_contract.get("outputIds") != ["magnetar-closure-update", "closure-residual"]:
        return "magnetar tensor output contract is wrong"
    if tensor_contract.get("interpolation") != "reduced-fixture-table-contract":
        return "magnetar tensor interpolation contract is wrong"
    if "nextContractFields" in descriptor:
        return "magnetar descriptor still carries placeholder nextContractFields"
    descriptor_binding = descriptor.get("descriptorBinding", {})
    if descriptor_binding.get("schema") != "eshkol.ulg.magnetar-closure-descriptor-binding.v0":
        return "magnetar descriptor binding schema is wrong"
    fidelity_scope = descriptor_binding.get("fidelityRuntimeScope", {})
    if fidelity_scope.get("schema") != "ulg.magnetar.fidelity-runtime-scope.v0":
        return "magnetar descriptor binding fidelity/runtime scope schema is wrong"
    if fidelity_scope.get("runtimeScope") != "eshkol-host-runtime-smoke-fixture":
        return "magnetar descriptor binding runtime scope is wrong"
    if fidelity_scope.get("fidelityTier") != "host-runtime-smoke-fixture":
        return "magnetar descriptor binding fidelity tier is wrong"
    if fidelity_scope.get("hostRuntimeSmokeFixture") is not True:
        return "magnetar descriptor binding did not mark host runtime smoke fixture"
    if fidelity_scope.get("fullFidelityMagnetarSimulation") is not False:
        return "magnetar descriptor binding overstates full-fidelity simulation"
    if fidelity_scope.get("fullPhysicsValidation") is not False:
        return "magnetar descriptor binding overstates full physics validation"
    excluded_physics = fidelity_scope.get("excludedPhysics", [])
    if "validated-production-magnetar-closure" not in excluded_physics:
        return "magnetar descriptor binding did not exclude production closure validation"
    handoff_envelope = descriptor_binding.get("handoffEnvelope", {})
    if handoff_envelope.get("schema") != "peercompute.ulg.handoff-service-envelope.v0":
        return "magnetar descriptor binding did not name PeerCompute handoff envelope schema"
    if handoff_envelope.get("transferManifestSchema") != "peercompute.ulg.handoff-transfer-manifest.v0":
        return "magnetar descriptor binding did not name PeerCompute transfer manifest schema"
    if handoff_envelope.get("contentAddressing") != "required":
        return "magnetar descriptor binding did not require content addressing"
    tensor_runtime_contract = descriptor_binding.get("tensorRuntimeContract", {})
    if tensor_runtime_contract.get("schema") != "eshkol.ulg.magnetar-closure-tensor-runtime-contract.v0":
        return "magnetar tensor runtime contract schema is wrong"
    if tensor_runtime_contract.get("status") != "descriptor-only":
        return "magnetar tensor runtime contract overstates readiness"
    if tensor_runtime_contract.get("entryExport") != "main":
        return "magnetar tensor runtime contract entry export is wrong"
    if tensor_runtime_contract.get("runtimeStatus") != "declared-not-executed":
        return "magnetar tensor runtime contract overstates execution"
    if tensor_runtime_contract.get("derivativeStatus") != "declared-not-computed":
        return "magnetar tensor runtime contract overstates derivative computation"
    if tensor_runtime_contract.get("scientificValidation") is not False:
        return "magnetar tensor runtime contract overstates scientific validation"
    tensor_layout = tensor_runtime_contract.get("tensorLayout", {})
    if tensor_layout.get("coordinateSystem") != "normalized-radial-cell":
        return "magnetar tensor runtime coordinate system is wrong"
    if tensor_layout.get("dtype") != "f64" or tensor_layout.get("storageOrder") != "dense-row-major":
        return "magnetar tensor runtime layout is wrong"
    contract_inputs = tensor_runtime_contract.get("inputTensors", [])
    contract_outputs = tensor_runtime_contract.get("outputTensors", [])
    if [item.get("id") for item in contract_inputs] != ["magnetar-state-vector", "closure-control-vector"]:
        return "magnetar tensor runtime input ids are wrong"
    if [item.get("shape") for item in contract_inputs] != [[8], [4]]:
        return "magnetar tensor runtime input shapes are wrong"
    if [item.get("id") for item in contract_outputs] != ["magnetar-closure-update", "closure-residual"]:
        return "magnetar tensor runtime output ids are wrong"
    if [item.get("shape") for item in contract_outputs] != [[8], [1]]:
        return "magnetar tensor runtime output shapes are wrong"
    for contract_tensor, top_level_tensor in zip(contract_inputs, inputs):
        for key in ("id", "kind", "dtype", "shape", "layout", "units", "components"):
            if contract_tensor.get(key) != top_level_tensor.get(key):
                return f"magnetar tensor runtime input {contract_tensor.get('id')} diverged at {key}"
    for contract_tensor, top_level_tensor in zip(contract_outputs, outputs):
        for key in ("id", "kind", "dtype", "shape", "layout", "units", "role"):
            if contract_tensor.get(key) != top_level_tensor.get(key):
                return f"magnetar tensor runtime output {contract_tensor.get('id')} diverged at {key}"
    contract_table_bindings = tensor_runtime_contract.get("tableBindings", [])
    if len(contract_table_bindings) != 1:
        return "magnetar tensor runtime table binding was not emitted"
    contract_table = contract_table_bindings[0]
    if contract_table.get("tableId") != "ulg:magnetar-radial-cell-interpolation-table:v0":
        return "magnetar tensor runtime table id is wrong"
    if contract_table.get("requiredForExecution") is not False:
        return "magnetar tensor runtime table incorrectly requires execution"
    runtime_guards = tensor_runtime_contract.get("runtimeGuards", {})
    if runtime_guards.get("serviceWorkerSafe") is not True:
        return "magnetar tensor runtime guard lost service-worker safety"
    if runtime_guards.get("hasStartSection") is not False:
        return "magnetar tensor runtime guard did not reject start section"
    if runtime_guards.get("requiresDynamicCode") is not False:
        return "magnetar tensor runtime guard overstates dynamic code need"
    claims = tensor_runtime_contract.get("claims", {})
    if claims.get("hostRuntimeSmokeFixture") is not True:
        return "magnetar tensor runtime contract did not mark host-runtime smoke"
    if claims.get("fullFidelityMagnetarSimulation") is not False:
        return "magnetar tensor runtime contract overstates full-fidelity simulation"
    if claims.get("fullPhysicsValidation") is not False:
        return "magnetar tensor runtime contract overstates full physics validation"
    interpolation = descriptor_binding.get("ulgInterpolationTable", {})
    if interpolation.get("id") != "ulg:magnetar-radial-cell-interpolation-table:v0":
        return "magnetar interpolation table id is wrong"
    if interpolation.get("schema") != "eshkol.ulg.magnetar-closure-interpolation-table.v0":
        return "magnetar interpolation table schema is wrong"
    if interpolation.get("status") != "computed-fixture":
        return "magnetar interpolation table fixture status was not emitted"
    if interpolation.get("fixtureScope") != "reduced-smoke-fixture-not-magnetar-physics":
        return "magnetar interpolation table fixture scope is wrong"
    if interpolation.get("scientificValidation") is not False:
        return "magnetar interpolation table overstates scientific validation"
    if interpolation.get("sampleCount") != 4:
        return "magnetar interpolation table sample count is wrong"
    expected_sample_ids = [
        "moonlab:magnetosphere-mhd-reference",
        "moonlab:pic-kinetic-plasma-reference",
        "moonlab:radiation-transport-reference",
        "moonlab:relativistic-correction-reference",
    ]
    if interpolation.get("sampleIds") != expected_sample_ids:
        return "magnetar interpolation table sample ids are wrong"
    if interpolation.get("contentHash") != "sha256:82ca16463d7ffe1d170adb266be61c3959b22a6c352751e99f0f510738a14165":
        return "magnetar interpolation table content hash is wrong"
    if contract_table.get("tableSchema") != interpolation.get("schema"):
        return "magnetar tensor runtime table schema diverged from interpolation table"
    if contract_table.get("fixtureScope") != interpolation.get("fixtureScope"):
        return "magnetar tensor runtime table scope diverged from interpolation table"
    if contract_table.get("sampleCount") != interpolation.get("sampleCount"):
        return "magnetar tensor runtime sample count diverged from interpolation table"
    if contract_table.get("contentHash") != interpolation.get("contentHash"):
        return "magnetar tensor runtime content hash diverged from interpolation table"
    samples = interpolation.get("samples", [])
    if len(samples) != 4:
        return "magnetar interpolation table samples were not emitted"
    if [sample.get("id") for sample in samples] != expected_sample_ids:
        return "magnetar interpolation table sample payload ids are wrong"
    first_sample = samples[0]
    if len(first_sample.get("inputTensors", {}).get("magnetar-state-vector", [])) != 8:
        return "magnetar interpolation table state-vector sample shape is wrong"
    if len(first_sample.get("inputTensors", {}).get("closure-control-vector", [])) != 4:
        return "magnetar interpolation table control-vector sample shape is wrong"
    if len(first_sample.get("outputTensors", {}).get("magnetar-closure-update", [])) != 8:
        return "magnetar interpolation table closure-update sample shape is wrong"
    if len(first_sample.get("outputTensors", {}).get("closure-residual", [])) != 1:
        return "magnetar interpolation table residual sample shape is wrong"
    moonlab_suite = descriptor_binding.get("moonlabNormalizedReferenceSuite", {})
    if moonlab_suite.get("schema") != "moonlab.magnetar.normalized-reference-suite.v0":
        return "magnetar descriptor binding did not name MoonLab normalized suite schema"
    if moonlab_suite.get("contentHash") != "sha256:7d4e6372e49689d2202914e210af84d19d776dc6fbc5b7e08b19cbedfb71b455":
        return "magnetar descriptor binding MoonLab suite hash is wrong"
    if moonlab_suite.get("ready") is not True:
        return "magnetar descriptor binding MoonLab suite was not marked ready"
    moonlab_scope = moonlab_suite.get("fidelityRuntimeScope", {})
    if moonlab_scope.get("schema") != "ulg.magnetar.fidelity-runtime-scope.v0":
        return "magnetar descriptor binding MoonLab suite fidelity/runtime scope schema is wrong"
    if moonlab_scope.get("runtimeScope") != "reduced-scalar-reference-suite":
        return "magnetar descriptor binding MoonLab suite runtime scope is wrong"
    if moonlab_scope.get("fullFidelityMagnetarSimulation") is not False:
        return "magnetar descriptor binding MoonLab suite overstates full-fidelity simulation"
    if moonlab_scope.get("fullPhysicsValidation") is not False:
        return "magnetar descriptor binding MoonLab suite overstates full physics validation"
    expected_references = [
        "magnetosphere-mhd-reference",
        "pic-kinetic-plasma-reference",
        "radiation-transport-reference",
        "relativistic-correction-reference",
    ]
    if moonlab_suite.get("referenceIds") != expected_references:
        return "magnetar descriptor binding MoonLab reference ids are wrong"
    sample_ids = descriptor_binding.get("moonlabClosureSurfaceSampleIds", [])
    if len(sample_ids) != 4 or not all(str(item).startswith("moonlab:") for item in sample_ids):
        return "magnetar descriptor binding MoonLab surface samples are wrong"
    product_binding = descriptor_binding.get("peercomputeProductTopologyBinding", {})
    if product_binding.get("schema") != "peercompute.multiscale.product-topology-binding.v0":
        return "magnetar product topology binding schema is wrong"
    if product_binding.get("handoffEnvelopeSchema") != "peercompute.ulg.handoff-service-envelope.v0":
        return "magnetar product topology binding did not name handoff envelope schema"
    if product_binding.get("status") != "descriptor-bound-not-executed":
        return "magnetar product topology binding overstates execution"
    if product_binding.get("scientificValidation") is not False:
        return "magnetar product topology binding overstates scientific validation"
    production_boundary = descriptor_binding.get("productionHandlerBoundary", {})
    if production_boundary.get("schema") != "eshkol.ulg.production-handler-boundary.v0":
        return "magnetar production handler boundary schema is wrong"
    if production_boundary.get("handlerKind") != "wasm-export-tensor-closure":
        return "magnetar production handler boundary kind is wrong"
    if production_boundary.get("dispatchSchema") != "peercompute.ulg.dispatch-service-handler-context.v0":
        return "magnetar production handler boundary dispatch schema is wrong"
    if production_boundary.get("status") != "production-handler-runtime-smoke-executed":
        return "magnetar production handler boundary status is wrong"
    if production_boundary.get("handlerReady") is not True:
        return "magnetar production handler boundary lost handler readiness"
    if production_boundary.get("runtimeExecution") is not True:
        return "magnetar production handler boundary lost runtime execution"
    if production_boundary.get("entryExport") != "main":
        return "magnetar production handler boundary entry export is wrong"
    if production_boundary.get("runtimeAbi") != "wasm32-unknown-unknown:eshkol-host-imports-production-candidate-v0":
        return "magnetar production handler boundary runtime ABI is wrong"
    if production_boundary.get("tensorMemoryModel") != "host-managed-linear-f64":
        return "magnetar production handler boundary memory model is wrong"
    if production_boundary.get("inputTensorIds") != ["magnetar-state-vector", "closure-control-vector"]:
        return "magnetar production handler boundary input ids are wrong"
    if production_boundary.get("outputTensorIds") != ["magnetar-closure-update", "closure-residual"]:
        return "magnetar production handler boundary output ids are wrong"
    handler_contract = production_boundary.get("productionHandlerContract", {})
    if handler_contract.get("schema") != "eshkol.ulg.production-handler-contract.v0":
        return "magnetar production handler contract schema is wrong"
    if handler_contract.get("status") != "implemented-runtime-smoke-pending-full-physics":
        return "magnetar production handler contract status is wrong"
    if handler_contract.get("handlerId") != production_boundary.get("handlerId"):
        return "magnetar production handler contract id is wrong"
    if handler_contract.get("dispatchSchema") != production_boundary.get("dispatchSchema"):
        return "magnetar production handler contract dispatch schema is wrong"
    if handler_contract.get("entryExport") != production_boundary.get("entryExport"):
        return "magnetar production handler contract entry export is wrong"
    if handler_contract.get("runtimeAbi") != production_boundary.get("runtimeAbi"):
        return "magnetar production handler contract runtime ABI is wrong"
    if handler_contract.get("tensorMemoryModel") != production_boundary.get("tensorMemoryModel"):
        return "magnetar production handler contract memory model is wrong"
    if handler_contract.get("inputTensorIds") != production_boundary.get("inputTensorIds"):
        return "magnetar production handler contract input ids are wrong"
    if handler_contract.get("outputTensorIds") != production_boundary.get("outputTensorIds"):
        return "magnetar production handler contract output ids are wrong"
    if handler_contract.get("invocation") != {
        "moduleSource": "artifact.execution.module",
        "entryExport": "main",
        "argumentMode": "linear-memory-offsets",
        "parameterTypes": ["i32", "i32"],
        "resultTypes": ["i32"],
        "inputOffsetParam": 0,
        "outputOffsetParam": 1,
        "expectedReturn": 0,
    }:
        return "magnetar production handler contract invocation is wrong"
    if handler_contract.get("requiredEvidence") != [
        "content-addressed-wasm-module",
        "entry-export-main-signature-i32-i32-to-i32",
        "production-candidate-host-imports",
        "validated-f64-tensor-memory-binding",
        "production-candidate-runtime-probe",
        "production-magnetar-handler-implementation",
        "production-handler-runtime-execution",
        "full-physics-validation-pass",
    ]:
        return "magnetar production handler contract evidence list is wrong"
    if handler_contract.get("blockedBy") != PRODUCTION_HANDLER_REQUIRED_BLOCKERS:
        return "magnetar production handler contract blockers are wrong"
    handler_implementation = production_boundary.get("productionHandlerImplementation", {})
    if handler_implementation.get("schema") != "eshkol.ulg.production-handler-implementation.v0":
        return "magnetar production handler implementation schema is wrong"
    if handler_implementation.get("status") != "implemented-production-candidate-runtime-smoke":
        return "magnetar production handler implementation status is wrong"
    if handler_implementation.get("handlerId") != production_boundary.get("handlerId"):
        return "magnetar production handler implementation id is wrong"
    if handler_implementation.get("handlerKind") != production_boundary.get("handlerKind"):
        return "magnetar production handler implementation kind is wrong"
    if handler_implementation.get("implementationScope") != "deterministic-magnetar-tensor-abi-smoke":
        return "magnetar production handler implementation scope is wrong"
    if handler_implementation.get("moduleSource") != "artifact.execution.module":
        return "magnetar production handler implementation module source is wrong"
    if handler_implementation.get("entryExport") != production_boundary.get("entryExport"):
        return "magnetar production handler implementation entry export is wrong"
    if handler_implementation.get("runtimeAbi") != production_boundary.get("runtimeAbi"):
        return "magnetar production handler implementation runtime ABI is wrong"
    if handler_implementation.get("dispatchSchema") != production_boundary.get("dispatchSchema"):
        return "magnetar production handler implementation dispatch schema is wrong"
    if handler_implementation.get("tensorMemoryModel") != production_boundary.get("tensorMemoryModel"):
        return "magnetar production handler implementation memory model is wrong"
    if handler_implementation.get("inputTensorIds") != production_boundary.get("inputTensorIds"):
        return "magnetar production handler implementation input ids are wrong"
    if handler_implementation.get("outputTensorIds") != production_boundary.get("outputTensorIds"):
        return "magnetar production handler implementation output ids are wrong"
    if handler_implementation.get("invocation") != handler_contract.get("invocation"):
        return "magnetar production handler implementation invocation is wrong"
    if handler_implementation.get("executionClaim") != "production-candidate-host-import-runtime-smoke-only":
        return "magnetar production handler implementation execution claim is wrong"
    if handler_implementation.get("evidence") != [
        "content-addressed-wasm-module",
        "entry-export-main-signature-i32-i32-to-i32",
        "production-candidate-host-imports",
        "validated-f64-tensor-memory-binding",
        "production-candidate-runtime-probe",
    ]:
        return "magnetar production handler implementation evidence is wrong"
    if handler_implementation.get("scientificValidation") is not False:
        return "magnetar production handler implementation overstates scientific validation"
    if handler_implementation.get("fullPhysicsValidation") is not False:
        return "magnetar production handler implementation overstates full physics validation"
    if handler_implementation.get("fullFidelityMagnetarSimulation") is not False:
        return "magnetar production handler implementation overstates full-fidelity simulation"
    if handler_implementation.get("blockedBy") != PRODUCTION_HANDLER_REQUIRED_BLOCKERS:
        return "magnetar production handler implementation blockers are wrong"
    module_ref = production_boundary.get("moduleRef", {})
    if module_ref.get("source") != "artifact.execution.module":
        return "magnetar production handler boundary module source is wrong"
    if module_ref.get("contentAddressing") != "required":
        return "magnetar production handler boundary did not require content addressing"
    if module_ref.get("sha256Field") != "artifact.execution.module.sha256":
        return "magnetar production handler boundary module hash field is wrong"
    host_imports = production_boundary.get("hostImports", {})
    if host_imports.get("source") != "bundle.hostImports":
        return "magnetar production handler boundary host import source is wrong"
    if host_imports.get("required") is not True:
        return "magnetar production handler boundary lost host import requirement"
    if host_imports.get("factory") != "createEshkolHostImportObject":
        return "magnetar production handler boundary host import factory is wrong"
    if host_imports.get("runtimeScope") != "production-candidate-host-imports":
        return "magnetar production handler boundary host import runtime scope is wrong"
    if host_imports.get("implementationStatus") != "production-candidate-runtime-imports-present":
        return "magnetar production handler boundary host import implementation status is wrong"
    production_candidate = host_imports.get("productionCandidate", {})
    if production_candidate.get("schema") != "eshkol.ulg.production-host-import-candidate.v0":
        return "magnetar production host import candidate schema is wrong"
    if production_candidate.get("status") != "production-candidate-runtime-imports-implemented":
        return "magnetar production host import candidate status is wrong"
    if production_candidate.get("factory") != "createEshkolHostImportObject":
        return "magnetar production host import candidate factory is wrong"
    if production_candidate.get("smokeRuntimeAbi") != "wasm32-unknown-unknown:eshkol-host-imports-smoke-v0":
        return "magnetar production host import candidate smoke ABI is wrong"
    if production_candidate.get("productionRuntimeAbi") != (
        "wasm32-unknown-unknown:eshkol-host-imports-production-candidate-v0"
    ):
        return "magnetar production host import candidate ABI is wrong"
    if production_candidate.get("runtimeScope") != "production-candidate-host-imports":
        return "magnetar production host import candidate runtime scope is wrong"
    if production_candidate.get("implementationStatus") != "production-candidate-runtime-imports-present":
        return "magnetar production host import candidate implementation status is wrong"
    if production_candidate.get("runtimeSmokeStubsAllowed") is not False:
        return "magnetar production host import candidate permits smoke stubs"
    if production_candidate.get("tensorMemoryImports") != ["ulg_read_f64", "ulg_write_f64"]:
        return "magnetar production host import candidate tensor imports are wrong"
    if production_candidate.get("requiredNonStubImports") != PRODUCTION_HOST_IMPORT_REQUIRED_NON_STUB_IMPORTS:
        return "magnetar production host import candidate non-stub import list is wrong"
    if production_candidate.get("readinessRequires") != PRODUCTION_HOST_IMPORT_READINESS_REQUIRES:
        return "magnetar production host import candidate readiness requirements are wrong"
    if production_candidate.get("blockedBy") != PRODUCTION_HANDLER_REQUIRED_BLOCKERS:
        return "magnetar production host import candidate blockers are wrong"
    tensor_memory_binding = production_boundary.get("tensorMemoryBinding", {})
    if tensor_memory_binding.get("source") != (
        "validation.closureDescriptor.descriptorBinding.closureTensorRuntimeContract.linearMemoryBinding"
    ):
        return "magnetar production handler boundary tensor memory binding source is wrong"
    if tensor_memory_binding.get("status") != "entry-export-runtime-smoke-passed":
        return "magnetar production handler boundary tensor memory binding status is wrong"
    if tensor_memory_binding.get("executionClaim") != "deterministic-tensor-runtime-smoke-only":
        return "magnetar production handler boundary tensor memory binding claim is wrong"
    if tensor_memory_binding.get("entryExportConsumesOffsets") is not True:
        return "magnetar production handler boundary did not record tensor entry consumption"
    production_candidate_probe = production_boundary.get("productionCandidateRuntimeProbe", {})
    if production_candidate_probe.get("schema") != "eshkol.ulg.production-candidate-runtime-probe.v0":
        return "magnetar production candidate runtime probe schema is wrong"
    if production_candidate_probe.get("status") != "production-candidate-runtime-smoke-passed":
        return "magnetar production candidate runtime probe status is wrong"
    if production_candidate_probe.get("runtimeScope") != "production-candidate-host-imports":
        return "magnetar production candidate runtime probe scope is wrong"
    if production_candidate_probe.get("implementationStatus") != "production-candidate-runtime-imports-present":
        return "magnetar production candidate runtime probe implementation status is wrong"
    if production_candidate_probe.get("executionClaim") != "production-candidate-host-import-runtime-smoke-only":
        return "magnetar production candidate runtime probe execution claim is wrong"
    if production_candidate_probe.get("entryExport") != "main":
        return "magnetar production candidate runtime probe entry export is wrong"
    if production_candidate_probe.get("entryArgs") != [131072, 131136]:
        return "magnetar production candidate runtime probe entry args are wrong"
    if production_candidate_probe.get("expectedEntryResult") != 0:
        return "magnetar production candidate runtime probe expected result is wrong"
    if production_candidate_probe.get("sampleSource") != (
        "validation.closureDescriptor.descriptorBinding.ulgInterpolationTable.samples[0]"
    ):
        return "magnetar production candidate runtime probe sample source is wrong"
    if production_candidate_probe.get("linearMemoryBindingSource") != (
        "validation.closureDescriptor.descriptorBinding.closureTensorRuntimeContract.linearMemoryBinding"
    ):
        return "magnetar production candidate runtime probe memory binding source is wrong"
    probe_host_options = production_candidate_probe.get("hostImportOptions", {})
    if probe_host_options.get("factory") != "createEshkolHostImportObject":
        return "magnetar production candidate runtime probe host factory is wrong"
    if probe_host_options.get("productionCandidateRuntimeImports") is not True:
        return "magnetar production candidate runtime probe did not request production-candidate imports"
    if probe_host_options.get("runtimeSmokeStubs") is not False:
        return "magnetar production candidate runtime probe permits smoke stubs"
    if probe_host_options.get("f64TensorMemoryImports") is not True:
        return "magnetar production candidate runtime probe lost f64 tensor imports"
    observed_stdout = production_candidate_probe.get("observedStdout", {})
    if observed_stdout.get("expectedText") != "" or observed_stdout.get("byteLength") != 0:
        return "magnetar production candidate runtime probe stdout is wrong"
    if observed_stdout.get("sha256") != "sha256:e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855":
        return "magnetar production candidate runtime probe stdout hash is wrong"
    if production_candidate_probe.get("changedBytesInDeclaredTensorRange") != 64:
        return "magnetar production candidate runtime probe changed byte count is wrong"
    if production_candidate_probe.get("outputTensorsProducedByEntryExport") is not True:
        return "magnetar production candidate runtime probe did not record output production"
    probe_call_counts = production_candidate_probe.get("hostImportCallCounts", {})
    if probe_call_counts.get("ulg_read_f64") != 12 or probe_call_counts.get("ulg_write_f64") != 9:
        return "magnetar production candidate runtime probe call counts are wrong"
    probe_expected_outputs = production_candidate_probe.get("expectedOutputTensors", {})
    if probe_expected_outputs.get("magnetar-closure-update") != [
        0.010900000000000002,
        -0.0092,
        0.00062,
        -0.00046000000000000007,
        0.0044,
        -0.00020000000000000017,
        0.0001,
        0,
    ]:
        return "magnetar production candidate runtime probe update tensor is wrong"
    if probe_expected_outputs.get("closure-residual") != [0.10800000000000001]:
        return "magnetar production candidate runtime probe residual tensor is wrong"
    if production_candidate_probe.get("productionHandlerReady") is not True:
        return "magnetar production candidate runtime probe lost handler readiness"
    if production_candidate_probe.get("productionHandlerRuntimeExecution") is not True:
        return "magnetar production candidate runtime probe lost production runtime execution"
    if production_candidate_probe.get("scientificValidation") is not False:
        return "magnetar production candidate runtime probe overstates scientific validation"
    if production_candidate_probe.get("fullPhysicsValidation") is not False:
        return "magnetar production candidate runtime probe overstates full physics validation"
    if production_candidate_probe.get("fullFidelityMagnetarSimulation") is not False:
        return "magnetar production candidate runtime probe overstates full-fidelity simulation"
    if production_candidate_probe.get("blocker") != "full-physics-validation-not-run":
        return "magnetar production candidate runtime probe blocker is wrong"
    runtime_execution = production_boundary.get("productionHandlerRuntimeExecution", {})
    if runtime_execution.get("schema") != "eshkol.ulg.production-handler-runtime-execution.v0":
        return "magnetar production handler runtime execution schema is wrong"
    if runtime_execution.get("status") != "production-handler-runtime-smoke-executed":
        return "magnetar production handler runtime execution status is wrong"
    if runtime_execution.get("handlerId") != production_boundary.get("handlerId"):
        return "magnetar production handler runtime execution id is wrong"
    if runtime_execution.get("moduleSource") != "artifact.execution.module":
        return "magnetar production handler runtime execution module source is wrong"
    if runtime_execution.get("entryExport") != production_boundary.get("entryExport"):
        return "magnetar production handler runtime execution entry export is wrong"
    if runtime_execution.get("runtimeAbi") != production_boundary.get("runtimeAbi"):
        return "magnetar production handler runtime execution ABI is wrong"
    if runtime_execution.get("runtimeScope") != "production-candidate-host-imports":
        return "magnetar production handler runtime execution scope is wrong"
    if runtime_execution.get("executionClaim") != "production-candidate-host-import-runtime-smoke-only":
        return "magnetar production handler runtime execution claim is wrong"
    if runtime_execution.get("argumentMode") != "linear-memory-offsets":
        return "magnetar production handler runtime execution argument mode is wrong"
    if runtime_execution.get("parameterTypes") != ["i32", "i32"]:
        return "magnetar production handler runtime execution parameter types are wrong"
    if runtime_execution.get("resultTypes") != ["i32"]:
        return "magnetar production handler runtime execution result types are wrong"
    if runtime_execution.get("entryArgs") != production_candidate_probe.get("entryArgs"):
        return "magnetar production handler runtime execution args are wrong"
    if runtime_execution.get("entryResult") != production_candidate_probe.get("expectedEntryResult"):
        return "magnetar production handler runtime execution result is wrong"
    if runtime_execution.get("sampleSource") != production_candidate_probe.get("sampleSource"):
        return "magnetar production handler runtime execution sample source is wrong"
    if runtime_execution.get("linearMemoryBindingSource") != production_candidate_probe.get("linearMemoryBindingSource"):
        return "magnetar production handler runtime execution memory binding source is wrong"
    if runtime_execution.get("hostImportOptions") != production_candidate_probe.get("hostImportOptions"):
        return "magnetar production handler runtime execution host options are wrong"
    if runtime_execution.get("observedStdout") != production_candidate_probe.get("observedStdout"):
        return "magnetar production handler runtime execution stdout evidence is wrong"
    if runtime_execution.get("changedBytesInDeclaredTensorRange") != (
        production_candidate_probe.get("changedBytesInDeclaredTensorRange")
    ):
        return "magnetar production handler runtime execution changed bytes are wrong"
    if runtime_execution.get("outputTensorsProducedByEntryExport") is not True:
        return "magnetar production handler runtime execution did not record output tensors"
    if runtime_execution.get("hostImportCallCounts") != production_candidate_probe.get("hostImportCallCounts"):
        return "magnetar production handler runtime execution call counts are wrong"
    if runtime_execution.get("expectedOutputTensors") != production_candidate_probe.get("expectedOutputTensors"):
        return "magnetar production handler runtime execution expected outputs are wrong"
    if runtime_execution.get("scientificValidation") is not False:
        return "magnetar production handler runtime execution overstates scientific validation"
    if runtime_execution.get("fullPhysicsValidation") is not False:
        return "magnetar production handler runtime execution overstates full physics validation"
    if runtime_execution.get("fullFidelityMagnetarSimulation") is not False:
        return "magnetar production handler runtime execution overstates full-fidelity simulation"
    if runtime_execution.get("blockedBy") != PRODUCTION_HANDLER_REQUIRED_BLOCKERS:
        return "magnetar production handler runtime execution blockers are wrong"
    full_physics_requirements = production_boundary.get("fullPhysicsValidationRequirements", {})
    if full_physics_requirements.get("schema") != "eshkol.ulg.full-physics-validation-requirements.v0":
        return "magnetar full-physics requirements schema is wrong"
    if full_physics_requirements.get("status") != "declared-not-run":
        return "magnetar full-physics requirements status is wrong"
    if full_physics_requirements.get("ready") is not False:
        return "magnetar full-physics requirements overstate readiness"
    if full_physics_requirements.get("validationScope") != "magnetar-production-handler-full-physics":
        return "magnetar full-physics requirements scope is wrong"
    if full_physics_requirements.get("producerSchema") != (
        "peercompute.multiscale.scenario-runtime-evidence-manifest.v0"
    ):
        return "magnetar full-physics requirements producer schema is wrong"
    if full_physics_requirements.get("requiredValidationSchema") != (
        "peercompute.multiscale.scenario-scientific-runtime-validation.v0"
    ):
        return "magnetar full-physics requirements validation schema is wrong"
    if full_physics_requirements.get("requiredValidationScope") != (
        "magnetar-scientific-runtime-reference-validation"
    ):
        return "magnetar full-physics requirements validation scope is wrong"
    if full_physics_requirements.get("requiredRuntimeEvidenceFamilies") != FULL_PHYSICS_RUNTIME_EVIDENCE_FAMILIES:
        return "magnetar full-physics requirements families are wrong"
    if full_physics_requirements.get("requiredHashFields") != FULL_PHYSICS_REQUIRED_HASH_FIELDS:
        return "magnetar full-physics requirements hash fields are wrong"
    expected_runtime_evidence = [
        {
            "family": family,
            "schema": schema,
            "status": "required-not-provided",
            "required": True,
        }
        for family, schema in zip(FULL_PHYSICS_RUNTIME_EVIDENCE_FAMILIES, FULL_PHYSICS_RUNTIME_EVIDENCE_SCHEMAS)
    ]
    if full_physics_requirements.get("requiredRuntimeEvidence") != expected_runtime_evidence:
        return "magnetar full-physics requirements runtime evidence list is wrong"
    if full_physics_requirements.get("blockedBy") != PRODUCTION_HANDLER_REQUIRED_BLOCKERS:
        return "magnetar full-physics requirements blockers are wrong"
    dispatch_preflight = production_boundary.get("dispatchPreflight", {})
    if dispatch_preflight.get("schema") != "eshkol.ulg.production-handler-dispatch-preflight.v0":
        return "magnetar production dispatch preflight schema is wrong"
    if dispatch_preflight.get("status") != "blocked":
        return "magnetar production dispatch preflight status is wrong"
    if dispatch_preflight.get("ready") is not False:
        return "magnetar production dispatch preflight overstates readiness"
    if dispatch_preflight.get("dispatchSchema") != production_boundary.get("dispatchSchema"):
        return "magnetar production dispatch preflight dispatch schema is wrong"
    if dispatch_preflight.get("entryExport") != production_boundary.get("entryExport"):
        return "magnetar production dispatch preflight entry export is wrong"
    if dispatch_preflight.get("currentRuntimeAbi") != production_boundary.get("runtimeAbi"):
        return "magnetar production dispatch preflight current runtime ABI is wrong"
    if dispatch_preflight.get("requiredRuntimeAbi") != (
        "wasm32-unknown-unknown:eshkol-host-imports-production-candidate-v0"
    ):
        return "magnetar production dispatch preflight required ABI is wrong"
    if dispatch_preflight.get("moduleContentAddressing") != "required":
        return "magnetar production dispatch preflight module addressing is wrong"
    if dispatch_preflight.get("moduleSha256Field") != "artifact.execution.module.sha256":
        return "magnetar production dispatch preflight module hash field is wrong"
    if dispatch_preflight.get("tensorMemoryBindingSource") != (
        "validation.closureDescriptor.descriptorBinding.closureTensorRuntimeContract.linearMemoryBinding"
    ):
        return "magnetar production dispatch preflight tensor memory source is wrong"
    if dispatch_preflight.get("hostImportsCandidateSource") != (
        "productionHandlerBoundary.hostImports.productionCandidate"
    ):
        return "magnetar production dispatch preflight host import candidate source is wrong"
    if dispatch_preflight.get("requiredChecks") != PRODUCTION_DISPATCH_PREFLIGHT_REQUIRED_CHECKS:
        return "magnetar production dispatch preflight checks are wrong"
    if dispatch_preflight.get("rejectedRuntimeScopes") != ["deterministic-runtime-smoke-stubs"]:
        return "magnetar production dispatch preflight rejected runtime scopes are wrong"
    if dispatch_preflight.get("runtimeSmokeStubsAllowed") is not False:
        return "magnetar production dispatch preflight permits smoke stubs"
    if dispatch_preflight.get("handlerReadyRequired") is not True:
        return "magnetar production dispatch preflight does not require handler readiness"
    if dispatch_preflight.get("runtimeExecutionRequired") is not True:
        return "magnetar production dispatch preflight does not require runtime execution"
    if dispatch_preflight.get("fullPhysicsValidationRequired") is not True:
        return "magnetar production dispatch preflight does not require full physics validation"
    if dispatch_preflight.get("scientificValidationRequired") is not True:
        return "magnetar production dispatch preflight does not require scientific validation"
    if dispatch_preflight.get("blockedBy") != PRODUCTION_HANDLER_REQUIRED_BLOCKERS:
        return "magnetar production dispatch preflight blockers are wrong"
    check_results = dispatch_preflight.get("checkResults", [])
    if len(check_results) != len(PRODUCTION_DISPATCH_PREFLIGHT_REQUIRED_CHECKS):
        return "magnetar production dispatch preflight check result count is wrong"
    check_result_by_name = {
        entry.get("check"): entry for entry in check_results if isinstance(entry, dict)
    }
    if list(check_result_by_name) != PRODUCTION_DISPATCH_PREFLIGHT_REQUIRED_CHECKS:
        return "magnetar production dispatch preflight check result order is wrong"
    module_hash_result = check_result_by_name.get("artifact-module-sha256-matches-module-ref", {})
    if module_hash_result.get("status") != "pass" or module_hash_result.get("ready") is not True:
        return "magnetar production dispatch preflight module hash check did not pass"
    observed_module_hash = module_hash_result.get("observed", {})
    if observed_module_hash.get("moduleSha256") != observed_module_hash.get("provenanceWasmSha256"):
        return "magnetar production dispatch preflight module hash evidence diverged"
    non_stub_result = check_result_by_name.get("non-stub-host-imports-present", {})
    if non_stub_result.get("status") != "pass" or non_stub_result.get("ready") is not True:
        return "magnetar production dispatch preflight non-stub import check did not pass"
    handler_contract_result = check_result_by_name.get("production-handler-contract-declared", {})
    if handler_contract_result.get("status") != "pass" or handler_contract_result.get("ready") is not True:
        return "magnetar production dispatch preflight handler contract check did not pass"
    probe_result = check_result_by_name.get("production-candidate-runtime-probe-passed", {})
    if probe_result.get("status") != "pass" or probe_result.get("ready") is not True:
        return "magnetar production dispatch preflight production-candidate probe check did not pass"
    full_physics_result = check_result_by_name.get("full-physics-validation-evidence-present", {})
    if full_physics_result.get("status") != "blocked" or full_physics_result.get("ready") is not False:
        return "magnetar production dispatch preflight full-physics check did not stay blocked"
    if full_physics_result.get("evidenceSource") != "productionHandlerBoundary.fullPhysicsValidationRequirements":
        return "magnetar production dispatch preflight full-physics evidence source is wrong"
    full_physics_observed = full_physics_result.get("observed", {})
    if full_physics_observed.get("schema") != "eshkol.ulg.full-physics-validation-requirements.v0":
        return "magnetar production dispatch preflight full-physics observed schema is wrong"
    if full_physics_observed.get("requiredRuntimeEvidenceFamilies") != FULL_PHYSICS_RUNTIME_EVIDENCE_FAMILIES:
        return "magnetar production dispatch preflight full-physics observed families are wrong"
    check_summary = dispatch_preflight.get("checkSummary", {})
    if check_summary.get("schema") != "eshkol.ulg.production-handler-dispatch-preflight-check-summary.v0":
        return "magnetar production dispatch preflight check summary schema is wrong"
    if check_summary.get("ready") is not False or check_summary.get("status") != "blocked":
        return "magnetar production dispatch preflight check summary overstates readiness"
    if check_summary.get("totalRequiredCheckCount") != len(PRODUCTION_DISPATCH_PREFLIGHT_REQUIRED_CHECKS):
        return "magnetar production dispatch preflight check summary total is wrong"
    if check_summary.get("passedCount") != len(PRODUCTION_DISPATCH_PREFLIGHT_PASSED_CHECKS):
        return "magnetar production dispatch preflight passed count is wrong"
    if check_summary.get("blockedCount") != len(PRODUCTION_DISPATCH_PREFLIGHT_BLOCKED_CHECKS):
        return "magnetar production dispatch preflight blocked count is wrong"
    if check_summary.get("passedChecks") != PRODUCTION_DISPATCH_PREFLIGHT_PASSED_CHECKS:
        return "magnetar production dispatch preflight passed checks are wrong"
    if check_summary.get("blockedChecks") != PRODUCTION_DISPATCH_PREFLIGHT_BLOCKED_CHECKS:
        return "magnetar production dispatch preflight blocked checks are wrong"
    if production_boundary.get("allowedExecutionClaims") != [
        "deterministic-tensor-runtime-smoke-only",
        "production-candidate-host-import-runtime-smoke-only",
    ]:
        return "magnetar production handler boundary execution claim allowlist is wrong"
    production_blockers = set(production_boundary.get("blockers", []))
    required_production_blockers = set(PRODUCTION_HANDLER_REQUIRED_BLOCKERS)
    if production_blockers != required_production_blockers:
        return "magnetar production handler boundary blockers are incomplete"
    if production_boundary.get("derivativeStatus") != "declared-not-computed":
        return "magnetar production handler boundary overstates derivative computation"
    if production_boundary.get("scientificValidation") is not False:
        return "magnetar production handler boundary overstates scientific validation"
    if production_boundary.get("fullPhysicsValidation") is not False:
        return "magnetar production handler boundary overstates full physics validation"
    if production_boundary.get("fullFidelityMagnetarSimulation") is not False:
        return "magnetar production handler boundary overstates full-fidelity simulation"
    tensor_runtime_contract = descriptor_binding.get("closureTensorRuntimeContract", {})
    if tensor_runtime_contract.get("schema") != "eshkol.ulg.magnetar-closure-tensor-runtime-contract.v0":
        return "magnetar tensor runtime contract schema is wrong"
    if tensor_runtime_contract.get("contractId") != "eshkol:magnetar-closure-tensor-runtime-contract:v0":
        return "magnetar tensor runtime contract id is wrong"
    if tensor_runtime_contract.get("status") != "declared-fixture-contract":
        return "magnetar tensor runtime contract status is wrong"
    if tensor_runtime_contract.get("runtimeAbi") != "wasm32-unknown-unknown:eshkol-host-imports-production-candidate-v0":
        return "magnetar tensor runtime ABI is wrong"
    if tensor_runtime_contract.get("executionClaim") != "deterministic-tensor-runtime-smoke-only":
        return "magnetar tensor runtime execution claim is wrong"
    if tensor_runtime_contract.get("entryExport") != "main":
        return "magnetar tensor runtime entry export is wrong"
    if tensor_runtime_contract.get("tensorMemoryModel") != "host-managed-linear-f64":
        return "magnetar tensor runtime memory model is wrong"
    if tensor_runtime_contract.get("coordinateSystem") != "normalized-radial-cell":
        return "magnetar tensor runtime coordinate system is wrong"
    if tensor_runtime_contract.get("inputTensorIds") != ["magnetar-state-vector", "closure-control-vector"]:
        return "magnetar tensor runtime input ids are wrong"
    if tensor_runtime_contract.get("outputTensorIds") != ["magnetar-closure-update", "closure-residual"]:
        return "magnetar tensor runtime output ids are wrong"
    tensor_descriptors = tensor_runtime_contract.get("tensorDescriptors", {})
    if tensor_descriptors.get("magnetar-state-vector", {}).get("byteLength") != 64:
        return "magnetar tensor runtime state-vector byte length is wrong"
    if tensor_descriptors.get("closure-control-vector", {}).get("componentCount") != 4:
        return "magnetar tensor runtime control-vector component count is wrong"
    if tensor_descriptors.get("magnetar-closure-update", {}).get("direction") != "output":
        return "magnetar tensor runtime update direction is wrong"
    if tensor_descriptors.get("closure-residual", {}).get("shape") != [1]:
        return "magnetar tensor runtime residual shape is wrong"
    contract_table = tensor_runtime_contract.get("interpolationTable", {})
    if contract_table.get("id") != "ulg:magnetar-radial-cell-interpolation-table:v0":
        return "magnetar tensor runtime interpolation table id is wrong"
    if contract_table.get("contentHash") != "sha256:82ca16463d7ffe1d170adb266be61c3959b22a6c352751e99f0f510738a14165":
        return "magnetar tensor runtime interpolation table hash is wrong"
    if contract_table.get("sampleCount") != 4:
        return "magnetar tensor runtime interpolation sample count is wrong"
    sample_shape_validation = tensor_runtime_contract.get("sampleShapeValidation", {})
    if sample_shape_validation.get("schema") != "eshkol.ulg.tensor-sample-shape-validation.v0":
        return "magnetar tensor runtime sample-shape validation schema is wrong"
    if sample_shape_validation.get("status") != "pass":
        return "magnetar tensor runtime sample-shape validation did not pass"
    if sample_shape_validation.get("validatedSampleCount") != 4:
        return "magnetar tensor runtime sample-shape validation count is wrong"
    if sample_shape_validation.get("scientificValidation") is not False:
        return "magnetar tensor runtime sample-shape validation overstates scientific validation"
    linear_memory_error = validate_linear_memory_binding(tensor_runtime_contract)
    if linear_memory_error:
        return linear_memory_error
    expected_contract_hash = compute_contract_hash(tensor_runtime_contract)
    if tensor_runtime_contract.get("contractHash") != expected_contract_hash:
        return "magnetar tensor runtime contract hash is wrong"
    if tensor_runtime_contract.get("runtimeStatus") != "deterministic-runtime-smoke-executed":
        return "magnetar tensor runtime contract runtime status is wrong"
    if tensor_runtime_contract.get("scientificValidation") is not False:
        return "magnetar tensor runtime contract overstates scientific validation"
    if tensor_runtime_contract.get("fullPhysicsValidation") is not False:
        return "magnetar tensor runtime contract overstates full physics validation"
    runtime_binding = descriptor_binding.get("runtimeBinding", {})
    if runtime_binding.get("runtimeStatus") != "deterministic-runtime-smoke-executed":
        return "magnetar runtime binding runtime status is wrong"
    if runtime_binding.get("linearMemoryBindingStatus") != "entry-export-runtime-smoke-passed":
        return "magnetar runtime binding linear memory status is wrong"
    if runtime_binding.get("entryExportConsumesOffsets") is not True:
        return "magnetar runtime binding did not record entry export consumption"
    if runtime_binding.get("derivativeStatus") != "declared-not-computed":
        return "magnetar runtime binding overstates derivative computation"
    if runtime_binding.get("scientificValidation") is not False:
        return "magnetar runtime binding overstates scientific validation"
    if runtime_binding.get("fullPhysicsValidation") is not False:
        return "magnetar runtime binding overstates full physics validation"

    uncertainty = artifact.get("uncertainty", {})
    if uncertainty.get("model") != "descriptor-only":
        return "magnetar uncertainty model was not emitted"
    derivatives = artifact.get("derivatives", [])
    if len(derivatives) != 1 or derivatives[0].get("shape") != [8, 8]:
        return "magnetar derivative placeholder was not emitted"

    provenance = artifact.get("provenance", {})
    if provenance.get("createdAt") != FIXED_CREATED_AT:
        return "magnetar fixture did not preserve fixed createdAt"
    expected_source_sha256 = f"sha256:{sha256_file(source_path)}"
    if provenance.get("sourceSha256") != expected_source_sha256:
        return "magnetar fixture sourceSha256 does not match source file"
    if provenance.get("inputHash") != expected_source_sha256:
        return "magnetar fixture inputHash does not match source file"
    module_sha256 = artifact.get("execution", {}).get("module", {}).get("sha256")
    if provenance.get("wasmSha256") != module_sha256:
        return "magnetar fixture wasmSha256 does not match execution module"
    source_contracts = provenance.get("sourceContracts", [])
    if len(source_contracts) != 1:
        return "magnetar fixture source contract marker was not preserved"
    source_contract = source_contracts[0]
    if source_contract.get("schema") != "eshkol.ulg.define-ulg-closure-source.v0":
        return "magnetar source contract schema is wrong"
    if source_contract.get("closureKind") != "magnetar-closure-descriptor-fixture":
        return "magnetar source contract closure kind is wrong"
    if source_contract.get("entryExport") != "main":
        return "magnetar source contract entry export is wrong"
    if source_contract.get("tensorRuntimeContract") != "eshkol:magnetar-closure-tensor-runtime-contract:v0":
        return "magnetar source contract tensor runtime contract id is wrong"
    if source_contract.get("metadataPath") != "magnetar_closure.ulg-metadata.json":
        return "magnetar source contract metadata path is wrong"
    if source_contract.get("scientificValidation") is not False:
        return "magnetar source contract overstates scientific validation"
    if source_contract.get("fullPhysicsValidation") is not False:
        return "magnetar source contract overstates full physics validation"
    return None


def validate_define_ulg_closure_form_parser(
    repo_root: Path,
    temp_root: Path,
    metadata: Path,
    eshkol_run: Path,
) -> str | None:
    artifact_helper = load_artifact_helper(repo_root)
    bundle_helper = repo_root / "scripts" / "export_ulg_closure_bundle.py"
    magnetar_source = repo_root / "examples" / "magnetar_closure.esk"
    form_metadata = temp_root / "magnetar_closure.ulg-metadata.json"
    form_metadata.write_text(metadata.read_text(encoding="utf-8"), encoding="utf-8")
    form_source = temp_root / "form_magnetar_closure.esk"
    magnetar_body = "\n".join(
        line
        for line in magnetar_source.read_text(encoding="utf-8").splitlines()
        if "@define-ulg-closure" not in line
    )
    form_source.write_text(
        """(define-ulg-closure
  (schema "eshkol.ulg.define-ulg-closure-source.v0")
  (closureKind "magnetar-closure-descriptor-fixture")
  (entryExport "main")
  (tensorRuntimeContract "eshkol:magnetar-closure-tensor-runtime-contract:v0")
  (metadataPath "magnetar_closure.ulg-metadata.json")
  (scientificValidation #f)
  (fullPhysicsValidation #f))
"""
        + magnetar_body
        + "\n",
        encoding="utf-8",
    )
    source_contracts = artifact_helper.parse_ulg_source_contracts(form_source)
    if len(source_contracts) != 1:
        return "define-ulg-closure form parser did not emit exactly one source contract"
    source_contract = source_contracts[0]
    if source_contract.get("schema") != "eshkol.ulg.define-ulg-closure-source.v0":
        return "define-ulg-closure form parser lost schema"
    if source_contract.get("closureKind") != "magnetar-closure-descriptor-fixture":
        return "define-ulg-closure form parser lost closure kind"
    if source_contract.get("entryExport") != "main":
        return "define-ulg-closure form parser lost entry export"
    if source_contract.get("tensorRuntimeContract") != "eshkol:magnetar-closure-tensor-runtime-contract:v0":
        return "define-ulg-closure form parser lost tensor runtime contract"
    if source_contract.get("metadataPath") != "magnetar_closure.ulg-metadata.json":
        return "define-ulg-closure form parser lost metadata path"
    if source_contract.get("scientificValidation") is not False:
        return "define-ulg-closure form parser overstated scientific validation"
    if source_contract.get("fullPhysicsValidation") is not False:
        return "define-ulg-closure form parser overstated full physics validation"

    direct_wasm_path = temp_root / "form-direct.wasm"
    direct_compile_result = run(
        [
            str(eshkol_run),
            "--wasm",
            str(form_source),
            "-o",
            str(direct_wasm_path),
        ]
    )
    if direct_compile_result.returncode != 0:
        return "define-ulg-closure form direct compiler WASM export failed\n" + direct_compile_result.stdout
    if not direct_wasm_path.exists() or direct_wasm_path.read_bytes()[:4] != b"\x00asm":
        return "define-ulg-closure form direct compiler output is not WASM"

    form_bundle_dir = temp_root / "form-bundle"
    form_result = run(
        [
            sys.executable,
            str(bundle_helper),
            str(form_source),
            "--eshkol-run",
            str(eshkol_run),
            "--output-dir",
            str(form_bundle_dir),
            "--name",
            "magnetar-closure",
            "--metadata-json",
            str(form_metadata),
            "--require-export",
            "main",
            "--created-at",
            FIXED_CREATED_AT,
        ]
    )
    if form_result.returncode != 0:
        return "define-ulg-closure form bundle export failed\n" + form_result.stdout
    form_artifact = read_json(form_bundle_dir / "magnetar-closure.ulg.json")
    form_artifact_error = validate_artifact(form_artifact, form_source)
    if form_artifact_error:
        return form_artifact_error
    compile_filter = form_artifact.get("provenance", {}).get("sourceContractCompileFilter", {})
    if compile_filter.get("schema") != "eshkol.ulg.source-contract-compile-filter.v0":
        return "define-ulg-closure form bundle did not record compile filter schema"
    if compile_filter.get("strippedForm") != "define-ulg-closure":
        return "define-ulg-closure form bundle compile filter stripped the wrong form"
    if compile_filter.get("strippedTopLevelFormCount") != 1:
        return "define-ulg-closure form bundle compile filter count is wrong"
    if compile_filter.get("preservesSourceSha256") is not True:
        return "define-ulg-closure form bundle compile filter did not preserve source hash semantics"

    overclaim_source = temp_root / "overclaim_magnetar_closure.esk"
    overclaim_source.write_text(
        form_source.read_text(encoding="utf-8").replace("(scientificValidation #f)", "(scientificValidation #t)"),
        encoding="utf-8",
    )
    try:
        artifact_helper.parse_ulg_source_contracts(overclaim_source)
    except RuntimeError as exc:
        if "overstates validation" not in str(exc):
            return "define-ulg-closure form overclaim rejection did not explain validation"
    else:
        return "define-ulg-closure form parser accepted a scientificValidation overclaim"

    return None


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    repo_root = args.repo_root.resolve()
    helper = repo_root / "scripts" / "export_ulg_closure_bundle.py"
    source = repo_root / "examples" / "magnetar_closure.esk"
    metadata = repo_root / "examples" / "magnetar_closure.ulg-metadata.json"
    schema_path = args.schema.resolve()
    contract_schema_path = args.contract_schema.resolve()

    for path, label in (
        (helper, "bundle helper"),
        (source, "magnetar example"),
        (metadata, "magnetar metadata"),
        (schema_path, "ULG schema"),
        (contract_schema_path, "ULG magnetar contract schema"),
        (args.eshkol_run, "eshkol-run"),
    ):
        if not path.exists():
            return fail(f"{label} missing: {path}")

    schema = read_json(schema_path)
    contract_schema = read_json(contract_schema_path)
    with tempfile.TemporaryDirectory(prefix="eshkol-ulg-magnetar-fixture-") as tmp:
        bundle_dir = Path(tmp) / "bundle"
        result = run(
            [
                sys.executable,
                str(helper),
                str(source),
                "--eshkol-run",
                str(args.eshkol_run),
                "--output-dir",
                str(bundle_dir),
                "--name",
                "magnetar-closure",
                "--metadata-json",
                str(metadata),
                "--require-export",
                "main",
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if result.returncode != 0:
            return fail("magnetar bundle export failed\n" + result.stdout)

        artifact_path = bundle_dir / "magnetar-closure.ulg.json"
        manifest_path = bundle_dir / "ulg_bundle_manifest.json"
        wasm_path = bundle_dir / "magnetar-closure.wasm"
        for path in (artifact_path, manifest_path, wasm_path):
            if not path.exists():
                return fail(f"bundle output missing: {path}")
        if wasm_path.read_bytes()[:4] != b"\x00asm":
            return fail("magnetar bundle WASM is missing magic header")

        artifact = read_json(artifact_path)
        validation_error = schema_validation_error(schema, artifact)
        if validation_error:
            return fail(validation_error)
        contract_validation_error = schema_validation_error(contract_schema, artifact)
        if contract_validation_error:
            return fail(contract_validation_error)
        artifact_error = validate_artifact(artifact, source)
        if artifact_error:
            return fail(artifact_error)

        bad_check_summary_artifact = copy.deepcopy(artifact)
        bad_check_summary_artifact["validation"]["closureDescriptor"]["descriptorBinding"][
            "productionHandlerBoundary"
        ]["dispatchPreflight"]["checkSummary"]["passedCount"] = 8
        if schema_validation_error(contract_schema, bad_check_summary_artifact) is None:
            return fail("magnetar production dispatch preflight check summary drift was not rejected")

        bad_check_results_artifact = copy.deepcopy(artifact)
        bad_check_results_artifact["validation"]["closureDescriptor"]["descriptorBinding"][
            "productionHandlerBoundary"
        ]["dispatchPreflight"]["checkResults"] = []
        if validate_artifact(bad_check_results_artifact, source) is None:
            return fail("magnetar production dispatch preflight missing check results were not rejected")

        manifest = read_json(manifest_path)
        if manifest.get("source", {}).get("type") != "eshkol-source":
            return fail("magnetar bundle manifest source type is wrong")
        copy_files = set(manifest.get("manualDeploy", {}).get("copyFiles", []))
        if "magnetar-closure.ulg.json" not in copy_files or "magnetar-closure.wasm" not in copy_files:
            return fail("magnetar bundle manifest copyFiles is incomplete")

        form_parser_error = validate_define_ulg_closure_form_parser(repo_root, Path(tmp), metadata, args.eshkol_run)
        if form_parser_error:
            return fail(form_parser_error)

        bad_handler_metadata = Path(tmp) / "bad_handler_boundary.ulg-metadata.json"
        bad_handler_json = read_json(metadata)
        bad_handler_json["validation"]["closureDescriptor"]["descriptorBinding"]["productionHandlerBoundary"][
            "runtimeExecution"
        ] = False
        bad_handler_metadata.write_text(json.dumps(bad_handler_json), encoding="utf-8")
        bad_handler_bundle_dir = Path(tmp) / "bad-handler-bundle"
        bad_handler_result = run(
            [
                sys.executable,
                str(helper),
                str(source),
                "--eshkol-run",
                str(args.eshkol_run),
                "--output-dir",
                str(bad_handler_bundle_dir),
                "--name",
                "magnetar-closure",
                "--metadata-json",
                str(bad_handler_metadata),
                "--require-export",
                "main",
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if bad_handler_result.returncode == 0:
            return fail("magnetar production handler runtime underclaim was not rejected")
        if "productionHandlerBoundary.runtimeExecution" not in bad_handler_result.stdout:
            return fail("magnetar production handler underclaim rejection did not name runtimeExecution")

        bad_runtime_execution_metadata = Path(tmp) / "bad_runtime_execution.ulg-metadata.json"
        bad_runtime_execution_json = read_json(metadata)
        bad_runtime_execution_json["validation"]["closureDescriptor"]["descriptorBinding"][
            "productionHandlerBoundary"
        ]["productionHandlerRuntimeExecution"]["status"] = "failed"
        bad_runtime_execution_metadata.write_text(json.dumps(bad_runtime_execution_json), encoding="utf-8")
        bad_runtime_execution_bundle_dir = Path(tmp) / "bad-runtime-execution-bundle"
        bad_runtime_execution_result = run(
            [
                sys.executable,
                str(helper),
                str(source),
                "--eshkol-run",
                str(args.eshkol_run),
                "--output-dir",
                str(bad_runtime_execution_bundle_dir),
                "--name",
                "magnetar-closure",
                "--metadata-json",
                str(bad_runtime_execution_metadata),
                "--require-export",
                "main",
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if bad_runtime_execution_result.returncode == 0:
            return fail("magnetar production handler runtime evidence drift was not rejected")
        if "productionHandlerRuntimeExecution.status" not in bad_runtime_execution_result.stdout:
            return fail("magnetar runtime evidence rejection did not name status")

        bad_full_physics_requirements_metadata = Path(tmp) / "bad_full_physics_requirements.ulg-metadata.json"
        bad_full_physics_requirements_json = read_json(metadata)
        bad_full_physics_requirements_json["validation"]["closureDescriptor"]["descriptorBinding"][
            "productionHandlerBoundary"
        ]["fullPhysicsValidationRequirements"]["requiredRuntimeEvidence"][1]["family"] = "pic-drift"
        bad_full_physics_requirements_metadata.write_text(
            json.dumps(bad_full_physics_requirements_json),
            encoding="utf-8",
        )
        bad_full_physics_requirements_bundle_dir = Path(tmp) / "bad-full-physics-requirements-bundle"
        bad_full_physics_requirements_result = run(
            [
                sys.executable,
                str(helper),
                str(source),
                "--eshkol-run",
                str(args.eshkol_run),
                "--output-dir",
                str(bad_full_physics_requirements_bundle_dir),
                "--name",
                "magnetar-closure",
                "--metadata-json",
                str(bad_full_physics_requirements_metadata),
                "--require-export",
                "main",
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if bad_full_physics_requirements_result.returncode == 0:
            return fail("magnetar full-physics requirements drift was not rejected")
        if "fullPhysicsValidationRequirements.requiredRuntimeEvidence" not in (
            bad_full_physics_requirements_result.stdout
        ):
            return fail("magnetar full-physics requirements rejection did not name runtime evidence")

        bad_production_candidate_metadata = Path(tmp) / "bad_production_host_import_candidate.ulg-metadata.json"
        bad_production_candidate_json = read_json(metadata)
        bad_production_candidate_json["validation"]["closureDescriptor"]["descriptorBinding"][
            "productionHandlerBoundary"
        ]["hostImports"]["productionCandidate"]["runtimeSmokeStubsAllowed"] = True
        bad_production_candidate_metadata.write_text(
            json.dumps(bad_production_candidate_json),
            encoding="utf-8",
        )
        bad_production_candidate_bundle_dir = Path(tmp) / "bad-production-host-import-candidate-bundle"
        bad_production_candidate_result = run(
            [
                sys.executable,
                str(helper),
                str(source),
                "--eshkol-run",
                str(args.eshkol_run),
                "--output-dir",
                str(bad_production_candidate_bundle_dir),
                "--name",
                "magnetar-closure",
                "--metadata-json",
                str(bad_production_candidate_metadata),
                "--require-export",
                "main",
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if bad_production_candidate_result.returncode == 0:
            return fail("magnetar production host import candidate smoke-stub overclaim was not rejected")
        if "productionCandidate.runtimeSmokeStubsAllowed" not in bad_production_candidate_result.stdout:
            return fail("magnetar production host import candidate rejection did not name runtimeSmokeStubsAllowed")

        bad_dispatch_preflight_metadata = Path(tmp) / "bad_dispatch_preflight.ulg-metadata.json"
        bad_dispatch_preflight_json = read_json(metadata)
        bad_dispatch_preflight_json["validation"]["closureDescriptor"]["descriptorBinding"][
            "productionHandlerBoundary"
        ]["dispatchPreflight"]["runtimeSmokeStubsAllowed"] = True
        bad_dispatch_preflight_metadata.write_text(
            json.dumps(bad_dispatch_preflight_json),
            encoding="utf-8",
        )
        bad_dispatch_preflight_bundle_dir = Path(tmp) / "bad-dispatch-preflight-bundle"
        bad_dispatch_preflight_result = run(
            [
                sys.executable,
                str(helper),
                str(source),
                "--eshkol-run",
                str(args.eshkol_run),
                "--output-dir",
                str(bad_dispatch_preflight_bundle_dir),
                "--name",
                "magnetar-closure",
                "--metadata-json",
                str(bad_dispatch_preflight_metadata),
                "--require-export",
                "main",
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if bad_dispatch_preflight_result.returncode == 0:
            return fail("magnetar production dispatch preflight smoke-stub overclaim was not rejected")
        if "dispatchPreflight.runtimeSmokeStubsAllowed" not in bad_dispatch_preflight_result.stdout:
            return fail("magnetar production dispatch preflight rejection did not name runtimeSmokeStubsAllowed")

        bad_candidate_probe_metadata = Path(tmp) / "bad_candidate_runtime_probe.ulg-metadata.json"
        bad_candidate_probe_json = read_json(metadata)
        bad_candidate_probe_json["validation"]["closureDescriptor"]["descriptorBinding"][
            "productionHandlerBoundary"
        ]["productionCandidateRuntimeProbe"]["status"] = "failed"
        bad_candidate_probe_metadata.write_text(
            json.dumps(bad_candidate_probe_json),
            encoding="utf-8",
        )
        bad_candidate_probe_bundle_dir = Path(tmp) / "bad-candidate-runtime-probe-bundle"
        bad_candidate_probe_result = run(
            [
                sys.executable,
                str(helper),
                str(source),
                "--eshkol-run",
                str(args.eshkol_run),
                "--output-dir",
                str(bad_candidate_probe_bundle_dir),
                "--name",
                "magnetar-closure",
                "--metadata-json",
                str(bad_candidate_probe_metadata),
                "--require-export",
                "main",
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if bad_candidate_probe_result.returncode == 0:
            return fail("magnetar production candidate runtime probe drift was not rejected")
        if "productionCandidateRuntimeProbe.status" not in bad_candidate_probe_result.stdout:
            return fail("magnetar production candidate runtime probe rejection did not name status")

        bad_linear_metadata = Path(tmp) / "bad_linear_memory_binding.ulg-metadata.json"
        bad_linear_json = read_json(metadata)
        bad_linear_json["validation"]["closureDescriptor"]["descriptorBinding"]["closureTensorRuntimeContract"][
            "linearMemoryBinding"
        ]["scientificValidation"] = True
        bad_linear_metadata.write_text(json.dumps(bad_linear_json), encoding="utf-8")
        bad_linear_bundle_dir = Path(tmp) / "bad-linear-bundle"
        bad_linear_result = run(
            [
                sys.executable,
                str(helper),
                str(source),
                "--eshkol-run",
                str(args.eshkol_run),
                "--output-dir",
                str(bad_linear_bundle_dir),
                "--name",
                "magnetar-closure",
                "--metadata-json",
                str(bad_linear_metadata),
                "--require-export",
                "main",
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if bad_linear_result.returncode == 0:
            return fail("magnetar linear memory scientific-validation overclaim was not rejected")
        if "linearMemoryBinding.scientificValidation" not in bad_linear_result.stdout:
            return fail("magnetar linear memory overclaim rejection did not name scientificValidation")

        bad_probe_metadata = Path(tmp) / "bad_entry_export_offset_probe.ulg-metadata.json"
        bad_probe_json = read_json(metadata)
        bad_probe_json["validation"]["closureDescriptor"]["descriptorBinding"]["closureTensorRuntimeContract"][
            "linearMemoryBinding"
        ]["entryExportOffsetProbe"]["fullPhysicsValidation"] = True
        bad_probe_metadata.write_text(json.dumps(bad_probe_json), encoding="utf-8")
        bad_probe_bundle_dir = Path(tmp) / "bad-probe-bundle"
        bad_probe_result = run(
            [
                sys.executable,
                str(helper),
                str(source),
                "--eshkol-run",
                str(args.eshkol_run),
                "--output-dir",
                str(bad_probe_bundle_dir),
                "--name",
                "magnetar-closure",
                "--metadata-json",
                str(bad_probe_metadata),
                "--require-export",
                "main",
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if bad_probe_result.returncode == 0:
            return fail("magnetar entry export offset probe physics overclaim was not rejected")
        if "entryExportOffsetProbe.fullPhysicsValidation" not in bad_probe_result.stdout:
            return fail("magnetar entry export offset probe rejection did not name fullPhysicsValidation")

        bad_source = Path(tmp) / "bad_magnetar_closure.esk"
        bad_metadata = Path(tmp) / "magnetar_closure.ulg-metadata.json"
        bad_metadata.write_text(metadata.read_text(encoding="utf-8"), encoding="utf-8")
        bad_source.write_text(
            source.read_text(encoding="utf-8").replace(
                "tensorRuntimeContract=eshkol:magnetar-closure-tensor-runtime-contract:v0",
                "tensorRuntimeContract=eshkol:wrong-magnetar-contract:v0",
            ),
            encoding="utf-8",
        )
        bad_bundle_dir = Path(tmp) / "bad-bundle"
        bad_result = run(
            [
                sys.executable,
                str(helper),
                str(bad_source),
                "--eshkol-run",
                str(args.eshkol_run),
                "--output-dir",
                str(bad_bundle_dir),
                "--name",
                "magnetar-closure",
                "--metadata-json",
                str(bad_metadata),
                "--require-export",
                "main",
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if bad_result.returncode == 0:
            return fail("magnetar source contract drift was not rejected")
        if "tensorRuntimeContract" not in bad_result.stdout:
            return fail("magnetar source contract drift rejection did not name tensorRuntimeContract")

    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
