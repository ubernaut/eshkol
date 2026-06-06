#!/usr/bin/env python3
"""Regression test for the magnetar-oriented ULG closure fixture."""

from __future__ import annotations

import argparse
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
FIXED_CREATED_AT = "2026-06-06T12:34:56Z"


def fail(message: str) -> int:
    print(f"FAIL: {message}", file=sys.stderr)
    return 1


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
    return parser.parse_args(argv)


def read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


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


def validate_artifact(artifact: dict[str, object]) -> str | None:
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
    if validation.get("status") != "descriptor-only":
        return "magnetar fixture validation status is not descriptor-only"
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
    if output_semantics.get("entryArgs") != [0, 0]:
        return "magnetar runtime-smoke entry args are wrong"
    if output_semantics.get("expectedEntryResult") != 0:
        return "magnetar runtime-smoke expected entry result is wrong"
    stdout = output_semantics.get("stdout", {})
    if stdout.get("expectedText") != "1048560\n10485441048528\n":
        return "magnetar runtime-smoke expected stdout text is wrong"
    if stdout.get("sha256") != "sha256:34a23605b7cacbeb83ef3391ae049c0bbcf38651b552eb9630eeca2165ca5768":
        return "magnetar runtime-smoke stdout hash is wrong"
    if stdout.get("byteLength") != 23:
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
    if moonlab_suite.get("contentHash") != "sha256:87e078026a9c2233afcccfd5c13f4ceb5d46cd301eb51fa7d0c15ef106a8e029":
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
    runtime_binding = descriptor_binding.get("runtimeBinding", {})
    if runtime_binding.get("runtimeStatus") != "declared-not-executed":
        return "magnetar runtime binding overstates execution"
    if runtime_binding.get("derivativeStatus") != "declared-not-computed":
        return "magnetar runtime binding overstates derivative computation"
    if runtime_binding.get("scientificValidation") is not False:
        return "magnetar runtime binding overstates scientific validation"

    uncertainty = artifact.get("uncertainty", {})
    if uncertainty.get("model") != "descriptor-only":
        return "magnetar uncertainty model was not emitted"
    derivatives = artifact.get("derivatives", [])
    if len(derivatives) != 1 or derivatives[0].get("shape") != [8, 8]:
        return "magnetar derivative placeholder was not emitted"

    provenance = artifact.get("provenance", {})
    if provenance.get("createdAt") != FIXED_CREATED_AT:
        return "magnetar fixture did not preserve fixed createdAt"
    return None


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    repo_root = args.repo_root.resolve()
    helper = repo_root / "scripts" / "export_ulg_closure_bundle.py"
    source = repo_root / "examples" / "magnetar_closure.esk"
    metadata = repo_root / "examples" / "magnetar_closure.ulg-metadata.json"
    schema_path = args.schema.resolve()

    for path, label in (
        (helper, "bundle helper"),
        (source, "magnetar example"),
        (metadata, "magnetar metadata"),
        (schema_path, "ULG schema"),
        (args.eshkol_run, "eshkol-run"),
    ):
        if not path.exists():
            return fail(f"{label} missing: {path}")

    schema = read_json(schema_path)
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
        artifact_error = validate_artifact(artifact)
        if artifact_error:
            return fail(artifact_error)

        manifest = read_json(manifest_path)
        if manifest.get("source", {}).get("type") != "eshkol-source":
            return fail("magnetar bundle manifest source type is wrong")
        copy_files = set(manifest.get("manualDeploy", {}).get("copyFiles", []))
        if "magnetar-closure.ulg.json" not in copy_files or "magnetar-closure.wasm" not in copy_files:
            return fail("magnetar bundle manifest copyFiles is incomplete")

    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
