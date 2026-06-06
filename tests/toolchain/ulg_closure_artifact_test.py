#!/usr/bin/env python3
"""Regression test for scripts/emit_ulg_closure_artifact.py."""

from __future__ import annotations

import argparse
import hashlib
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
REQUIRED_TOP_LEVEL = {
    "closureId",
    "sourceService",
    "closureKind",
    "inputs",
    "outputs",
    "execution",
    "validity",
    "provenance",
}
FIXED_CREATED_AT = "2026-06-06T12:34:56Z"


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
    return parser.parse_args(argv)


def load_schema(schema_path: Path) -> tuple[dict[str, object] | None, str | None]:
    if not schema_path.exists():
        return None, f"ULG closure artifact schema missing: {schema_path}"
    try:
        return json.loads(schema_path.read_text(encoding="utf-8")), None
    except json.JSONDecodeError as exc:
        return None, f"ULG closure artifact schema is invalid JSON: {exc}"


def schema_validation_error(
    schema: dict[str, object],
    artifact: dict[str, object],
    label: str,
) -> str | None:
    try:
        from jsonschema import Draft202012Validator
        from jsonschema.exceptions import SchemaError, ValidationError
    except ImportError as exc:
        return f"jsonschema is required to validate {label}: {exc}"

    try:
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(artifact)
    except SchemaError as exc:
        return f"ULG closure artifact schema is invalid: {exc.message}"
    except ValidationError as exc:
        path = ".".join(str(item) for item in exc.path)
        location = f" at {path}" if path else ""
        return f"{label} failed ULG schema validation{location}: {exc.message}"
    return None


