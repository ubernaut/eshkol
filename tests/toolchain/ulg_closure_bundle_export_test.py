#!/usr/bin/env python3
"""Regression test for scripts/export_ulg_closure_bundle.py."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path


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
    return parser.parse_args(argv)


def read_json(path: Path) -> dict[str, object]:
    return json.loads(path.read_text(encoding="utf-8"))


def schema_validation_error(schema: dict[str, object], artifact: dict[str, object]) -> str | None:
    try:
        from jsonschema import Draft202012Validator
        from jsonschema.exceptions import SchemaError, ValidationError
    except ImportError as exc:
        return f"jsonschema is required to validate bundle artifact: {exc}"

    try:
        Draft202012Validator.check_schema(schema)
        Draft202012Validator(schema).validate(artifact)
    except SchemaError as exc:
        return f"ULG closure artifact schema is invalid: {exc.message}"
    except ValidationError as exc:
        path = ".".join(str(item) for item in exc.path)
        location = f" at {path}" if path else ""
        return f"bundle artifact failed ULG schema validation{location}: {exc.message}"
    return None


def validate_bundle(
    bundle_dir: Path,
    name: str,
    source_type: str,
    created_at: str | None = None,
) -> str | None:
    artifact_path = bundle_dir / f"{name}.ulg.json"
    wasm_path = bundle_dir / f"{name}.wasm"
    schema_path = bundle_dir / "schemas" / "ulg" / "closure_artifact.schema.json"
    host_imports_path = bundle_dir / "eshkol-host-imports.js"
    manifest_path = bundle_dir / "ulg_bundle_manifest.json"

    for path in (artifact_path, wasm_path, schema_path, host_imports_path, manifest_path):
        if not path.exists():
            return f"bundle path missing: {path}"
    if wasm_path.read_bytes()[:4] != b"\x00asm":
        return "staged WASM is missing magic header"

    artifact = read_json(artifact_path)
    schema = read_json(schema_path)
    validation_error = schema_validation_error(schema, artifact)
    if validation_error:
        return validation_error
    if artifact["execution"]["module"]["url"] != f"{name}.wasm":
        return "artifact module URL is not relative to the bundle root"
    if artifact["execution"]["module"]["sha256"] != f"sha256:{sha256_file(wasm_path)}":
        return "artifact module hash does not match staged WASM"
    if artifact["execution"]["serviceWorkerSafe"] is not True:
        return "artifact is not service-worker safe"
    if artifact["validity"]["requiresDynamicCode"] is not False:
        return "artifact unexpectedly requires dynamic code"
    if created_at is not None and artifact["provenance"]["createdAt"] != created_at:
        return "artifact createdAt does not match fixed timestamp"
    output_semantics = artifact.get("validation", {}).get("outputSemantics", {})
    if output_semantics:
        if output_semantics.get("schema") != "eshkol.ulg.closure-output-semantics.v0":
            return "artifact output semantics schema is wrong"
        if output_semantics.get("semanticRole") != "expected-output-smoke":
            return "artifact output semantics role is wrong"
        if output_semantics.get("semanticScope") != "smoke-fixture":
            return "artifact output semantics scope is wrong"
        if output_semantics.get("entryArgs") != [0, 0]:
            return "artifact output semantics entry args are wrong"
        if output_semantics.get("expectedEntryResult") != 0:
            return "artifact output semantics expected entry result is wrong"
        stdout = output_semantics.get("stdout", {})
        if stdout.get("byteLength") != 16:
            return "artifact output semantics stdout byte length is wrong"
        if stdout.get("sha256") != "sha256:675d2e8686b6a85ffaa5751fba535c108d23ba941f1890d0a102619ec2cdf20d":
            return "artifact output semantics stdout hash is wrong"
        if output_semantics.get("scientificValidation") is not False:
            return "artifact output semantics overstates scientific validation"

    manifest = read_json(manifest_path)
    if manifest["schema"] != "eshkol.ulg.closure-bundle.v0":
        return "bundle manifest schema id is wrong"
    if created_at is not None and manifest["createdAt"] != created_at:
        return "bundle manifest createdAt does not match fixed timestamp"
    if manifest["source"]["type"] != source_type:
        return "bundle manifest source type is wrong"
    if manifest["artifact"]["path"] != f"{name}.ulg.json":
        return "bundle manifest artifact path is wrong"
    if manifest["artifact"]["sha256"] != f"sha256:{sha256_file(artifact_path)}":
        return "bundle manifest artifact hash is wrong"
    if manifest["module"]["path"] != f"{name}.wasm":
        return "bundle manifest module path is wrong"
    if manifest["module"]["sha256"] != f"sha256:{sha256_file(wasm_path)}":
        return "bundle manifest module hash is wrong"
    if manifest["schemaSnapshot"]["path"] != "schemas/ulg/closure_artifact.schema.json":
        return "bundle manifest schema path is wrong"
    if manifest["schemaSnapshot"]["sha256"] != f"sha256:{sha256_file(schema_path)}":
        return "bundle manifest schema hash is wrong"
    if manifest["hostImports"]["path"] != "eshkol-host-imports.js":
        return "bundle manifest host imports path is wrong"
    if manifest["hostImports"]["sha256"] != f"sha256:{sha256_file(host_imports_path)}":
        return "bundle manifest host imports hash is wrong"
    if manifest["hostImports"]["domFree"] is not True:
        return "bundle manifest host imports are not marked DOM-free"
    if manifest["hostImports"]["factory"] != "createEshkolHostImportObject":
        return "bundle manifest host import factory is wrong"
    if manifest["manualDeploy"]["preserveRelativeUrls"] is not True:
        return "manual deploy manifest does not require preserved relative URLs"
    copy_files = set(manifest["manualDeploy"]["copyFiles"])
    expected = {
        f"{name}.ulg.json",
        f"{name}.wasm",
        "schemas/ulg/closure_artifact.schema.json",
        "eshkol-host-imports.js",
    }
    if copy_files != expected:
        return "manual deploy copyFiles does not match bundle contents"
    return None


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    repo_root = args.repo_root.resolve()
    helper = repo_root / "scripts" / "export_ulg_closure_bundle.py"
    source = repo_root / "examples" / "hello.esk"
    if not helper.exists():
        return fail(f"bundle helper missing: {helper}")
    if not source.exists():
        return fail(f"hello example missing: {source}")
    if not args.eshkol_run.exists():
        return fail(f"eshkol-run missing: {args.eshkol_run}")

    with tempfile.TemporaryDirectory(prefix="eshkol-ulg-bundle-test-") as tmp:
        temp_root = Path(tmp)
        validation_path = temp_root / "hello-output-semantics.json"
        validation_path.write_text(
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
                    },
                }
            ),
            encoding="utf-8",
        )
        source_bundle = temp_root / "source-bundle"
        source_result = run(
            [
                sys.executable,
                str(helper),
                str(source),
                "--eshkol-run",
                str(args.eshkol_run),
                "--output-dir",
                str(source_bundle),
                "--name",
                "hello",
                "--validation-json",
                str(validation_path),
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if source_result.returncode != 0:
            return fail("source bundle export failed\n" + source_result.stdout)
        validation_error = validate_bundle(source_bundle, "hello", "eshkol-source", FIXED_CREATED_AT)
        if validation_error:
            return fail(validation_error)

        parse_bundle = temp_root / "parse-bundle"
        parse_result = run(
            [
                sys.executable,
                str(helper),
                str(source_bundle / "hello.wasm"),
                "--output-dir",
                str(parse_bundle),
                "--name",
                "hello-parse",
                "--created-at",
                FIXED_CREATED_AT,
            ]
        )
        if parse_result.returncode != 0:
            return fail("parse-only bundle export failed\n" + parse_result.stdout)
        validation_error = validate_bundle(parse_bundle, "hello-parse", "wasm-module", FIXED_CREATED_AT)
        if validation_error:
            return fail(validation_error)

    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
