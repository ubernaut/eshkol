#!/usr/bin/env python3
"""Stage a static ULG closure bundle for manual deployment.

The bundle contains the emitted ULG closure artifact, its sibling WASM module,
a copy of Eshkol's repo-local ULG schema snapshot, the DOM-free browser host
import factory, and a small manifest with hashes. It is intentionally
local-only: copy the resulting directory with your normal deployment tooling.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


BUNDLE_MANIFEST_SCHEMA = "eshkol.ulg.closure-bundle.v0"
DEFAULT_SCHEMA_RELATIVE_PATH = Path("schemas") / "ulg" / "closure_artifact.schema.json"
DEFAULT_HOST_IMPORTS_RELATIVE_PATH = Path("eshkol-host-imports.js")
SAFE_NAME_RE = re.compile(r"^[A-Za-z0-9_.-]+$")


def fail(message: str) -> int:
    print(f"error: {message}", file=sys.stderr)
    return 1


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def display_path(path: Path) -> str:
    try:
        return Path(os.path.relpath(path.resolve(), Path.cwd().resolve())).as_posix()
    except OSError:
        return path.as_posix()


def utc_now_string() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def normalize_created_at(raw: str | None) -> str:
    if raw is None:
        return utc_now_string()
    value = raw.strip()
    if not value:
        raise RuntimeError("--created-at must not be empty")
    try:
        parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise RuntimeError("--created-at must be an ISO-8601 timestamp") from exc
    if parsed.tzinfo is None:
        raise RuntimeError("--created-at must include a timezone offset or Z")
    return parsed.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def validate_bundle_name(name: str) -> str:
    if not name or not SAFE_NAME_RE.fullmatch(name):
        raise RuntimeError("bundle name must contain only letters, numbers, dots, dashes, or underscores")
    if name in {".", ".."}:
        raise RuntimeError("bundle name must not be . or ..")
    return name


def default_bundle_name(input_path: Path) -> str:
    stem = input_path.stem
    if not stem and input_path.name:
        stem = input_path.name
    return validate_bundle_name(stem or "eshkol-ulg-closure")


def pass_arg(command: list[str], option: str, value: object | None) -> None:
    if value is not None:
        command.extend([option, str(value)])


def pass_repeated(command: list[str], option: str, values: list[str]) -> None:
    for value in values:
        command.extend([option, value])


def build_helper_command(
    *,
    helper_path: Path,
    input_path: Path,
    artifact_path: Path,
    wasm_path: Path,
    args: argparse.Namespace,
    compile_source: bool,
    created_at: str,
) -> list[str]:
    command = [
        sys.executable,
        str(helper_path),
        str(input_path),
        "--artifact",
        str(artifact_path),
    ]
    if compile_source:
        command.extend(["--wasm-output", str(wasm_path)])
        pass_arg(command, "--eshkol-run", args.eshkol_run)
    else:
        command.append("--no-compile")

    pass_arg(command, "--closure-id", args.closure_id)
    pass_arg(command, "--closure-kind", args.closure_kind)
    pass_arg(command, "--source-service", args.source_service)
    pass_arg(command, "--metadata-json", args.metadata_json)
    pass_arg(command, "--inputs-json", args.inputs_json)
    pass_arg(command, "--outputs-json", args.outputs_json)
    pass_arg(command, "--validity-json", args.validity_json)
    pass_arg(command, "--validation-json", args.validation_json)
    pass_arg(command, "--uncertainty-json", args.uncertainty_json)
    pass_arg(command, "--derivatives-json", args.derivatives_json)
    pass_arg(command, "--created-at", created_at)
    pass_repeated(command, "--require-export", args.require_export)
    return command


def copy_schema(schema_path: Path, output_dir: Path) -> Path:
    if not schema_path.exists():
        raise RuntimeError(f"ULG closure schema not found: {schema_path}")
    schema_dest = output_dir / DEFAULT_SCHEMA_RELATIVE_PATH
    schema_dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(schema_path, schema_dest)
    return schema_dest


def copy_host_imports(host_imports_path: Path, output_dir: Path) -> Path:
    if not host_imports_path.exists():
        raise RuntimeError(f"Eshkol host imports JS not found: {host_imports_path}")
    host_imports_dest = output_dir / DEFAULT_HOST_IMPORTS_RELATIVE_PATH
    shutil.copy2(host_imports_path, host_imports_dest)
    return host_imports_dest


def write_bundle_manifest(
    *,
    manifest_path: Path,
    source_input: Path,
    source_type: str,
    artifact_path: Path,
    wasm_path: Path,
    schema_path: Path,
    host_imports_path: Path,
    helper_command: list[str],
    created_at: str,
) -> None:
    artifact_rel = artifact_path.relative_to(manifest_path.parent).as_posix()
    wasm_rel = wasm_path.relative_to(manifest_path.parent).as_posix()
    schema_rel = schema_path.relative_to(manifest_path.parent).as_posix()
    host_imports_rel = host_imports_path.relative_to(manifest_path.parent).as_posix()
    manifest = {
        "schema": BUNDLE_MANIFEST_SCHEMA,
        "createdAt": created_at,
        "source": {
            "path": display_path(source_input),
            "type": source_type,
        },
        "artifact": {
            "path": artifact_rel,
            "sha256": f"sha256:{sha256_file(artifact_path)}",
            "byteLength": artifact_path.stat().st_size,
        },
        "module": {
            "path": wasm_rel,
            "sha256": f"sha256:{sha256_file(wasm_path)}",
            "byteLength": wasm_path.stat().st_size,
        },
        "schemaSnapshot": {
            "path": schema_rel,
            "sha256": f"sha256:{sha256_file(schema_path)}",
            "byteLength": schema_path.stat().st_size,
        },
        "hostImports": {
            "path": host_imports_rel,
            "sha256": f"sha256:{sha256_file(host_imports_path)}",
            "byteLength": host_imports_path.stat().st_size,
            "global": "EshkolHostImports",
            "factory": "createEshkolHostImportObject",
            "domFree": True,
        },
        "manualDeploy": {
            "copyFiles": [artifact_rel, wasm_rel, schema_rel, host_imports_rel],
            "preserveRelativeUrls": True,
            "notes": [
                "Serve or precache the artifact JSON and WASM module from the same directory.",
                "The artifact's execution.module.url is relative to the artifact JSON file.",
                "The host import JS is a DOM-free factory for browser/service-worker instantiation.",
            ],
        },
        "commands": {
            "artifactHelper": helper_command,
        },
    }
    manifest_path.write_text(json.dumps(manifest, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Export a static ULG closure bundle from Eshkol WASM.")
    parser.add_argument("input", type=Path, help="Eshkol .esk source or an existing WASM module")
    parser.add_argument("--output-dir", type=Path, required=True, help="Directory to stage the deployable bundle")
    parser.add_argument("--name", help="Base filename for the staged artifact and WASM module")
    parser.add_argument("--eshkol-run", type=Path, help="Path to eshkol-run for .esk inputs")
    parser.add_argument("--schema", type=Path, help="ULG closure artifact schema to copy into the bundle")
    parser.add_argument("--artifact-helper", type=Path, help="Path to emit_ulg_closure_artifact.py")
    parser.add_argument("--closure-id", help="Override the generated closureId")
    parser.add_argument("--closure-kind", help="ULG closureKind value")
    parser.add_argument("--source-service", default="eshkol", help="ULG sourceService value")
    parser.add_argument("--metadata-json", help="JSON object or JSON file path passed to the artifact helper")
    parser.add_argument("--inputs-json", help="JSON array or JSON file path for top-level inputs")
    parser.add_argument("--outputs-json", help="JSON array or JSON file path for top-level outputs")
    parser.add_argument("--validity-json", help="JSON object or JSON file path merged into validity")
    parser.add_argument("--validation-json", help="JSON object or JSON file path for top-level validation metadata")
    parser.add_argument("--uncertainty-json", help="JSON object or JSON file path for uncertainty")
    parser.add_argument("--derivatives-json", help="JSON array or JSON file path for derivatives")
    parser.add_argument(
        "--created-at",
        help="ISO-8601 creation timestamp for reproducible bundle metadata; defaults to current UTC time",
    )
    parser.add_argument(
        "--require-export",
        action="append",
        default=[],
        help="Require a named WASM export to be present; may be passed multiple times",
    )
    parser.add_argument(
        "--no-compile",
        action="store_true",
        help="Treat input as an existing WASM module even if its extension is not .wasm",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    repo_root = Path(__file__).resolve().parents[1]
    input_path = args.input.resolve()
    if not input_path.exists():
        return fail(f"input not found: {input_path}")

    output_dir = args.output_dir.resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    created_at = normalize_created_at(args.created_at)
    name = validate_bundle_name(args.name) if args.name else default_bundle_name(input_path)
    artifact_path = output_dir / f"{name}.ulg.json"
    wasm_path = output_dir / f"{name}.wasm"
    schema_path = (args.schema or (repo_root / DEFAULT_SCHEMA_RELATIVE_PATH)).resolve()
    host_imports_path = (repo_root / "site" / "static" / "eshkol-host-imports.js").resolve()
    helper_path = (args.artifact_helper or (repo_root / "scripts" / "emit_ulg_closure_artifact.py")).resolve()

    if not helper_path.exists():
        return fail(f"artifact helper not found: {helper_path}")

    compile_source = not args.no_compile and input_path.suffix != ".wasm"
    helper_input = input_path
    source_type = "eshkol-source" if compile_source else "wasm-module"
    if not compile_source:
        if input_path != wasm_path:
            shutil.copy2(input_path, wasm_path)
        helper_input = wasm_path

    schema_dest = copy_schema(schema_path, output_dir)
    host_imports_dest = copy_host_imports(host_imports_path, output_dir)
    helper_command = build_helper_command(
        helper_path=helper_path,
        input_path=helper_input,
        artifact_path=artifact_path,
        wasm_path=wasm_path,
        args=args,
        compile_source=compile_source,
        created_at=created_at,
    )
    subprocess.run(helper_command, check=True)
    if not wasm_path.exists():
        return fail(f"WASM module was not staged: {wasm_path}")
    if not artifact_path.exists():
        return fail(f"ULG closure artifact was not staged: {artifact_path}")

    manifest_path = output_dir / "ulg_bundle_manifest.json"
    write_bundle_manifest(
        manifest_path=manifest_path,
        source_input=input_path,
        source_type=source_type,
        artifact_path=artifact_path,
        wasm_path=wasm_path,
        schema_path=schema_dest,
        host_imports_path=host_imports_dest,
        helper_command=helper_command,
        created_at=created_at,
    )

    print(f"Wrote ULG closure bundle: {output_dir}")
    print(f"  artifact: {artifact_path.name}")
    print(f"  module:   {wasm_path.name}")
    print(f"  schema:   {schema_dest.relative_to(output_dir).as_posix()}")
    print(f"  imports:  {host_imports_dest.relative_to(output_dir).as_posix()}")
    print(f"  manifest: {manifest_path.name}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