def read_artifact(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    repo_root = args.repo_root.resolve()
    schema_path = args.schema.resolve()
    script = repo_root / "scripts" / "emit_ulg_closure_artifact.py"
    source = repo_root / "examples" / "hello.esk"

    if not script.exists():
        return fail(f"artifact helper missing: {script}")
    if not source.exists():
        return fail(f"hello example missing: {source}")
    if not args.eshkol_run.exists():
        return fail(f"eshkol-run missing: {args.eshkol_run}")
    schema, schema_error = load_schema(schema_path)
    if schema_error:
        return fail(schema_error)

    with tempfile.TemporaryDirectory(prefix="eshkol-ulg-artifact-test-") as tmp:
        temp_root = Path(tmp)
        wasm_path = temp_root / "hello.wasm"
        artifact_path = temp_root / "hello.ulg.json"

        result = run(
            [
                sys.executable,
                str(script),
                str(source),
                "--eshkol-run",
                str(args.eshkol_run),
                "--wasm-output",
                str(wasm_path),
                "--artifact",
                str(artifact_path),
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if result.returncode != 0:
            return fail("artifact helper failed\n" + result.stdout)
        if not wasm_path.exists():
            return fail("helper did not create WASM output")
        if wasm_path.read_bytes()[:4] != b"\x00asm":
            return fail("WASM output is missing magic header")
        if not artifact_path.exists():
            return fail("helper did not create artifact JSON")

        artifact = read_artifact(artifact_path)
        validation_error = schema_validation_error(schema, artifact, "default artifact")
        if validation_error:
            return fail(validation_error)
        missing = REQUIRED_TOP_LEVEL.difference(artifact)
        if missing:
            return fail(f"artifact missing top-level fields: {sorted(missing)}")
        if artifact["sourceService"] != "eshkol":
            return fail("artifact sourceService is not eshkol")
        if artifact["closureKind"] != "wasm-reference":
            return fail("artifact closureKind is not wasm-reference")
        if artifact["execution"]["target"] != "wasm32-unknown-unknown":
            return fail("artifact target is not wasm32-unknown-unknown")
        if artifact["execution"]["serviceWorkerSafe"] is not True:
            return fail("artifact is not marked service-worker safe")
        if artifact["execution"].get("hasStartSection") is not False:
            return fail("hello artifact unexpectedly has a WASM start section")
        if artifact["execution"].get("startFunctionIndex") is not None:
            return fail("hello artifact startFunctionIndex is not null")
        if artifact["execution"].get("entryExport") != "main":
            return fail("hello artifact entryExport is not main")
        entry_signature = artifact["execution"].get("entrySignature")
        if entry_signature != {"parameters": ["i32", "i32"], "results": ["i32"]}:
            return fail(f"hello entry signature was not emitted: {entry_signature}")
        if artifact["validity"]["requiresJit"] is not False:
            return fail("artifact unexpectedly requires JIT")
        if artifact["validity"]["requiresDynamicCode"] is not False:
            return fail("artifact unexpectedly requires dynamic code")
        if artifact["provenance"]["createdAt"] != FIXED_CREATED_AT:
            return fail("artifact did not preserve fixed createdAt")

        module = artifact["execution"]["module"]
        if module["url"] != "hello.wasm":
            return fail(f"module URL is not relative to the artifact: {module['url']}")
        expected_hash = "sha256:" + sha256_file(wasm_path)
        if module["sha256"] != expected_hash:
            return fail("module sha256 does not match the emitted WASM")
        if not isinstance(artifact["execution"]["imports"], list):
            return fail("imports field is not a list")
        if not isinstance(artifact["execution"]["exports"], list):
            return fail("exports field is not a list")
        if artifact["execution"]["wasmMetadata"]["hasStartSection"] is not False:
            return fail("wasmMetadata does not preserve no-start-section status")
        if artifact["execution"]["wasmMetadata"]["functionCount"] <= 0:
            return fail("wasmMetadata functionCount was not emitted")
        runtime_import = next(
            (
                item
                for item in artifact["execution"]["imports"]
                if item["name"] == "eshkol_runtime_init"
            ),
            None,
        )
        if not runtime_import:
            return fail("eshkol_runtime_init import was not emitted")
        if runtime_import.get("signature") != {"parameters": [], "results": ["i32"]}:
            return fail(f"eshkol_runtime_init signature was not emitted: {runtime_import.get('signature')}")
        memory_import = next(
            (
                item
                for item in artifact["execution"]["imports"]
                if item["name"] == "__linear_memory"
            ),
            None,
        )
        if not memory_import or memory_import.get("limits", {}).get("minimum") != 1:
            return fail("memory import limits were not emitted")
        main_export = next(
            (
                item
                for item in artifact["execution"]["exports"]
                if item["name"] == "main"
            ),
            None,
        )
        if main_export is None or main_export.get("signature") != entry_signature:
            return fail("main export signature was not emitted")

        parse_only_artifact = temp_root / "hello.parse-only.ulg.json"
        parse_only = run(
            [
                sys.executable,
                str(script),
                str(wasm_path),
                "--artifact",
                str(parse_only_artifact),
            ]
        )
        if parse_only.returncode != 0:
            return fail("parse-only artifact emission failed\n" + parse_only.stdout)
        if not parse_only_artifact.exists():
            return fail("parse-only artifact was not created")
        parse_only_json = read_artifact(parse_only_artifact)
        validation_error = schema_validation_error(schema, parse_only_json, "parse-only artifact")
        if validation_error:
            return fail(validation_error)

        outputs_json = temp_root / "outputs.json"
        outputs_json.write_text(
            json.dumps(
                [
                    {
                        "id": "acceleration",
                        "kind": "tensor",
                        "dtype": "f32",
                        "shape": [3],
                        "units": "m/s^2",
                    }
                ]
            ),
            encoding="utf-8",
        )
        uncertainty_json = temp_root / "uncertainty.json"
        uncertainty_json.write_text(
            json.dumps(
                {
                    "model": "deterministic",
                    "confidence": 1.0,
                    "notes": "AOT WASM reference path; no stochastic runtime behavior declared.",
                }
            ),
            encoding="utf-8",
        )
        validation_json = temp_root / "validation.json"
        validation_json.write_text(
            json.dumps(
                {
                    "status": "pass",
                    "validationMode": "eshkol-static-closure-smoke",
                    "outputSemantics": {
                        "schema": "eshkol.ulg.closure-output-semantics.v0",
                        "semanticRole": "expected-output-smoke",
                        "semanticScope": "smoke-fixture",
                        "scientificScope": "none",
                        "entryExport": "main",
                        "entryArgs": [0, 0],
                        "expectedEntryResult": 0,
                        "stdout": {
                            "encoding": "utf-8",
                            "expectedText": "1048560\n1048544\n",
                            "sha256": "sha256:675d2e8686b6a85ffaa5751fba535c108d23ba941f1890d0a102619ec2cdf20d",
                            "byteLength": 16,
                        },
                        "scientificValidation": False,
                        "notes": [
                            "Validates deterministic Eshkol hello runtime output only.",
                            "Does not validate magnetar closure physics.",
                        ],
                    },
                }
            ),
            encoding="utf-8",
        )
        metadata_artifact = temp_root / "hello.metadata.ulg.json"
        metadata = run(
            [
                sys.executable,
                str(script),
                str(wasm_path),
                "--artifact",
                str(metadata_artifact),
                "--closure-kind",
                "differentiable-wasm-reference",
                "--inputs-json",
                json.dumps(
                    [
                        {
                            "id": "state",
                            "kind": "tensor",
                            "dtype": "f32",
                            "shape": [3],
                            "units": "m",
                        }
                    ]
                ),
                "--outputs-json",
                str(outputs_json),
                "--validity-json",
                json.dumps({"domain": "finite f32 state vectors", "requiresJit": False}),
                "--validation-json",
                str(validation_json),
                "--uncertainty-json",
                str(uncertainty_json),
                "--derivatives-json",
                json.dumps(
                    [
                        {
                            "of": "acceleration",
                            "withRespectTo": "state",
                            "method": "declared-by-frontend",
                            "order": 1,
                        }
                    ]
                ),
            ]
        )
        if metadata.returncode != 0:
            return fail("metadata artifact emission failed\n" + metadata.stdout)
        metadata_json = read_artifact(metadata_artifact)
        validation_error = schema_validation_error(schema, metadata_json, "metadata artifact")
        if validation_error:
            return fail(validation_error)
        if metadata_json["closureKind"] != "differentiable-wasm-reference":
            return fail("metadata closureKind override was not emitted")
        if metadata_json["inputs"][0]["id"] != "state":
            return fail("metadata inputs were not emitted")
        if metadata_json["outputs"][0]["id"] != "acceleration":
            return fail("metadata outputs were not emitted")
        if metadata_json["validity"]["domain"] != "finite f32 state vectors":
            return fail("metadata validity was not merged")
        if metadata_json["validity"]["requiresJit"] is not False:
            return fail("metadata validity changed the AOT no-JIT contract")
        output_semantics = metadata_json["validation"]["outputSemantics"]
        if output_semantics["schema"] != "eshkol.ulg.closure-output-semantics.v0":
            return fail("metadata validation output semantics schema was not emitted")
        if output_semantics["semanticRole"] != "expected-output-smoke":
            return fail("metadata validation output semantic role was not emitted")
        if output_semantics["semanticScope"] != "smoke-fixture":
            return fail("metadata validation output semantics scope was not emitted")
        if output_semantics["entryArgs"] != [0, 0]:
            return fail("metadata validation entry args were not emitted")
        if output_semantics["expectedEntryResult"] != 0:
            return fail("metadata validation expected entry result was not emitted")
        if output_semantics["stdout"]["byteLength"] != 16:
            return fail("metadata validation stdout byte length was not emitted")
        if output_semantics["stdout"]["sha256"] != "sha256:675d2e8686b6a85ffaa5751fba535c108d23ba941f1890d0a102619ec2cdf20d":
            return fail("metadata validation stdout hash was not emitted")
        if output_semantics["scientificValidation"] is not False:
            return fail("metadata validation scientific scope was overstated")
        if metadata_json["uncertainty"]["model"] != "deterministic":
            return fail("metadata uncertainty was not emitted")
        if metadata_json["derivatives"][0]["order"] != 1:
            return fail("metadata derivative declaration was not emitted")

        unsafe_artifact = temp_root / "hello.unsafe.ulg.json"
        unsafe = run(
            [
                sys.executable,
                str(script),
                str(wasm_path),
                "--artifact",
                str(unsafe_artifact),
                "--validity-json",
                json.dumps({"requiresJit": True}),
            ]
        )
        if unsafe.returncode == 0:
            return fail("helper accepted metadata that requires JIT")

    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
