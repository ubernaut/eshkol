#!/usr/bin/env python3
"""Emit a ULG v0.5 closure artifact for an Eshkol WASM module.

The helper stays on the existing AOT WASM path. For .esk inputs it invokes
`eshkol-run --wasm`; for .wasm inputs it only inspects the module and writes
service-worker-safe JSON that references the module by a relative URL.
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


ABI_VERSION = "0.5"
TOOL_VERSION = "eshkol-ulg-closure-artifact-v0.1"
WASM_KIND_NAMES = {
    0: "function",
    1: "table",
    2: "memory",
    3: "global",
}


class WasmFormatError(ValueError):
    pass


def read_uleb128(data: bytes, offset: int) -> tuple[int, int]:
    value = 0
    shift = 0
    while True:
        if offset >= len(data):
            raise WasmFormatError("unexpected end of WASM data while reading LEB128")
        byte = data[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if (byte & 0x80) == 0:
            return value, offset
        shift += 7
        if shift > 63:
            raise WasmFormatError("WASM LEB128 value is too large")


def read_wasm_string(data: bytes, offset: int) -> tuple[str, int]:
    length, offset = read_uleb128(data, offset)
    end = offset + length
    if end > len(data):
        raise WasmFormatError("unexpected end of WASM data while reading string")
    try:
        return data[offset:end].decode("utf-8"), end
    except UnicodeDecodeError as exc:
        raise WasmFormatError("WASM name is not valid UTF-8") from exc


def skip_import_type(data: bytes, offset: int, kind: int) -> int:
    if kind == 0:
        _, offset = read_uleb128(data, offset)
        return offset
    if kind == 1:
        offset += 1
        flags, offset = read_uleb128(data, offset)
        _, offset = read_uleb128(data, offset)
        if flags & 1:
            _, offset = read_uleb128(data, offset)
        return offset
    if kind == 2:
        flags, offset = read_uleb128(data, offset)
        _, offset = read_uleb128(data, offset)
        if flags & 1:
            _, offset = read_uleb128(data, offset)
        return offset
    if kind == 3:
        return offset + 2
    raise WasmFormatError(f"unknown WASM import kind {kind}")


def parse_wasm_surface(wasm_path: Path) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
    data = wasm_path.read_bytes()
    if data[:4] != b"\x00asm":
        raise WasmFormatError(f"{wasm_path} does not have a WASM magic header")
    if len(data) < 8 or int.from_bytes(data[4:8], "little") != 1:
        raise WasmFormatError(f"{wasm_path} has an unsupported WASM version")

    imports: list[dict[str, object]] = []
    exports: list[dict[str, object]] = []
    offset = 8

    while offset < len(data):
        section_id = data[offset]
        offset += 1
        section_size, offset = read_uleb128(data, offset)
        section_end = offset + section_size
        if section_end > len(data):
            raise WasmFormatError("WASM section extends past end of file")

        if section_id == 2:
            count, offset = read_uleb128(data, offset)
            for _ in range(count):
                module_name, offset = read_wasm_string(data, offset)
                field_name, offset = read_wasm_string(data, offset)
                if offset >= len(data):
                    raise WasmFormatError("unexpected end of WASM import entry")
                kind = data[offset]
                offset += 1
                offset = skip_import_type(data, offset, kind)
                imports.append(
                    {
                        "module": module_name,
                        "name": field_name,
                        "kind": WASM_KIND_NAMES.get(kind, f"kind-{kind}"),
                    }
                )
        elif section_id == 7:
            count, offset = read_uleb128(data, offset)
            for _ in range(count):
                name, offset = read_wasm_string(data, offset)
                if offset >= len(data):
                    raise WasmFormatError("unexpected end of WASM export entry")
                kind = data[offset]
                offset += 1
                index, offset = read_uleb128(data, offset)
                exports.append(
                    {
                        "name": name,
                        "kind": WASM_KIND_NAMES.get(kind, f"kind-{kind}"),
                        "index": index,
                    }
                )

        offset = section_end

    return imports, exports


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def normalize_wasm_output(path: Path) -> Path:
    if path.suffix != ".wasm":
        return path.with_name(path.name + ".wasm")
    return path


def relative_url(path: Path, base_dir: Path) -> str:
    try:
        return Path(os.path.relpath(path.resolve(), base_dir.resolve())).as_posix()
    except OSError:
        return path.name


def display_path(path: Path) -> str:
    try:
        return Path(os.path.relpath(path.resolve(), Path.cwd().resolve())).as_posix()
    except OSError:
        return path.as_posix()


def find_default_eshkol_run(repo_root: Path) -> Path | None:
    candidate = repo_root / "build" / "eshkol-run"
    if candidate.exists():
        return candidate
    found = shutil.which("eshkol-run")
    if found:
        return Path(found)
    return None


def choose_entry_export(exports: list[dict[str, object]]) -> str | None:
    export_names = {str(item["name"]) for item in exports}
    for candidate in ("_eshkol_main", "scheme_main", "main"):
        if candidate in export_names:
            return candidate
    for item in exports:
        if item.get("kind") == "function":
            return str(item["name"])
    return None


def compile_wasm(eshkol_run: Path, source_path: Path, wasm_path: Path) -> list[str]:
    wasm_path.parent.mkdir(parents=True, exist_ok=True)
    command = [
        str(eshkol_run),
        "--wasm",
        str(source_path),
        "-o",
        str(wasm_path),
    ]
    subprocess.run(command, check=True)
    return command


def build_artifact(
    *,
    source_path: Path | None,
    wasm_path: Path,
    artifact_path: Path,
    closure_kind: str,
    closure_id: str | None,
    source_service: str,
    required_exports: list[str],
    compile_command: list[str] | None,
) -> dict[str, object]:
    wasm_hash = sha256_file(wasm_path)
    wasm_size = wasm_path.stat().st_size
    imports, exports = parse_wasm_surface(wasm_path)
    export_names = {str(item["name"]) for item in exports}
    missing_exports = [name for name in required_exports if name not in export_names]
    if missing_exports:
        names = ", ".join(missing_exports)
        raise RuntimeError(f"WASM module is missing required export(s): {names}")

    source_hash = sha256_file(source_path) if source_path else None
    method_material = "|".join(
        [
            ABI_VERSION,
            TOOL_VERSION,
            wasm_hash,
            source_hash or "",
            ",".join(sorted(export_names)),
        ]
    ).encode("utf-8")
    method_hash = hashlib.sha256(method_material).hexdigest()
    resolved_closure_id = closure_id or f"eshkol:{method_hash[:16]}"
    module_url = relative_url(wasm_path, artifact_path.parent)
    entry_export = choose_entry_export(exports)

    return {
        "abiVersion": ABI_VERSION,
        "closureId": resolved_closure_id,
        "sourceService": source_service,
        "closureKind": closure_kind,
        "inputs": [],
        "outputs": [
            {
                "id": "wasm-module",
                "kind": "webassembly-module",
                "contentType": "application/wasm",
                "url": module_url,
                "sha256": f"sha256:{wasm_hash}",
                "byteLength": wasm_size,
            }
        ],
        "execution": {
            "backend": "llvm-wasm",
            "target": "wasm32-unknown-unknown",
            "serviceWorkerSafe": True,
            "instantiate": "WebAssembly.instantiate",
            "entryExport": entry_export,
            "module": {
                "url": module_url,
                "sha256": f"sha256:{wasm_hash}",
                "byteLength": wasm_size,
            },
            "imports": imports,
            "exports": exports,
        },
        "validity": {
            "requiresJit": False,
            "requiresEval": False,
            "requiresDynamicCode": False,
            "requiresNetwork": False,
            "requiresHostImports": bool(imports),
            "requiredExports": required_exports,
            "missingRequiredExports": [],
        },
        "provenance": {
            "sourcePath": display_path(source_path) if source_path else None,
            "wasmPath": module_url,
            "methodHash": f"sha256:{method_hash}",
            "inputHash": f"sha256:{source_hash or wasm_hash}",
            "codeVersion": TOOL_VERSION,
            "createdAt": dt.datetime.now(dt.timezone.utc).isoformat().replace("+00:00", "Z"),
            "compileCommand": compile_command,
            "notes": [
                "Generated from Eshkol AOT WASM output.",
                "No JIT, eval, dynamic import, or network behavior is required by this artifact.",
            ],
        },
    }


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compile or inspect Eshkol WASM and emit a ULG closure artifact JSON file."
    )
    parser.add_argument("input", type=Path, help="Eshkol .esk source or an existing .wasm module")
    parser.add_argument("--artifact", type=Path, required=True, help="Output ULG closure artifact JSON path")
    parser.add_argument("--wasm-output", type=Path, help="WASM output path for .esk inputs")
    parser.add_argument("--eshkol-run", type=Path, help="Path to eshkol-run; defaults to build/eshkol-run or PATH")
    parser.add_argument("--closure-id", help="Override the generated closureId")
    parser.add_argument("--closure-kind", default="wasm-reference", help="ULG closureKind value")
    parser.add_argument("--source-service", default="eshkol", help="ULG sourceService value")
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
    input_path = args.input
    artifact_path = args.artifact
    artifact_path.parent.mkdir(parents=True, exist_ok=True)

    compile_command = None
    if args.no_compile or input_path.suffix == ".wasm":
        source_path = None
        wasm_path = input_path
    else:
        source_path = input_path
        wasm_path = normalize_wasm_output(args.wasm_output or artifact_path.with_suffix(".wasm"))
        eshkol_run = args.eshkol_run or find_default_eshkol_run(repo_root)
        if eshkol_run is None:
            raise RuntimeError("eshkol-run was not found; pass --eshkol-run")
        compile_command = compile_wasm(eshkol_run, source_path, wasm_path)

    if not wasm_path.exists():
        raise RuntimeError(f"WASM module not found: {wasm_path}")

    artifact = build_artifact(
        source_path=source_path,
        wasm_path=wasm_path,
        artifact_path=artifact_path,
        closure_kind=args.closure_kind,
        closure_id=args.closure_id,
        source_service=args.source_service,
        required_exports=args.require_export,
        compile_command=compile_command,
    )
    artifact_path.write_text(json.dumps(artifact, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Wrote ULG closure artifact: {artifact_path}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main(sys.argv[1:]))
    except (OSError, RuntimeError, subprocess.CalledProcessError, WasmFormatError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1)
