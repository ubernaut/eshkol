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
import shlex
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


ABI_VERSION = "0.5"
TOOL_VERSION = "eshkol-ulg-closure-artifact-v0.3"
WASM_KIND_NAMES = {
    0: "function",
    1: "table",
    2: "memory",
    3: "global",
}
WASM_VALUE_TYPE_NAMES = {
    0x7F: "i32",
    0x7E: "i64",
    0x7D: "f32",
    0x7C: "f64",
    0x7B: "v128",
    0x70: "funcref",
    0x6F: "externref",
}
NO_DYNAMIC_CODE_FLAGS = ("requiresJit", "requiresEval", "requiresDynamicCode")
SUPPORTED_METADATA_FIELDS = {
    "closureKind",
    "inputs",
    "outputs",
    "validity",
    "validation",
    "uncertainty",
    "derivatives",
}
SOURCE_CONTRACT_MARKER = "@define-ulg-closure"
SOURCE_CONTRACT_FORM = "define-ulg-closure"
PRODUCTION_HANDLER_BOUNDARY_SCHEMA = "eshkol.ulg.production-handler-boundary.v0"
PRODUCTION_HANDLER_CONTRACT_SCHEMA = "eshkol.ulg.production-handler-contract.v0"
PRODUCTION_HANDLER_IMPLEMENTATION_SCHEMA = "eshkol.ulg.production-handler-implementation.v0"
PRODUCTION_HANDLER_RUNTIME_EXECUTION_SCHEMA = "eshkol.ulg.production-handler-runtime-execution.v0"
FULL_PHYSICS_VALIDATION_REQUIREMENTS_SCHEMA = "eshkol.ulg.full-physics-validation-requirements.v0"
PRODUCTION_HANDLER_DISPATCH_PREFLIGHT_SCHEMA = "eshkol.ulg.production-handler-dispatch-preflight.v0"
PRODUCTION_HANDLER_DISPATCH_PREFLIGHT_CHECK_SUMMARY_SCHEMA = (
    "eshkol.ulg.production-handler-dispatch-preflight-check-summary.v0"
)
PRODUCTION_CANDIDATE_RUNTIME_PROBE_SCHEMA = "eshkol.ulg.production-candidate-runtime-probe.v0"
PRODUCTION_HANDLER_DISPATCH_SCHEMA = "peercompute.ulg.dispatch-service-handler-context.v0"
PRODUCTION_HOST_IMPORT_CANDIDATE_SCHEMA = "eshkol.ulg.production-host-import-candidate.v0"
SMOKE_RUNTIME_ABI = "wasm32-unknown-unknown:eshkol-host-imports-smoke-v0"
PRODUCTION_RUNTIME_ABI = "wasm32-unknown-unknown:eshkol-host-imports-production-candidate-v0"
PRODUCTION_HOST_IMPORT_CANDIDATE_STATUS = "production-candidate-runtime-imports-implemented"
PRODUCTION_HOST_IMPORT_RUNTIME_SCOPE = "production-candidate-host-imports"
PRODUCTION_HOST_IMPORT_IMPLEMENTATION_STATUS = "production-candidate-runtime-imports-present"
PRODUCTION_CANDIDATE_RUNTIME_PROBE_STATUS = "production-candidate-runtime-smoke-passed"
PRODUCTION_CANDIDATE_RUNTIME_PROBE_EXECUTION_CLAIM = "production-candidate-host-import-runtime-smoke-only"
PRODUCTION_HANDLER_BOUNDARY_STATUS = "production-handler-runtime-smoke-executed"
PRODUCTION_HANDLER_CONTRACT_STATUS = "implemented-runtime-smoke-pending-full-physics"
PRODUCTION_HANDLER_IMPLEMENTATION_STATUS = "implemented-production-candidate-runtime-smoke"
PRODUCTION_HANDLER_IMPLEMENTATION_SCOPE = "deterministic-magnetar-tensor-abi-smoke"
PRODUCTION_HANDLER_RUNTIME_EXECUTION_STATUS = "production-handler-runtime-smoke-executed"
FULL_PHYSICS_VALIDATION_REQUIREMENTS_STATUS = "declared-not-run"
FULL_PHYSICS_VALIDATION_SCOPE = "magnetar-production-handler-full-physics"
FULL_PHYSICS_REQUIRED_VALIDATION_SCHEMA = "peercompute.multiscale.scenario-scientific-runtime-validation.v0"
FULL_PHYSICS_REQUIRED_VALIDATION_SCOPE = "magnetar-scientific-runtime-reference-validation"
FULL_PHYSICS_REQUIREMENTS_PRODUCER_SCHEMA = "peercompute.multiscale.scenario-runtime-evidence-manifest.v0"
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
PRODUCTION_HANDLER_ALLOWED_EXECUTION_CLAIMS = [
    "deterministic-tensor-runtime-smoke-only",
    PRODUCTION_CANDIDATE_RUNTIME_PROBE_EXECUTION_CLAIM,
]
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
PRODUCTION_DISPATCH_PREFLIGHT_REJECTED_RUNTIME_SCOPES = [
    "deterministic-runtime-smoke-stubs",
]
SOURCE_CONTRACT_REQUIRED_FIELDS = {
    "schema",
    "closureKind",
    "entryExport",
    "tensorRuntimeContract",
    "scientificValidation",
    "fullPhysicsValidation",
}
SOURCE_CONTRACT_SUPPORTED_FIELDS = SOURCE_CONTRACT_REQUIRED_FIELDS | {
    "closureId",
    "metadataPath",
}


class WasmFormatError(ValueError):
    pass


class SourceContractFormError(RuntimeError):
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


def wasm_value_type_name(raw_type: int) -> str:
    return WASM_VALUE_TYPE_NAMES.get(raw_type, f"type-0x{raw_type:02x}")


def parse_limits(data: bytes, offset: int) -> tuple[dict[str, object], int]:
    flags, offset = read_uleb128(data, offset)
    minimum, offset = read_uleb128(data, offset)
    limits: dict[str, object] = {
        "minimum": minimum,
        "hasMaximum": bool(flags & 1),
    }
    if flags & 1:
        maximum, offset = read_uleb128(data, offset)
        limits["maximum"] = maximum
    return limits, offset


def parse_type_section(data: bytes, offset: int) -> tuple[list[dict[str, object]], int]:
    count, offset = read_uleb128(data, offset)
    types: list[dict[str, object]] = []
    for _ in range(count):
        form = data[offset]
        offset += 1
        if form != 0x60:
            raise WasmFormatError(f"unsupported WASM function type form 0x{form:02x}")
        param_count, offset = read_uleb128(data, offset)
        parameters = []
        for _ in range(param_count):
            parameters.append(wasm_value_type_name(data[offset]))
            offset += 1
        result_count, offset = read_uleb128(data, offset)
        results = []
        for _ in range(result_count):
            results.append(wasm_value_type_name(data[offset]))
            offset += 1
        types.append({"parameters": parameters, "results": results})
    return types, offset


def signature_for_type(types: list[dict[str, object]], type_index: int) -> dict[str, object] | None:
    if type_index < 0 or type_index >= len(types):
        return None
    return dict(types[type_index])


def parse_import_type(
    data: bytes,
    offset: int,
    kind: int,
    types: list[dict[str, object]],
) -> tuple[dict[str, object], int]:
    if kind == 0:
        type_index, offset = read_uleb128(data, offset)
        metadata: dict[str, object] = {"typeIndex": type_index}
        signature = signature_for_type(types, type_index)
        if signature is not None:
            metadata["signature"] = signature
        return metadata, offset
    if kind == 1:
        element_type = wasm_value_type_name(data[offset])
        offset += 1
        limits, offset = parse_limits(data, offset)
        return {"elementType": element_type, "limits": limits}, offset
    if kind == 2:
        limits, offset = parse_limits(data, offset)
        return {"limits": limits}, offset
    if kind == 3:
        value_type = wasm_value_type_name(data[offset])
        offset += 1
        mutable = data[offset] == 1
        offset += 1
        return {"valueType": value_type, "mutable": mutable}, offset
    raise WasmFormatError(f"unknown WASM import kind {kind}")


def parse_wasm_surface(wasm_path: Path) -> tuple[list[dict[str, object]], list[dict[str, object]], dict[str, object]]:
    data = wasm_path.read_bytes()
    if data[:4] != b"\x00asm":
        raise WasmFormatError(f"{wasm_path} does not have a WASM magic header")
    if len(data) < 8 or int.from_bytes(data[4:8], "little") != 1:
        raise WasmFormatError(f"{wasm_path} has an unsupported WASM version")

    types: list[dict[str, object]] = []
    imports: list[dict[str, object]] = []
    exports: list[dict[str, object]] = []
    function_type_indices: dict[int, int] = {}
    function_index = 0
    start_function_index: int | None = None
    offset = 8

    while offset < len(data):
        section_id = data[offset]
        offset += 1
        section_size, offset = read_uleb128(data, offset)
        section_end = offset + section_size
        if section_end > len(data):
            raise WasmFormatError("WASM section extends past end of file")

        if section_id == 1:
            types, offset = parse_type_section(data, offset)
        elif section_id == 2:
            count, offset = read_uleb128(data, offset)
            for _ in range(count):
                module_name, offset = read_wasm_string(data, offset)
                field_name, offset = read_wasm_string(data, offset)
                if offset >= len(data):
                    raise WasmFormatError("unexpected end of WASM import entry")
                kind = data[offset]
                offset += 1
                type_metadata, offset = parse_import_type(data, offset, kind, types)
                import_entry: dict[str, object] = {
                    "module": module_name,
                    "name": field_name,
                    "kind": WASM_KIND_NAMES.get(kind, f"kind-{kind}"),
                }
                import_entry.update(type_metadata)
                if kind == 0:
                    function_type_indices[function_index] = int(type_metadata["typeIndex"])
                    import_entry["functionIndex"] = function_index
                    function_index += 1
                imports.append(import_entry)
        elif section_id == 3:
            count, offset = read_uleb128(data, offset)
            for _ in range(count):
                type_index, offset = read_uleb128(data, offset)
                function_type_indices[function_index] = type_index
                function_index += 1
        elif section_id == 7:
            count, offset = read_uleb128(data, offset)
            for _ in range(count):
                name, offset = read_wasm_string(data, offset)
                if offset >= len(data):
                    raise WasmFormatError("unexpected end of WASM export entry")
                kind = data[offset]
                offset += 1
                index, offset = read_uleb128(data, offset)
                export_entry: dict[str, object] = {
                    "name": name,
                    "kind": WASM_KIND_NAMES.get(kind, f"kind-{kind}"),
                    "index": index,
                }
                if kind == 0 and index in function_type_indices:
                    type_index = function_type_indices[index]
                    export_entry["typeIndex"] = type_index
                    signature = signature_for_type(types, type_index)
                    if signature is not None:
                        export_entry["signature"] = signature
                exports.append(export_entry)
        elif section_id == 8:
            start_function_index, offset = read_uleb128(data, offset)

        offset = section_end

    metadata: dict[str, object] = {
        "types": types,
        "functionCount": function_index,
        "hasStartSection": start_function_index is not None,
        "startFunctionIndex": start_function_index,
    }
    return imports, exports, metadata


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


def parse_source_contract_bool(value: object, field_name: str, line_number: int, label: str) -> bool:
    if isinstance(value, bool):
        return value
    normalized = str(value).strip().lower()
    if normalized in ("true", "#t"):
        return True
    if normalized in ("false", "#f"):
        return False
    raise RuntimeError(f"{label} {field_name} on line {line_number} must be true or false")


def normalize_source_contract_key(raw_key: object) -> str:
    key = str(raw_key)
    if key.startswith("#:"):
        key = key[2:]
    elif key.startswith(":"):
        key = key[1:]
    return key


def normalize_source_contract(
    parsed: dict[str, object],
    *,
    line_number: int,
    label: str,
    source_path: Path,
) -> dict[str, object]:
    missing = sorted(SOURCE_CONTRACT_REQUIRED_FIELDS - set(parsed))
    if missing:
        names = ", ".join(missing)
        raise RuntimeError(f"{label} on line {line_number} is missing: {names}")
    parsed["scientificValidation"] = parse_source_contract_bool(
        parsed["scientificValidation"],
        "scientificValidation",
        line_number,
        label,
    )
    parsed["fullPhysicsValidation"] = parse_source_contract_bool(
        parsed["fullPhysicsValidation"],
        "fullPhysicsValidation",
        line_number,
        label,
    )
    if parsed["scientificValidation"] is not False or parsed["fullPhysicsValidation"] is not False:
        raise RuntimeError(f"{label} on line {line_number} overstates validation")
    metadata_path = parsed.get("metadataPath")
    if metadata_path is not None:
        metadata_relative_path = Path(str(metadata_path))
        if metadata_relative_path.is_absolute() or ".." in metadata_relative_path.parts:
            raise RuntimeError(f"{label} metadataPath on line {line_number} must be source-relative")
        if not (source_path.parent / metadata_relative_path).exists():
            raise RuntimeError(
                f"{label} metadataPath on line {line_number} does not exist: "
                f"{metadata_relative_path.as_posix()}"
            )
        parsed["metadataPath"] = metadata_relative_path.as_posix()
    return parsed


def parse_source_contract_marker(line: str, line_number: int, source_path: Path) -> dict[str, object]:
    raw_fields = line.split(SOURCE_CONTRACT_MARKER, 1)[1].strip()
    parsed: dict[str, object] = {"line": line_number}
    for token in shlex.split(raw_fields):
        if "=" not in token:
            raise RuntimeError(f"{SOURCE_CONTRACT_MARKER} token on line {line_number} must be key=value")
        raw_key, value = token.split("=", 1)
        key = normalize_source_contract_key(raw_key)
        if key not in SOURCE_CONTRACT_SUPPORTED_FIELDS:
            raise RuntimeError(f"{SOURCE_CONTRACT_MARKER} has unsupported field {key!r} on line {line_number}")
        parsed[key] = value
    return normalize_source_contract(
        parsed,
        line_number=line_number,
        label=SOURCE_CONTRACT_MARKER,
        source_path=source_path,
    )


def tokenize_source_contract_forms(source_text: str) -> list[tuple[str, object, int]]:
    tokens: list[tuple[str, object, int]] = []
    index = 0
    line_number = 1
    while index < len(source_text):
        char = source_text[index]
        if char == "\n":
            line_number += 1
            index += 1
            continue
        if char.isspace():
            index += 1
            continue
        if source_text.startswith("#|", index):
            depth = 1
            index += 2
            while index < len(source_text) and depth > 0:
                if source_text.startswith("#|", index):
                    depth += 1
                    index += 2
                    continue
                if source_text.startswith("|#", index):
                    depth -= 1
                    index += 2
                    continue
                if source_text[index] == "\n":
                    line_number += 1
                index += 1
            if depth > 0:
                raise SourceContractFormError(f"{SOURCE_CONTRACT_FORM} block comment is unterminated")
            continue
        if char == ";":
            while index < len(source_text) and source_text[index] != "\n":
                index += 1
            continue
        if char in "()":
            tokens.append((char, char, line_number))
            index += 1
            continue
        if char == '"':
            token_line = line_number
            index += 1
            value_parts: list[str] = []
            while index < len(source_text):
                char = source_text[index]
                if char == "\n":
                    line_number += 1
                if char == '"':
                    index += 1
                    break
                if char == "\\" and index + 1 < len(source_text):
                    escaped = source_text[index + 1]
                    value_parts.append({"n": "\n", "t": "\t", "r": "\r"}.get(escaped, escaped))
                    index += 2
                    continue
                value_parts.append(char)
                index += 1
            else:
                raise SourceContractFormError(f"{SOURCE_CONTRACT_FORM} string on line {token_line} is unterminated")
            tokens.append(("string", "".join(value_parts), token_line))
            continue

        token_line = line_number
        start = index
        while index < len(source_text):
            char = source_text[index]
            if char.isspace() or char in "();":
                break
            index += 1
        tokens.append(("symbol", source_text[start:index], token_line))
    return tokens


def parse_source_contract_expr(
    tokens: list[tuple[str, object, int]],
    index: int,
) -> tuple[object, int]:
    if index >= len(tokens):
        raise SourceContractFormError("unexpected end of source while parsing source contracts")
    token_type, token_value, line_number = tokens[index]
    if token_type != "(":
        return {"kind": token_type, "value": token_value, "line": line_number}, index + 1

    items: list[object] = []
    index += 1
    while index < len(tokens):
        token_type = tokens[index][0]
        if token_type == ")":
            return {"kind": "list", "items": items, "line": line_number}, index + 1
        item, index = parse_source_contract_expr(tokens, index)
        items.append(item)
    raise SourceContractFormError(f"{SOURCE_CONTRACT_FORM} form on line {line_number} is missing ')'")


def atom_value(node: object) -> object:
    if not isinstance(node, dict) or node.get("kind") == "list":
        raise SourceContractFormError(f"{SOURCE_CONTRACT_FORM} fields must use atom values")
    value = node.get("value")
    if node.get("kind") == "symbol":
        if value == "#t":
            return True
        if value == "#f":
            return False
    return value


def parse_source_contract_form(
    form: dict[str, object],
    *,
    source_path: Path,
) -> dict[str, object]:
    line_number = int(form["line"])
    items = form.get("items")
    if not isinstance(items, list) or len(items) < 2:
        raise RuntimeError(f"{SOURCE_CONTRACT_FORM} on line {line_number} must declare fields")
    parsed: dict[str, object] = {"line": line_number}
    field_items = items[1:]

    if all(isinstance(item, dict) and item.get("kind") == "list" for item in field_items):
        for item in field_items:
            pair = item.get("items") if isinstance(item, dict) else None
            if not isinstance(pair, list) or len(pair) != 2:
                raise RuntimeError(f"{SOURCE_CONTRACT_FORM} field on line {line_number} must be a two-item form")
            key = normalize_source_contract_key(atom_value(pair[0]))
            if key not in SOURCE_CONTRACT_SUPPORTED_FIELDS:
                raise RuntimeError(f"{SOURCE_CONTRACT_FORM} has unsupported field {key!r} on line {line_number}")
            if key in parsed:
                raise RuntimeError(f"{SOURCE_CONTRACT_FORM} repeats field {key!r} on line {line_number}")
            parsed[key] = atom_value(pair[1])
    else:
        if len(field_items) % 2 != 0:
            raise RuntimeError(f"{SOURCE_CONTRACT_FORM} on line {line_number} must use key/value field pairs")
        for key_node, value_node in zip(field_items[::2], field_items[1::2]):
            key = normalize_source_contract_key(atom_value(key_node))
            if key not in SOURCE_CONTRACT_SUPPORTED_FIELDS:
                raise RuntimeError(f"{SOURCE_CONTRACT_FORM} has unsupported field {key!r} on line {line_number}")
            if key in parsed:
                raise RuntimeError(f"{SOURCE_CONTRACT_FORM} repeats field {key!r} on line {line_number}")
            parsed[key] = atom_value(value_node)

    return normalize_source_contract(
        parsed,
        line_number=line_number,
        label=SOURCE_CONTRACT_FORM,
        source_path=source_path,
    )


def parse_ulg_source_contract_forms(source_text: str, source_path: Path) -> list[dict[str, object]]:
    tokens = tokenize_source_contract_forms(source_text)
    contracts: list[dict[str, object]] = []
    index = 0
    while index < len(tokens):
        form, index = parse_source_contract_expr(tokens, index)
        if not isinstance(form, dict) or form.get("kind") != "list":
            continue
        items = form.get("items")
        if not isinstance(items, list) or not items:
            continue
        head = items[0]
        if isinstance(head, dict) and head.get("kind") == "symbol" and head.get("value") == SOURCE_CONTRACT_FORM:
            contracts.append(parse_source_contract_form(form, source_path=source_path))
    return contracts


def parse_ulg_source_contracts(source_path: Path | None) -> list[dict[str, object]]:
    if source_path is None or source_path.suffix == ".wasm":
        return []
    contracts: list[dict[str, object]] = []
    source_text = source_path.read_text(encoding="utf-8")
    for line_number, line in enumerate(source_text.splitlines(), start=1):
        stripped = line.strip()
        if not stripped.startswith(";;") or SOURCE_CONTRACT_MARKER not in stripped:
            continue
        contracts.append(parse_source_contract_marker(stripped, line_number, source_path))
    contracts.extend(parse_ulg_source_contract_forms(source_text, source_path))
    return contracts


def get_nested_mapping(source: dict[str, object], path: tuple[str, ...]) -> dict[str, object]:
    current: object = source
    for key in path:
        if not isinstance(current, dict):
            return {}
        current = current.get(key)
    return current if isinstance(current, dict) else {}


def require_source_contract_value(
    contract: dict[str, object],
    field_name: str,
    expected: object,
    label: str,
) -> None:
    if contract.get(field_name) != expected:
        line_number = contract.get("line", "?")
        raise RuntimeError(
            f"{SOURCE_CONTRACT_MARKER} on line {line_number} declares {field_name}="
            f"{contract.get(field_name)!r}, but {label} is {expected!r}"
        )


def require_production_handler_boundary_value(
    boundary: dict[str, object],
    field_name: str,
    expected: object,
) -> None:
    if boundary.get(field_name) != expected:
        raise RuntimeError(
            f"productionHandlerBoundary.{field_name} must be {expected!r}; "
            f"got {boundary.get(field_name)!r}"
        )


def require_contract_value(
    source: dict[str, object],
    path: str,
    expected: object,
) -> None:
    key = path.rsplit(".", 1)[-1]
    if source.get(key) != expected:
        raise RuntimeError(f"{path} must be {expected!r}; got {source.get(key)!r}")


def require_contract_int(source: dict[str, object], path: str) -> int:
    key = path.rsplit(".", 1)[-1]
    value = source.get(key)
    if not isinstance(value, int) or isinstance(value, bool):
        raise RuntimeError(f"{path} must be an integer")
    return value


def compute_compact_contract_hash(contract: dict[str, object]) -> str:
    canonical = json.loads(json.dumps(contract))
    canonical.pop("contractHash", None)
    payload = json.dumps(canonical, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return f"sha256:{hashlib.sha256(payload).hexdigest()}"


def validate_entry_export_offset_probe(binding: dict[str, object], execution: dict[str, object]) -> None:
    probe = get_nested_mapping(binding, ("entryExportOffsetProbe",))
    if not probe:
        return

    require_contract_value(
        probe,
        "linearMemoryBinding.entryExportOffsetProbe.schema",
        "eshkol.ulg.tensor-entry-export-offset-probe.v0",
    )
    require_contract_value(probe, "linearMemoryBinding.entryExportOffsetProbe.status", "runtime-smoke-passed")
    require_contract_value(
        probe,
        "linearMemoryBinding.entryExportOffsetProbe.runtimeScope",
        "deterministic-host-runtime-smoke-stubs",
    )
    require_contract_value(probe, "linearMemoryBinding.entryExportOffsetProbe.entryExport", execution.get("entryExport"))
    require_contract_value(probe, "linearMemoryBinding.entryExportOffsetProbe.entryExportConsumesOffsets", True)
    require_contract_value(probe, "linearMemoryBinding.entryExportOffsetProbe.scientificValidation", False)
    require_contract_value(probe, "linearMemoryBinding.entryExportOffsetProbe.fullPhysicsValidation", False)
    require_contract_value(
        probe,
        "linearMemoryBinding.entryExportOffsetProbe.observedStdoutInvariantAcrossArgs",
        False,
    )
    require_contract_value(
        probe,
        "linearMemoryBinding.entryExportOffsetProbe.changedBytesInDeclaredTensorRange",
        64,
    )
    require_contract_value(
        probe,
        "linearMemoryBinding.entryExportOffsetProbe.outputTensorsProducedByEntryExport",
        True,
    )
    require_contract_value(
        probe,
        "linearMemoryBinding.entryExportOffsetProbe.blocker",
        "none-for-deterministic-runtime-smoke-production-physics-unvalidated",
    )

    signature = get_nested_mapping(probe, ("entrySignature",))
    require_contract_value(signature, "linearMemoryBinding.entryExportOffsetProbe.entrySignature.parameters", ["i32", "i32"])
    require_contract_value(signature, "linearMemoryBinding.entryExportOffsetProbe.entrySignature.results", ["i32"])
    execution_signature = execution.get("entrySignature")
    if isinstance(execution_signature, dict) and (
        signature.get("parameters") != execution_signature.get("parameters")
        or signature.get("results") != execution_signature.get("results")
    ):
        raise RuntimeError(
            "linearMemoryBinding.entryExportOffsetProbe.entrySignature must match "
            "artifact execution.entrySignature"
        )

    host_options = get_nested_mapping(probe, ("hostImportOptions",))
    require_contract_value(
        host_options,
        "linearMemoryBinding.entryExportOffsetProbe.hostImportOptions.factory",
        "createEshkolHostImportObject",
    )
    require_contract_value(
        host_options,
        "linearMemoryBinding.entryExportOffsetProbe.hostImportOptions.runtimeSmokeStubs",
        True,
    )
    require_contract_value(
        host_options,
        "linearMemoryBinding.entryExportOffsetProbe.hostImportOptions.stubScope",
        "deterministic-f64-linear-memory-smoke",
    )
    require_contract_value(
        host_options,
        "linearMemoryBinding.entryExportOffsetProbe.hostImportOptions.f64TensorMemoryImports",
        True,
    )

    attempted_args = probe.get("attemptedEntryArgs")
    expected_attempts = [
        ("declared-input-byte-offsets", [131072, 131136]),
    ]
    if not isinstance(attempted_args, list) or len(attempted_args) != len(expected_attempts):
        raise RuntimeError("linearMemoryBinding.entryExportOffsetProbe.attemptedEntryArgs must name the declared-offset smoke call")
    for attempt, (label, values) in zip(attempted_args, expected_attempts):
        if not isinstance(attempt, dict):
            raise RuntimeError("linearMemoryBinding.entryExportOffsetProbe.attemptedEntryArgs entries must be objects")
        require_contract_value(attempt, "linearMemoryBinding.entryExportOffsetProbe.attemptedEntryArgs.label", label)
        require_contract_value(attempt, "linearMemoryBinding.entryExportOffsetProbe.attemptedEntryArgs.args", values)
        require_contract_value(
            attempt,
            "linearMemoryBinding.entryExportOffsetProbe.attemptedEntryArgs.expectedEntryResult",
            0,
        )


def validate_linear_memory_binding(contract: dict[str, object], execution: dict[str, object]) -> None:
    binding = get_nested_mapping(contract, ("linearMemoryBinding",))
    if not binding:
        return

    require_contract_value(binding, "linearMemoryBinding.schema", "eshkol.ulg.tensor-linear-memory-binding.v0")
    require_contract_value(binding, "linearMemoryBinding.status", "entry-export-runtime-smoke-passed")
    require_contract_value(binding, "linearMemoryBinding.runtimeStatus", "deterministic-host-runtime-smoke-executed")
    require_contract_value(binding, "linearMemoryBinding.executionClaim", "deterministic-tensor-runtime-smoke-only")
    require_contract_value(binding, "linearMemoryBinding.entryExportConsumesOffsets", True)
    require_contract_value(binding, "linearMemoryBinding.elementType", "f64")
    require_contract_value(binding, "linearMemoryBinding.elementByteLength", 8)
    require_contract_value(binding, "linearMemoryBinding.scientificValidation", False)
    require_contract_value(binding, "linearMemoryBinding.fullPhysicsValidation", False)
    require_contract_value(binding, "linearMemoryBinding.fullFidelityMagnetarSimulation", False)

    memory_import = get_nested_mapping(binding, ("memoryImport",))
    require_contract_value(memory_import, "linearMemoryBinding.memoryImport.module", "env")
    require_contract_value(memory_import, "linearMemoryBinding.memoryImport.name", "__linear_memory")
    require_contract_value(memory_import, "linearMemoryBinding.memoryImport.byteOrder", "little-endian")
    page_size = require_contract_int(memory_import, "linearMemoryBinding.memoryImport.pageSizeBytes")
    minimum_pages = require_contract_int(memory_import, "linearMemoryBinding.memoryImport.minimumPages")
    base_offset = require_contract_int(memory_import, "linearMemoryBinding.memoryImport.baseOffset")
    total_byte_length = require_contract_int(memory_import, "linearMemoryBinding.memoryImport.totalByteLength")
    alignment_bytes = require_contract_int(binding, "linearMemoryBinding.alignmentBytes")
    element_byte_length = require_contract_int(binding, "linearMemoryBinding.elementByteLength")
    if base_offset < 0 or total_byte_length <= 0:
        raise RuntimeError("linearMemoryBinding memory range must be positive")
    if base_offset + total_byte_length > page_size * minimum_pages:
        raise RuntimeError("linearMemoryBinding range exceeds declared minimum memory pages")

    tensors = binding.get("tensors")
    if not isinstance(tensors, list) or not tensors:
        raise RuntimeError("linearMemoryBinding.tensors must be a non-empty array")
    tensor_descriptors = get_nested_mapping(contract, ("tensorDescriptors",))
    expected_ids = list(contract.get("inputTensorIds", [])) + list(contract.get("outputTensorIds", []))
    if [tensor.get("id") for tensor in tensors if isinstance(tensor, dict)] != expected_ids:
        raise RuntimeError("linearMemoryBinding.tensors must follow contract input/output tensor order")

    ranges: list[tuple[int, int, str]] = []
    max_end = base_offset
    for tensor in tensors:
        if not isinstance(tensor, dict):
            raise RuntimeError("linearMemoryBinding tensor entries must be objects")
        tensor_id = str(tensor.get("id"))
        descriptor = get_nested_mapping(tensor_descriptors, (tensor_id,))
        if not descriptor:
            raise RuntimeError(f"linearMemoryBinding tensor {tensor_id!r} lacks a tensorDescriptor")
        require_contract_value(tensor, f"linearMemoryBinding.tensors.{tensor_id}.dtype", "f64")
        require_contract_value(tensor, f"linearMemoryBinding.tensors.{tensor_id}.layout", "dense-row-major")
        require_contract_value(tensor, f"linearMemoryBinding.tensors.{tensor_id}.direction", descriptor.get("direction"))
        require_contract_value(tensor, f"linearMemoryBinding.tensors.{tensor_id}.shape", descriptor.get("shape"))
        require_contract_value(tensor, f"linearMemoryBinding.tensors.{tensor_id}.byteLength", descriptor.get("byteLength"))
        require_contract_value(
            tensor,
            f"linearMemoryBinding.tensors.{tensor_id}.elementCount",
            descriptor.get("componentCount"),
        )
        require_contract_value(tensor, f"linearMemoryBinding.tensors.{tensor_id}.consumedByEntryExport", True)
        byte_offset = require_contract_int(tensor, f"linearMemoryBinding.tensors.{tensor_id}.byteOffset")
        byte_length = require_contract_int(tensor, f"linearMemoryBinding.tensors.{tensor_id}.byteLength")
        element_offset = require_contract_int(tensor, f"linearMemoryBinding.tensors.{tensor_id}.elementOffset")
        element_count = require_contract_int(tensor, f"linearMemoryBinding.tensors.{tensor_id}.elementCount")
        if byte_offset % alignment_bytes != 0:
            raise RuntimeError(f"linearMemoryBinding tensor {tensor_id!r} byteOffset is not aligned")
        if byte_offset // element_byte_length != element_offset:
            raise RuntimeError(f"linearMemoryBinding tensor {tensor_id!r} elementOffset is inconsistent")
        if byte_length != element_count * element_byte_length:
            raise RuntimeError(f"linearMemoryBinding tensor {tensor_id!r} byteLength is inconsistent")
        end = byte_offset + byte_length
        if byte_offset < base_offset or end > base_offset + total_byte_length:
            raise RuntimeError(f"linearMemoryBinding tensor {tensor_id!r} is outside the declared memory range")
        ranges.append((byte_offset, end, tensor_id))
        max_end = max(max_end, end)

    for previous, current in zip(sorted(ranges), sorted(ranges)[1:]):
        if previous[1] > current[0]:
            raise RuntimeError(f"linearMemoryBinding tensor {previous[2]!r} overlaps {current[2]!r}")
    if max_end - base_offset != total_byte_length:
        raise RuntimeError("linearMemoryBinding.memoryImport.totalByteLength does not cover tensor ranges exactly")

    smoke_binding = get_nested_mapping(binding, ("smokeBinding",))
    require_contract_value(smoke_binding, "linearMemoryBinding.smokeBinding.status", "entry-export-runtime-smoke-passed")
    require_contract_value(smoke_binding, "linearMemoryBinding.smokeBinding.outputInitialization", "entry-export-produced")
    require_contract_value(smoke_binding, "linearMemoryBinding.smokeBinding.entryExportConsumesOffsets", True)
    require_contract_value(smoke_binding, "linearMemoryBinding.smokeBinding.scientificValidation", False)
    validate_entry_export_offset_probe(binding, execution)


def validate_closure_tensor_runtime_contract(artifact: dict[str, object]) -> None:
    descriptor_binding = get_nested_mapping(
        artifact,
        ("validation", "closureDescriptor", "descriptorBinding"),
    )
    contract = get_nested_mapping(descriptor_binding, ("closureTensorRuntimeContract",))
    if not contract:
        return

    require_contract_value(contract, "closureTensorRuntimeContract.runtimeStatus", "deterministic-runtime-smoke-executed")
    require_contract_value(contract, "closureTensorRuntimeContract.scientificValidation", False)
    require_contract_value(contract, "closureTensorRuntimeContract.fullPhysicsValidation", False)
    execution = get_nested_mapping(artifact, ("execution",))
    validate_linear_memory_binding(contract, execution)

    if "contractHash" in contract:
        expected_hash = compute_compact_contract_hash(contract)
        if contract.get("contractHash") != expected_hash:
            raise RuntimeError(
                "closureTensorRuntimeContract.contractHash must match "
                f"canonical-json-without-contractHash; expected {expected_hash}"
            )


def validate_production_handler_boundary(artifact: dict[str, object]) -> None:
    descriptor_binding = get_nested_mapping(
        artifact,
        ("validation", "closureDescriptor", "descriptorBinding"),
    )
    boundary = get_nested_mapping(descriptor_binding, ("productionHandlerBoundary",))
    if not boundary:
        return

    execution = get_nested_mapping(artifact, ("execution",))
    validity = get_nested_mapping(artifact, ("validity",))
    runtime_contract = get_nested_mapping(descriptor_binding, ("closureTensorRuntimeContract",))

    require_production_handler_boundary_value(boundary, "schema", PRODUCTION_HANDLER_BOUNDARY_SCHEMA)
    require_production_handler_boundary_value(boundary, "dispatchSchema", PRODUCTION_HANDLER_DISPATCH_SCHEMA)
    require_production_handler_boundary_value(boundary, "status", PRODUCTION_HANDLER_BOUNDARY_STATUS)
    require_production_handler_boundary_value(boundary, "handlerReady", True)
    require_production_handler_boundary_value(boundary, "runtimeExecution", True)
    require_production_handler_boundary_value(boundary, "derivativeStatus", "declared-not-computed")
    require_production_handler_boundary_value(boundary, "scientificValidation", False)
    require_production_handler_boundary_value(boundary, "fullPhysicsValidation", False)
    require_production_handler_boundary_value(boundary, "fullFidelityMagnetarSimulation", False)
    require_production_handler_boundary_value(boundary, "entryExport", execution.get("entryExport"))
    require_production_handler_boundary_value(boundary, "runtimeAbi", runtime_contract.get("runtimeAbi"))
    require_production_handler_boundary_value(
        boundary,
        "tensorMemoryModel",
        runtime_contract.get("tensorMemoryModel"),
    )
    require_production_handler_boundary_value(
        boundary,
        "inputTensorIds",
        runtime_contract.get("inputTensorIds"),
    )
    require_production_handler_boundary_value(
        boundary,
        "outputTensorIds",
        runtime_contract.get("outputTensorIds"),
    )
    handler_contract = get_nested_mapping(boundary, ("productionHandlerContract",))
    require_contract_value(
        handler_contract,
        "productionHandlerBoundary.productionHandlerContract.schema",
        PRODUCTION_HANDLER_CONTRACT_SCHEMA,
    )
    require_contract_value(
        handler_contract,
        "productionHandlerBoundary.productionHandlerContract.status",
        PRODUCTION_HANDLER_CONTRACT_STATUS,
    )
    require_contract_value(
        handler_contract,
        "productionHandlerBoundary.productionHandlerContract.handlerId",
        boundary.get("handlerId"),
    )
    require_contract_value(
        handler_contract,
        "productionHandlerBoundary.productionHandlerContract.dispatchSchema",
        boundary.get("dispatchSchema"),
    )
    require_contract_value(
        handler_contract,
        "productionHandlerBoundary.productionHandlerContract.entryExport",
        boundary.get("entryExport"),
    )
    require_contract_value(
        handler_contract,
        "productionHandlerBoundary.productionHandlerContract.runtimeAbi",
        boundary.get("runtimeAbi"),
    )
    require_contract_value(
        handler_contract,
        "productionHandlerBoundary.productionHandlerContract.tensorMemoryModel",
        boundary.get("tensorMemoryModel"),
    )
    require_contract_value(
        handler_contract,
        "productionHandlerBoundary.productionHandlerContract.inputTensorIds",
        boundary.get("inputTensorIds"),
    )
    require_contract_value(
        handler_contract,
        "productionHandlerBoundary.productionHandlerContract.outputTensorIds",
        boundary.get("outputTensorIds"),
    )
    require_contract_value(
        handler_contract,
        "productionHandlerBoundary.productionHandlerContract.invocation",
        {
            "moduleSource": "artifact.execution.module",
            "entryExport": "main",
            "argumentMode": "linear-memory-offsets",
            "parameterTypes": ["i32", "i32"],
            "resultTypes": ["i32"],
            "inputOffsetParam": 0,
            "outputOffsetParam": 1,
            "expectedReturn": 0,
        },
    )
    require_contract_value(
        handler_contract,
        "productionHandlerBoundary.productionHandlerContract.requiredEvidence",
        [
            "content-addressed-wasm-module",
            "entry-export-main-signature-i32-i32-to-i32",
            "production-candidate-host-imports",
            "validated-f64-tensor-memory-binding",
            "production-candidate-runtime-probe",
            "production-magnetar-handler-implementation",
            "production-handler-runtime-execution",
            "full-physics-validation-pass",
        ],
    )
    require_contract_value(
        handler_contract,
        "productionHandlerBoundary.productionHandlerContract.blockedBy",
        PRODUCTION_HANDLER_REQUIRED_BLOCKERS,
    )

    handler_invocation = {
        "moduleSource": "artifact.execution.module",
        "entryExport": "main",
        "argumentMode": "linear-memory-offsets",
        "parameterTypes": ["i32", "i32"],
        "resultTypes": ["i32"],
        "inputOffsetParam": 0,
        "outputOffsetParam": 1,
        "expectedReturn": 0,
    }
    handler_evidence = [
        "content-addressed-wasm-module",
        "entry-export-main-signature-i32-i32-to-i32",
        "production-candidate-host-imports",
        "validated-f64-tensor-memory-binding",
        "production-candidate-runtime-probe",
    ]
    handler_implementation = get_nested_mapping(boundary, ("productionHandlerImplementation",))
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.schema",
        PRODUCTION_HANDLER_IMPLEMENTATION_SCHEMA,
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.status",
        PRODUCTION_HANDLER_IMPLEMENTATION_STATUS,
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.handlerId",
        boundary.get("handlerId"),
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.handlerKind",
        boundary.get("handlerKind"),
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.implementationScope",
        PRODUCTION_HANDLER_IMPLEMENTATION_SCOPE,
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.moduleSource",
        "artifact.execution.module",
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.entryExport",
        boundary.get("entryExport"),
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.runtimeAbi",
        boundary.get("runtimeAbi"),
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.dispatchSchema",
        boundary.get("dispatchSchema"),
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.tensorMemoryModel",
        boundary.get("tensorMemoryModel"),
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.inputTensorIds",
        boundary.get("inputTensorIds"),
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.outputTensorIds",
        boundary.get("outputTensorIds"),
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.invocation",
        handler_invocation,
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.executionClaim",
        PRODUCTION_CANDIDATE_RUNTIME_PROBE_EXECUTION_CLAIM,
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.evidence",
        handler_evidence,
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.scientificValidation",
        False,
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.fullPhysicsValidation",
        False,
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.fullFidelityMagnetarSimulation",
        False,
    )
    require_contract_value(
        handler_implementation,
        "productionHandlerBoundary.productionHandlerImplementation.blockedBy",
        PRODUCTION_HANDLER_REQUIRED_BLOCKERS,
    )

    allowed_claims = boundary.get("allowedExecutionClaims")
    if allowed_claims != PRODUCTION_HANDLER_ALLOWED_EXECUTION_CLAIMS:
        raise RuntimeError(
            "productionHandlerBoundary.allowedExecutionClaims must be "
            f"{PRODUCTION_HANDLER_ALLOWED_EXECUTION_CLAIMS!r}"
        )
    if runtime_contract.get("executionClaim") not in allowed_claims:
        raise RuntimeError("productionHandlerBoundary.allowedExecutionClaims excludes runtime executionClaim")
    if PRODUCTION_CANDIDATE_RUNTIME_PROBE_EXECUTION_CLAIM not in allowed_claims:
        raise RuntimeError("productionHandlerBoundary.allowedExecutionClaims excludes production handler executionClaim")

    blockers = boundary.get("blockers")
    if blockers != PRODUCTION_HANDLER_REQUIRED_BLOCKERS:
        raise RuntimeError("productionHandlerBoundary.blockers must contain only full-physics validation blockers")

    module_ref = get_nested_mapping(boundary, ("moduleRef",))
    require_production_handler_boundary_value(module_ref, "source", "artifact.execution.module")
    require_production_handler_boundary_value(module_ref, "contentAddressing", "required")
    require_production_handler_boundary_value(module_ref, "sha256Field", "artifact.execution.module.sha256")

    host_imports = get_nested_mapping(boundary, ("hostImports",))
    require_production_handler_boundary_value(host_imports, "source", "bundle.hostImports")
    require_production_handler_boundary_value(host_imports, "required", validity.get("requiresHostImports"))
    require_production_handler_boundary_value(host_imports, "factory", "createEshkolHostImportObject")
    require_production_handler_boundary_value(
        host_imports,
        "runtimeScope",
        PRODUCTION_HOST_IMPORT_RUNTIME_SCOPE,
    )
    require_production_handler_boundary_value(
        host_imports,
        "implementationStatus",
        PRODUCTION_HOST_IMPORT_IMPLEMENTATION_STATUS,
    )

    production_candidate = get_nested_mapping(host_imports, ("productionCandidate",))
    require_contract_value(
        production_candidate,
        "productionHandlerBoundary.hostImports.productionCandidate.schema",
        PRODUCTION_HOST_IMPORT_CANDIDATE_SCHEMA,
    )
    require_contract_value(
        production_candidate,
        "productionHandlerBoundary.hostImports.productionCandidate.status",
        PRODUCTION_HOST_IMPORT_CANDIDATE_STATUS,
    )
    require_contract_value(
        production_candidate,
        "productionHandlerBoundary.hostImports.productionCandidate.factory",
        "createEshkolHostImportObject",
    )
    require_contract_value(
        production_candidate,
        "productionHandlerBoundary.hostImports.productionCandidate.smokeRuntimeAbi",
        SMOKE_RUNTIME_ABI,
    )
    require_contract_value(
        production_candidate,
        "productionHandlerBoundary.hostImports.productionCandidate.productionRuntimeAbi",
        PRODUCTION_RUNTIME_ABI,
    )
    require_contract_value(
        production_candidate,
        "productionHandlerBoundary.hostImports.productionCandidate.runtimeScope",
        PRODUCTION_HOST_IMPORT_RUNTIME_SCOPE,
    )
    require_contract_value(
        production_candidate,
        "productionHandlerBoundary.hostImports.productionCandidate.implementationStatus",
        PRODUCTION_HOST_IMPORT_IMPLEMENTATION_STATUS,
    )
    require_contract_value(
        production_candidate,
        "productionHandlerBoundary.hostImports.productionCandidate.runtimeSmokeStubsAllowed",
        False,
    )
    require_contract_value(
        production_candidate,
        "productionHandlerBoundary.hostImports.productionCandidate.tensorMemoryImports",
        ["ulg_read_f64", "ulg_write_f64"],
    )
    require_contract_value(
        production_candidate,
        "productionHandlerBoundary.hostImports.productionCandidate.requiredNonStubImports",
        PRODUCTION_HOST_IMPORT_REQUIRED_NON_STUB_IMPORTS,
    )
    require_contract_value(
        production_candidate,
        "productionHandlerBoundary.hostImports.productionCandidate.readinessRequires",
        PRODUCTION_HOST_IMPORT_READINESS_REQUIRES,
    )
    require_contract_value(
        production_candidate,
        "productionHandlerBoundary.hostImports.productionCandidate.blockedBy",
        PRODUCTION_HANDLER_REQUIRED_BLOCKERS,
    )

    tensor_memory_binding = get_nested_mapping(boundary, ("tensorMemoryBinding",))
    if tensor_memory_binding:
        runtime_binding = get_nested_mapping(runtime_contract, ("linearMemoryBinding",))
        require_production_handler_boundary_value(
            tensor_memory_binding,
            "source",
            "validation.closureDescriptor.descriptorBinding.closureTensorRuntimeContract.linearMemoryBinding",
        )
        require_production_handler_boundary_value(
            tensor_memory_binding,
            "status",
            runtime_binding.get("status"),
        )
        require_production_handler_boundary_value(
            tensor_memory_binding,
            "executionClaim",
            runtime_binding.get("executionClaim"),
        )
        require_production_handler_boundary_value(
            tensor_memory_binding,
            "entryExportConsumesOffsets",
            True,
        )

    candidate_probe = get_nested_mapping(boundary, ("productionCandidateRuntimeProbe",))
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.schema",
        PRODUCTION_CANDIDATE_RUNTIME_PROBE_SCHEMA,
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.status",
        PRODUCTION_CANDIDATE_RUNTIME_PROBE_STATUS,
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.runtimeScope",
        PRODUCTION_HOST_IMPORT_RUNTIME_SCOPE,
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.implementationStatus",
        PRODUCTION_HOST_IMPORT_IMPLEMENTATION_STATUS,
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.executionClaim",
        PRODUCTION_CANDIDATE_RUNTIME_PROBE_EXECUTION_CLAIM,
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.entryExport",
        boundary.get("entryExport"),
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.entryArgs",
        [131072, 131136],
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.expectedEntryResult",
        0,
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.sampleSource",
        "validation.closureDescriptor.descriptorBinding.ulgInterpolationTable.samples[0]",
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.linearMemoryBindingSource",
        "validation.closureDescriptor.descriptorBinding.closureTensorRuntimeContract.linearMemoryBinding",
    )
    probe_host_options = get_nested_mapping(candidate_probe, ("hostImportOptions",))
    require_contract_value(
        probe_host_options,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.hostImportOptions.factory",
        "createEshkolHostImportObject",
    )
    require_contract_value(
        probe_host_options,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.hostImportOptions.productionCandidateRuntimeImports",
        True,
    )
    require_contract_value(
        probe_host_options,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.hostImportOptions.runtimeSmokeStubs",
        False,
    )
    require_contract_value(
        probe_host_options,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.hostImportOptions.f64TensorMemoryImports",
        True,
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.changedBytesInDeclaredTensorRange",
        64,
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.outputTensorsProducedByEntryExport",
        True,
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.productionHandlerReady",
        boundary.get("handlerReady"),
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.productionHandlerRuntimeExecution",
        boundary.get("runtimeExecution"),
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.scientificValidation",
        False,
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.fullPhysicsValidation",
        False,
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.fullFidelityMagnetarSimulation",
        False,
    )
    probe_call_counts = get_nested_mapping(candidate_probe, ("hostImportCallCounts",))
    require_contract_value(
        probe_call_counts,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.hostImportCallCounts.ulg_read_f64",
        12,
    )
    require_contract_value(
        probe_call_counts,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.hostImportCallCounts.ulg_write_f64",
        9,
    )
    require_contract_value(
        candidate_probe,
        "productionHandlerBoundary.productionCandidateRuntimeProbe.blocker",
        "full-physics-validation-not-run",
    )

    runtime_execution = get_nested_mapping(boundary, ("productionHandlerRuntimeExecution",))
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.schema",
        PRODUCTION_HANDLER_RUNTIME_EXECUTION_SCHEMA,
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.status",
        PRODUCTION_HANDLER_RUNTIME_EXECUTION_STATUS,
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.handlerId",
        boundary.get("handlerId"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.moduleSource",
        "artifact.execution.module",
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.entryExport",
        boundary.get("entryExport"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.runtimeAbi",
        boundary.get("runtimeAbi"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.runtimeScope",
        PRODUCTION_HOST_IMPORT_RUNTIME_SCOPE,
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.executionClaim",
        PRODUCTION_CANDIDATE_RUNTIME_PROBE_EXECUTION_CLAIM,
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.argumentMode",
        "linear-memory-offsets",
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.parameterTypes",
        ["i32", "i32"],
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.resultTypes",
        ["i32"],
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.entryArgs",
        candidate_probe.get("entryArgs"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.entryResult",
        candidate_probe.get("expectedEntryResult"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.sampleSource",
        candidate_probe.get("sampleSource"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.linearMemoryBindingSource",
        candidate_probe.get("linearMemoryBindingSource"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.hostImportOptions",
        candidate_probe.get("hostImportOptions"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.observedStdout",
        candidate_probe.get("observedStdout"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.changedBytesInDeclaredTensorRange",
        candidate_probe.get("changedBytesInDeclaredTensorRange"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.outputTensorsProducedByEntryExport",
        candidate_probe.get("outputTensorsProducedByEntryExport"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.hostImportCallCounts",
        candidate_probe.get("hostImportCallCounts"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.expectedOutputTensors",
        candidate_probe.get("expectedOutputTensors"),
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.scientificValidation",
        False,
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.fullPhysicsValidation",
        False,
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.fullFidelityMagnetarSimulation",
        False,
    )
    require_contract_value(
        runtime_execution,
        "productionHandlerBoundary.productionHandlerRuntimeExecution.blockedBy",
        PRODUCTION_HANDLER_REQUIRED_BLOCKERS,
    )

    full_physics_requirements = get_nested_mapping(boundary, ("fullPhysicsValidationRequirements",))
    require_contract_value(
        full_physics_requirements,
        "productionHandlerBoundary.fullPhysicsValidationRequirements.schema",
        FULL_PHYSICS_VALIDATION_REQUIREMENTS_SCHEMA,
    )
    require_contract_value(
        full_physics_requirements,
        "productionHandlerBoundary.fullPhysicsValidationRequirements.status",
        FULL_PHYSICS_VALIDATION_REQUIREMENTS_STATUS,
    )
    require_contract_value(
        full_physics_requirements,
        "productionHandlerBoundary.fullPhysicsValidationRequirements.ready",
        False,
    )
    require_contract_value(
        full_physics_requirements,
        "productionHandlerBoundary.fullPhysicsValidationRequirements.validationScope",
        FULL_PHYSICS_VALIDATION_SCOPE,
    )
    require_contract_value(
        full_physics_requirements,
        "productionHandlerBoundary.fullPhysicsValidationRequirements.producerSchema",
        FULL_PHYSICS_REQUIREMENTS_PRODUCER_SCHEMA,
    )
    require_contract_value(
        full_physics_requirements,
        "productionHandlerBoundary.fullPhysicsValidationRequirements.requiredValidationSchema",
        FULL_PHYSICS_REQUIRED_VALIDATION_SCHEMA,
    )
    require_contract_value(
        full_physics_requirements,
        "productionHandlerBoundary.fullPhysicsValidationRequirements.requiredValidationScope",
        FULL_PHYSICS_REQUIRED_VALIDATION_SCOPE,
    )
    require_contract_value(
        full_physics_requirements,
        "productionHandlerBoundary.fullPhysicsValidationRequirements.requiredRuntimeEvidenceFamilies",
        FULL_PHYSICS_RUNTIME_EVIDENCE_FAMILIES,
    )
    require_contract_value(
        full_physics_requirements,
        "productionHandlerBoundary.fullPhysicsValidationRequirements.requiredHashFields",
        FULL_PHYSICS_REQUIRED_HASH_FIELDS,
    )
    expected_runtime_evidence = [
        {
            "family": family,
            "schema": schema,
            "status": "required-not-provided",
            "required": True,
        }
        for family, schema in zip(FULL_PHYSICS_RUNTIME_EVIDENCE_FAMILIES, FULL_PHYSICS_RUNTIME_EVIDENCE_SCHEMAS)
    ]
    require_contract_value(
        full_physics_requirements,
        "productionHandlerBoundary.fullPhysicsValidationRequirements.requiredRuntimeEvidence",
        expected_runtime_evidence,
    )
    require_contract_value(
        full_physics_requirements,
        "productionHandlerBoundary.fullPhysicsValidationRequirements.blockedBy",
        PRODUCTION_HANDLER_REQUIRED_BLOCKERS,
    )

    dispatch_preflight = get_nested_mapping(boundary, ("dispatchPreflight",))
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.schema",
        PRODUCTION_HANDLER_DISPATCH_PREFLIGHT_SCHEMA,
    )
    require_contract_value(dispatch_preflight, "productionHandlerBoundary.dispatchPreflight.status", "blocked")
    require_contract_value(dispatch_preflight, "productionHandlerBoundary.dispatchPreflight.ready", False)
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.dispatchSchema",
        boundary.get("dispatchSchema"),
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.entryExport",
        boundary.get("entryExport"),
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.currentRuntimeAbi",
        boundary.get("runtimeAbi"),
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.requiredRuntimeAbi",
        PRODUCTION_RUNTIME_ABI,
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.moduleContentAddressing",
        "required",
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.moduleSha256Field",
        "artifact.execution.module.sha256",
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.tensorMemoryBindingSource",
        "validation.closureDescriptor.descriptorBinding.closureTensorRuntimeContract.linearMemoryBinding",
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.hostImportsCandidateSource",
        "productionHandlerBoundary.hostImports.productionCandidate",
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.requiredChecks",
        PRODUCTION_DISPATCH_PREFLIGHT_REQUIRED_CHECKS,
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.rejectedRuntimeScopes",
        PRODUCTION_DISPATCH_PREFLIGHT_REJECTED_RUNTIME_SCOPES,
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.runtimeSmokeStubsAllowed",
        False,
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.handlerReadyRequired",
        True,
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.runtimeExecutionRequired",
        True,
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.fullPhysicsValidationRequired",
        True,
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.scientificValidationRequired",
        True,
    )
    require_contract_value(
        dispatch_preflight,
        "productionHandlerBoundary.dispatchPreflight.blockedBy",
        PRODUCTION_HANDLER_REQUIRED_BLOCKERS,
    )
    check_results = dispatch_preflight.get("checkResults")
    if not isinstance(check_results, list):
        raise RuntimeError("productionHandlerBoundary.dispatchPreflight.checkResults must be an array")
    observed_checks = [entry.get("check") for entry in check_results if isinstance(entry, dict)]
    require_contract_value(
        {"check": observed_checks},
        "productionHandlerBoundary.dispatchPreflight.checkResults.check",
        PRODUCTION_DISPATCH_PREFLIGHT_REQUIRED_CHECKS,
    )
    check_summary = get_nested_mapping(dispatch_preflight, ("checkSummary",))
    require_contract_value(
        check_summary,
        "productionHandlerBoundary.dispatchPreflight.checkSummary.schema",
        PRODUCTION_HANDLER_DISPATCH_PREFLIGHT_CHECK_SUMMARY_SCHEMA,
    )
    require_contract_value(
        check_summary,
        "productionHandlerBoundary.dispatchPreflight.checkSummary.status",
        "blocked",
    )
    require_contract_value(
        check_summary,
        "productionHandlerBoundary.dispatchPreflight.checkSummary.totalRequiredCheckCount",
        len(PRODUCTION_DISPATCH_PREFLIGHT_REQUIRED_CHECKS),
    )
    passed_checks = check_summary.get("passedChecks")
    blocked_checks = check_summary.get("blockedChecks")
    if not isinstance(passed_checks, list) or not isinstance(blocked_checks, list):
        raise RuntimeError("productionHandlerBoundary.dispatchPreflight.checkSummary checks must be arrays")
    if len(passed_checks) + len(blocked_checks) != len(PRODUCTION_DISPATCH_PREFLIGHT_REQUIRED_CHECKS):
        raise RuntimeError("productionHandlerBoundary.dispatchPreflight.checkSummary count mismatch")
    require_contract_value(
        check_summary,
        "productionHandlerBoundary.dispatchPreflight.checkSummary.passedCount",
        len(passed_checks),
    )
    require_contract_value(
        check_summary,
        "productionHandlerBoundary.dispatchPreflight.checkSummary.blockedCount",
        len(blocked_checks),
    )
    passed_results = [entry.get("check") for entry in check_results if entry.get("ready") is True]
    blocked_results = [entry.get("check") for entry in check_results if entry.get("ready") is not True]
    require_contract_value(
        check_summary,
        "productionHandlerBoundary.dispatchPreflight.checkSummary.passedChecks",
        passed_results,
    )
    require_contract_value(
        check_summary,
        "productionHandlerBoundary.dispatchPreflight.checkSummary.blockedChecks",
        blocked_results,
    )
    require_contract_value(
        check_summary,
        "productionHandlerBoundary.dispatchPreflight.checkSummary.ready",
        False,
    )


def production_dispatch_check_result(
    check: str,
    *,
    ready: bool,
    evidence_source: str,
    blocker: str | None = None,
    observed: object | None = None,
) -> dict[str, object]:
    result: dict[str, object] = {
        "check": check,
        "status": "pass" if ready else "blocked",
        "ready": ready,
        "evidenceSource": evidence_source,
    }
    if blocker is not None:
        result["blocker"] = blocker
    if observed is not None:
        result["observed"] = observed
    return result


def attach_production_dispatch_preflight_check_results(artifact: dict[str, object]) -> None:
    descriptor_binding = get_nested_mapping(
        artifact,
        ("validation", "closureDescriptor", "descriptorBinding"),
    )
    boundary = get_nested_mapping(descriptor_binding, ("productionHandlerBoundary",))
    dispatch_preflight = get_nested_mapping(boundary, ("dispatchPreflight",))
    if dispatch_preflight.get("schema") != PRODUCTION_HANDLER_DISPATCH_PREFLIGHT_SCHEMA:
        return

    execution = get_nested_mapping(artifact, ("execution",))
    module = get_nested_mapping(execution, ("module",))
    provenance = get_nested_mapping(artifact, ("provenance",))
    module_sha = module.get("sha256")
    provenance_wasm_sha = provenance.get("wasmSha256")
    module_hash_ready = (
        isinstance(module_sha, str)
        and module_sha.startswith("sha256:")
        and module_sha == provenance_wasm_sha
    )

    entry_signature = execution.get("entrySignature")
    signature_ready = (
        execution.get("entryExport") == "main"
        and isinstance(entry_signature, dict)
        and entry_signature.get("parameters") == ["i32", "i32"]
        and entry_signature.get("results") == ["i32"]
    )

    tensor_memory_binding = get_nested_mapping(boundary, ("tensorMemoryBinding",))
    tensor_binding_ready = (
        tensor_memory_binding.get("status") == "entry-export-runtime-smoke-passed"
        and tensor_memory_binding.get("executionClaim") == "deterministic-tensor-runtime-smoke-only"
        and tensor_memory_binding.get("entryExportConsumesOffsets") is True
    )
    candidate_probe = get_nested_mapping(boundary, ("productionCandidateRuntimeProbe",))
    probe_host_options = get_nested_mapping(candidate_probe, ("hostImportOptions",))
    probe_call_counts = get_nested_mapping(candidate_probe, ("hostImportCallCounts",))
    candidate_probe_ready = (
        candidate_probe.get("schema") == PRODUCTION_CANDIDATE_RUNTIME_PROBE_SCHEMA
        and candidate_probe.get("status") == PRODUCTION_CANDIDATE_RUNTIME_PROBE_STATUS
        and candidate_probe.get("runtimeScope") == PRODUCTION_HOST_IMPORT_RUNTIME_SCOPE
        and candidate_probe.get("implementationStatus") == PRODUCTION_HOST_IMPORT_IMPLEMENTATION_STATUS
        and candidate_probe.get("executionClaim") == PRODUCTION_CANDIDATE_RUNTIME_PROBE_EXECUTION_CLAIM
        and candidate_probe.get("entryExport") == execution.get("entryExport")
        and candidate_probe.get("entryArgs") == [131072, 131136]
        and candidate_probe.get("expectedEntryResult") == 0
        and candidate_probe.get("changedBytesInDeclaredTensorRange") == 64
        and candidate_probe.get("outputTensorsProducedByEntryExport") is True
        and probe_host_options.get("productionCandidateRuntimeImports") is True
        and probe_host_options.get("runtimeSmokeStubs") is False
        and probe_call_counts.get("ulg_read_f64") == 12
        and probe_call_counts.get("ulg_write_f64") == 9
        and candidate_probe.get("scientificValidation") is False
        and candidate_probe.get("fullPhysicsValidation") is False
        and candidate_probe.get("fullFidelityMagnetarSimulation") is False
    )

    host_imports = get_nested_mapping(boundary, ("hostImports",))
    production_candidate = get_nested_mapping(host_imports, ("productionCandidate",))
    runtime_scope = host_imports.get("runtimeScope")
    rejected_scopes = dispatch_preflight.get("rejectedRuntimeScopes")
    runtime_stubs_rejected = (
        dispatch_preflight.get("runtimeSmokeStubsAllowed") is False
        and isinstance(rejected_scopes, list)
        and "deterministic-runtime-smoke-stubs" in rejected_scopes
        and production_candidate.get("runtimeSmokeStubsAllowed") is False
    )
    non_stub_imports_ready = (
        runtime_scope not in PRODUCTION_DISPATCH_PREFLIGHT_REJECTED_RUNTIME_SCOPES
        and host_imports.get("implementationStatus") not in (None, "smoke-stubs-not-production")
        and boundary.get("runtimeAbi") == production_candidate.get("productionRuntimeAbi")
    )
    handler_contract = get_nested_mapping(boundary, ("productionHandlerContract",))
    handler_contract_ready = (
        handler_contract.get("schema") == PRODUCTION_HANDLER_CONTRACT_SCHEMA
        and handler_contract.get("status") == PRODUCTION_HANDLER_CONTRACT_STATUS
        and handler_contract.get("handlerId") == boundary.get("handlerId")
        and handler_contract.get("dispatchSchema") == boundary.get("dispatchSchema")
        and handler_contract.get("entryExport") == boundary.get("entryExport")
        and handler_contract.get("runtimeAbi") == boundary.get("runtimeAbi")
        and handler_contract.get("tensorMemoryModel") == boundary.get("tensorMemoryModel")
        and handler_contract.get("inputTensorIds") == boundary.get("inputTensorIds")
        and handler_contract.get("outputTensorIds") == boundary.get("outputTensorIds")
        and handler_contract.get("blockedBy") == PRODUCTION_HANDLER_REQUIRED_BLOCKERS
    )
    handler_implementation = get_nested_mapping(boundary, ("productionHandlerImplementation",))
    handler_ready = (
        boundary.get("handlerReady") is True
        and handler_implementation.get("schema") == PRODUCTION_HANDLER_IMPLEMENTATION_SCHEMA
        and handler_implementation.get("status") == PRODUCTION_HANDLER_IMPLEMENTATION_STATUS
        and handler_implementation.get("handlerId") == boundary.get("handlerId")
        and handler_implementation.get("entryExport") == boundary.get("entryExport")
        and handler_implementation.get("runtimeAbi") == boundary.get("runtimeAbi")
        and handler_implementation.get("executionClaim") == PRODUCTION_CANDIDATE_RUNTIME_PROBE_EXECUTION_CLAIM
        and handler_implementation.get("blockedBy") == PRODUCTION_HANDLER_REQUIRED_BLOCKERS
        and handler_implementation.get("scientificValidation") is False
        and handler_implementation.get("fullPhysicsValidation") is False
    )
    production_runtime_execution = get_nested_mapping(boundary, ("productionHandlerRuntimeExecution",))
    runtime_execution_ready = (
        boundary.get("runtimeExecution") is True
        and production_runtime_execution.get("schema") == PRODUCTION_HANDLER_RUNTIME_EXECUTION_SCHEMA
        and production_runtime_execution.get("status") == PRODUCTION_HANDLER_RUNTIME_EXECUTION_STATUS
        and production_runtime_execution.get("handlerId") == boundary.get("handlerId")
        and production_runtime_execution.get("entryExport") == boundary.get("entryExport")
        and production_runtime_execution.get("runtimeAbi") == boundary.get("runtimeAbi")
        and production_runtime_execution.get("entryArgs") == candidate_probe.get("entryArgs")
        and production_runtime_execution.get("entryResult") == candidate_probe.get("expectedEntryResult")
        and production_runtime_execution.get("changedBytesInDeclaredTensorRange")
        == candidate_probe.get("changedBytesInDeclaredTensorRange")
        and production_runtime_execution.get("outputTensorsProducedByEntryExport") is True
        and production_runtime_execution.get("blockedBy") == PRODUCTION_HANDLER_REQUIRED_BLOCKERS
        and production_runtime_execution.get("scientificValidation") is False
        and production_runtime_execution.get("fullPhysicsValidation") is False
    )
    full_physics_ready = (
        boundary.get("fullPhysicsValidation") is True
        and boundary.get("scientificValidation") is True
    )
    full_physics_requirements = get_nested_mapping(boundary, ("fullPhysicsValidationRequirements",))

    check_results = [
        production_dispatch_check_result(
            "artifact-module-sha256-matches-module-ref",
            ready=module_hash_ready,
            evidence_source="artifact.execution.module.sha256",
            blocker=None if module_hash_ready else "artifact-module-sha256-mismatch",
            observed={"moduleSha256": module_sha, "provenanceWasmSha256": provenance_wasm_sha},
        ),
        production_dispatch_check_result(
            "entry-export-main-signature-i32-i32-to-i32",
            ready=signature_ready,
            evidence_source="artifact.execution.entrySignature",
            blocker=None if signature_ready else "entry-export-main-signature-mismatch",
            observed={"entryExport": execution.get("entryExport"), "entrySignature": entry_signature},
        ),
        production_dispatch_check_result(
            "production-handler-contract-declared",
            ready=handler_contract_ready,
            evidence_source="productionHandlerBoundary.productionHandlerContract",
            blocker=None if handler_contract_ready else "production-handler-contract-missing-or-invalid",
            observed={
                "schema": handler_contract.get("schema"),
                "status": handler_contract.get("status"),
                "handlerId": handler_contract.get("handlerId"),
            },
        ),
        production_dispatch_check_result(
            "non-stub-host-imports-present",
            ready=non_stub_imports_ready,
            evidence_source="productionHandlerBoundary.hostImports",
            blocker=None if non_stub_imports_ready else "host-imports-are-deterministic-runtime-smoke-stubs-not-production",
            observed={
                "runtimeScope": runtime_scope,
                "implementationStatus": host_imports.get("implementationStatus"),
                "runtimeAbi": boundary.get("runtimeAbi"),
                "productionRuntimeAbi": production_candidate.get("productionRuntimeAbi"),
            },
        ),
        production_dispatch_check_result(
            "f64-tensor-memory-binding-validated",
            ready=tensor_binding_ready,
            evidence_source="productionHandlerBoundary.tensorMemoryBinding",
            blocker=None if tensor_binding_ready else "f64-tensor-memory-binding-not-validated",
            observed={
                "status": tensor_memory_binding.get("status"),
                "entryExportConsumesOffsets": tensor_memory_binding.get("entryExportConsumesOffsets"),
            },
        ),
        production_dispatch_check_result(
            "production-candidate-runtime-probe-passed",
            ready=candidate_probe_ready,
            evidence_source="productionHandlerBoundary.productionCandidateRuntimeProbe",
            blocker=None if candidate_probe_ready else "production-candidate-runtime-probe-missing-or-failed",
            observed={
                "status": candidate_probe.get("status"),
                "runtimeScope": candidate_probe.get("runtimeScope"),
                "executionClaim": candidate_probe.get("executionClaim"),
                "changedBytesInDeclaredTensorRange": candidate_probe.get("changedBytesInDeclaredTensorRange"),
                "hostImportCallCounts": probe_call_counts,
            },
        ),
        production_dispatch_check_result(
            "runtime-smoke-stubs-rejected-for-production",
            ready=runtime_stubs_rejected,
            evidence_source="productionHandlerBoundary.dispatchPreflight",
            blocker=None if runtime_stubs_rejected else "runtime-smoke-stubs-not-rejected-for-production",
            observed={"runtimeSmokeStubsAllowed": dispatch_preflight.get("runtimeSmokeStubsAllowed")},
        ),
        production_dispatch_check_result(
            "handler-ready-flag-true",
            ready=handler_ready,
            evidence_source="productionHandlerBoundary.productionHandlerImplementation",
            blocker=None if handler_ready else "production-magnetar-handler-not-implemented",
            observed={
                "handlerReady": boundary.get("handlerReady"),
                "status": handler_implementation.get("status"),
                "handlerId": handler_implementation.get("handlerId"),
            },
        ),
        production_dispatch_check_result(
            "runtime-execution-flag-true",
            ready=runtime_execution_ready,
            evidence_source="productionHandlerBoundary.productionHandlerRuntimeExecution",
            blocker=None if runtime_execution_ready else "production-handler-runtime-execution-not-ready",
            observed={
                "runtimeExecution": boundary.get("runtimeExecution"),
                "status": production_runtime_execution.get("status"),
                "entryArgs": production_runtime_execution.get("entryArgs"),
                "entryResult": production_runtime_execution.get("entryResult"),
            },
        ),
        production_dispatch_check_result(
            "full-physics-validation-evidence-present",
            ready=full_physics_ready,
            evidence_source="productionHandlerBoundary.fullPhysicsValidationRequirements",
            blocker=None if full_physics_ready else "full-physics-validation-not-run",
            observed={
                "schema": full_physics_requirements.get("schema"),
                "status": full_physics_requirements.get("status"),
                "requiredRuntimeEvidenceFamilies": full_physics_requirements.get("requiredRuntimeEvidenceFamilies"),
                "scientificValidation": boundary.get("scientificValidation"),
                "fullPhysicsValidation": boundary.get("fullPhysicsValidation"),
            },
        ),
    ]
    passed_checks = [entry["check"] for entry in check_results if entry["ready"] is True]
    blocked_checks = [entry["check"] for entry in check_results if entry["ready"] is not True]
    dispatch_preflight["checkResults"] = check_results
    dispatch_preflight["checkSummary"] = {
        "schema": PRODUCTION_HANDLER_DISPATCH_PREFLIGHT_CHECK_SUMMARY_SCHEMA,
        "status": "blocked",
        "ready": False,
        "computedBy": TOOL_VERSION,
        "totalRequiredCheckCount": len(PRODUCTION_DISPATCH_PREFLIGHT_REQUIRED_CHECKS),
        "passedCount": len(passed_checks),
        "blockedCount": len(blocked_checks),
        "passedChecks": passed_checks,
        "blockedChecks": blocked_checks,
    }


def validate_source_contracts(source_contracts: list[dict[str, object]], artifact: dict[str, object]) -> None:
    if not source_contracts:
        return
    execution = get_nested_mapping(artifact, ("execution",))
    descriptor_binding = get_nested_mapping(
        artifact,
        ("validation", "closureDescriptor", "descriptorBinding"),
    )
    tensor_runtime_contract = get_nested_mapping(descriptor_binding, ("tensorRuntimeContract",))
    compact_runtime_contract = get_nested_mapping(descriptor_binding, ("closureTensorRuntimeContract",))
    tensor_contract_id = tensor_runtime_contract.get("contractId")
    compact_contract_id = compact_runtime_contract.get("contractId")

    for contract in source_contracts:
        line_number = contract.get("line", "?")
        require_source_contract_value(
            contract,
            "schema",
            "eshkol.ulg.define-ulg-closure-source.v0",
            "the supported source contract schema",
        )
        require_source_contract_value(contract, "closureKind", artifact.get("closureKind"), "artifact closureKind")
        require_source_contract_value(contract, "entryExport", execution.get("entryExport"), "artifact execution.entryExport")
        if tensor_contract_id is None:
            raise RuntimeError(
                f"{SOURCE_CONTRACT_MARKER} on line {line_number} declares tensorRuntimeContract, "
                "but artifact metadata lacks validation.closureDescriptor.descriptorBinding."
                "tensorRuntimeContract.contractId"
            )
        require_source_contract_value(
            contract,
            "tensorRuntimeContract",
            tensor_contract_id,
            "artifact tensorRuntimeContract.contractId",
        )
        if compact_contract_id is None:
            raise RuntimeError(
                f"{SOURCE_CONTRACT_MARKER} on line {line_number} declares tensorRuntimeContract, "
                "but artifact metadata lacks validation.closureDescriptor.descriptorBinding."
                "closureTensorRuntimeContract.contractId"
            )
        require_source_contract_value(
            contract,
            "tensorRuntimeContract",
            compact_contract_id,
            "artifact closureTensorRuntimeContract.contractId",
        )
        if contract.get("scientificValidation") is not False or contract.get("fullPhysicsValidation") is not False:
            raise RuntimeError(f"{SOURCE_CONTRACT_MARKER} on line {line_number} overstates validation")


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


def json_type_label(expected_type: type) -> str:
    return {
        dict: "object",
        list: "array",
        str: "string",
    }.get(expected_type, expected_type.__name__)


def load_json_argument(raw: str, option_name: str) -> object:
    stripped = raw.lstrip()
    if raw.startswith("@"):
        source = Path(raw[1:])
        text = source.read_text(encoding="utf-8")
    elif stripped.startswith("{") or stripped.startswith("["):
        text = raw
    else:
        candidate = Path(raw)
        if candidate.exists():
            text = candidate.read_text(encoding="utf-8")
        else:
            text = raw

    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"{option_name} is not valid JSON: {exc}") from exc


def expect_json_type(value: object, expected_type: type, option_name: str) -> object:
    if not isinstance(value, expected_type):
        label = json_type_label(expected_type)
        raise RuntimeError(f"{option_name} must decode to a JSON {label}")
    return value


def load_optional_json_argument(raw: str | None, expected_type: type, option_name: str) -> object | None:
    if raw is None:
        return None
    return expect_json_type(load_json_argument(raw, option_name), expected_type, option_name)


def metadata_value(
    metadata: dict[str, object],
    field_name: str,
    expected_type: type,
) -> object | None:
    if field_name not in metadata:
        return None
    return expect_json_type(
        metadata[field_name],
        expected_type,
        f"--metadata-json {field_name}",
    )


def enforce_aot_validity(validity: dict[str, object]) -> None:
    unsafe = [field for field in NO_DYNAMIC_CODE_FLAGS if validity.get(field) is True]
    if unsafe:
        names = ", ".join(unsafe)
        raise RuntimeError(f"ULG AOT closure artifacts cannot set {names} to true")


def apply_closure_metadata(
    artifact: dict[str, object],
    *,
    inputs: list[object] | None,
    outputs: list[object] | None,
    validity: dict[str, object] | None,
    validation: dict[str, object] | None,
    uncertainty: dict[str, object] | None,
    derivatives: list[object] | None,
) -> None:
    if inputs is not None:
        artifact["inputs"] = inputs
    if outputs is not None:
        artifact["outputs"] = outputs
    if validity is not None:
        merged_validity = dict(artifact["validity"])
        merged_validity.update(validity)
        enforce_aot_validity(merged_validity)
        artifact["validity"] = merged_validity
    else:
        enforce_aot_validity(dict(artifact["validity"]))
    if validation is not None:
        artifact["validation"] = validation
    if uncertainty is not None:
        artifact["uncertainty"] = uncertainty
    if derivatives is not None:
        artifact["derivatives"] = derivatives


def find_default_eshkol_run(repo_root: Path) -> Path | None:
    candidate = repo_root / "build" / "eshkol-run"
    if candidate.exists():
        return candidate
    found = shutil.which("eshkol-run")
    if found:
        return Path(found)
    return None


def choose_entry_export(
    exports: list[dict[str, object]],
    required_exports: list[str],
) -> str | None:
    export_names = {str(item["name"]) for item in exports}
    function_export_names = {
        str(item["name"]) for item in exports if item.get("kind") == "function"
    }
    for candidate in required_exports:
        if candidate in function_export_names:
            return candidate
    for candidate in ("main", "_eshkol_main", "scheme_main"):
        if candidate in export_names:
            return candidate
    for item in exports:
        if item.get("kind") == "function":
            return str(item["name"])
    return None


def skip_contract_source_whitespace_and_comments(source_text: str, index: int) -> int:
    while index < len(source_text):
        char = source_text[index]
        if char.isspace():
            index += 1
            continue
        if char == ";":
            while index < len(source_text) and source_text[index] != "\n":
                index += 1
            continue
        if source_text.startswith("#|", index):
            depth = 1
            index += 2
            while index < len(source_text) and depth > 0:
                if source_text.startswith("#|", index):
                    depth += 1
                    index += 2
                    continue
                if source_text.startswith("|#", index):
                    depth -= 1
                    index += 2
                    continue
                index += 1
            if depth > 0:
                raise SourceContractFormError(f"{SOURCE_CONTRACT_FORM} block comment is unterminated")
            continue
        return index
    return index


def source_contract_form_head_at(source_text: str, open_paren_index: int) -> bool:
    index = skip_contract_source_whitespace_and_comments(source_text, open_paren_index + 1)
    end = index
    while end < len(source_text):
        char = source_text[end]
        if char.isspace() or char in "();":
            break
        end += 1
    return source_text[index:end] == SOURCE_CONTRACT_FORM


def find_source_contract_list_end(source_text: str, open_paren_index: int) -> int:
    depth = 0
    index = open_paren_index
    while index < len(source_text):
        char = source_text[index]
        if source_text.startswith("#|", index):
            comment_depth = 1
            index += 2
            while index < len(source_text) and comment_depth > 0:
                if source_text.startswith("#|", index):
                    comment_depth += 1
                    index += 2
                    continue
                if source_text.startswith("|#", index):
                    comment_depth -= 1
                    index += 2
                    continue
                index += 1
            if comment_depth > 0:
                raise SourceContractFormError(f"{SOURCE_CONTRACT_FORM} block comment is unterminated")
            continue
        if char == ";":
            while index < len(source_text) and source_text[index] != "\n":
                index += 1
            continue
        if char == '"':
            index += 1
            while index < len(source_text):
                if source_text[index] == "\\" and index + 1 < len(source_text):
                    index += 2
                    continue
                if source_text[index] == '"':
                    index += 1
                    break
                index += 1
            else:
                raise SourceContractFormError(f"{SOURCE_CONTRACT_FORM} string is unterminated")
            continue
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                return index + 1
            if depth < 0:
                raise SourceContractFormError(f"{SOURCE_CONTRACT_FORM} form has an extra ')'")
        index += 1
    raise SourceContractFormError(f"{SOURCE_CONTRACT_FORM} form is missing ')'")


def strip_source_contract_forms_for_compile(source_text: str) -> tuple[str, int]:
    ranges: list[tuple[int, int]] = []
    index = 0
    depth = 0
    while index < len(source_text):
        char = source_text[index]
        if source_text.startswith("#|", index):
            comment_depth = 1
            index += 2
            while index < len(source_text) and comment_depth > 0:
                if source_text.startswith("#|", index):
                    comment_depth += 1
                    index += 2
                    continue
                if source_text.startswith("|#", index):
                    comment_depth -= 1
                    index += 2
                    continue
                index += 1
            if comment_depth > 0:
                raise SourceContractFormError(f"{SOURCE_CONTRACT_FORM} block comment is unterminated")
            continue
        if char == ";":
            while index < len(source_text) and source_text[index] != "\n":
                index += 1
            continue
        if char == '"':
            index += 1
            while index < len(source_text):
                if source_text[index] == "\\" and index + 1 < len(source_text):
                    index += 2
                    continue
                if source_text[index] == '"':
                    index += 1
                    break
                index += 1
            else:
                raise SourceContractFormError(f"{SOURCE_CONTRACT_FORM} string is unterminated")
            continue
        if char == "(":
            if depth == 0 and source_contract_form_head_at(source_text, index):
                end = find_source_contract_list_end(source_text, index)
                ranges.append((index, end))
                index = end
                continue
            depth += 1
        elif char == ")":
            depth = max(0, depth - 1)
        index += 1

    if not ranges:
        return source_text, 0

    parts: list[str] = []
    cursor = 0
    for start, end in ranges:
        parts.append(source_text[cursor:start])
        removed = source_text[start:end]
        newline_count = removed.count("\n")
        parts.append(";; define-ulg-closure metadata stripped for AOT compile")
        if newline_count:
            parts.append("\n" * newline_count)
        else:
            parts.append("\n")
        cursor = end
    parts.append(source_text[cursor:])
    return "".join(parts), len(ranges)


def compile_wasm(eshkol_run: Path, source_path: Path, wasm_path: Path) -> tuple[list[str], dict[str, object] | None]:
    wasm_path.parent.mkdir(parents=True, exist_ok=True)
    source_text = source_path.read_text(encoding="utf-8")
    compile_source_path = source_path
    filtered_source_path: Path | None = None
    filtered_source, stripped_count = strip_source_contract_forms_for_compile(source_text)
    compile_filter = None
    if stripped_count:
        with tempfile.NamedTemporaryFile(
            "w",
            encoding="utf-8",
            suffix=f".{source_path.stem}.ulg-compile.esk",
            delete=False,
        ) as handle:
            handle.write(filtered_source)
            filtered_source_path = Path(handle.name)
        compile_source_path = filtered_source_path
        compile_filter = {
            "schema": "eshkol.ulg.source-contract-compile-filter.v0",
            "strippedForm": SOURCE_CONTRACT_FORM,
            "strippedTopLevelFormCount": stripped_count,
            "compileInput": "temporary-filtered-source",
            "preservesSourceSha256": True,
        }
    command = [
        str(eshkol_run),
        "--wasm",
        str(compile_source_path),
        "-o",
        str(wasm_path),
    ]
    try:
        subprocess.run(command, check=True)
    finally:
        if filtered_source_path is not None:
            filtered_source_path.unlink(missing_ok=True)
    recorded_command = [
        str(eshkol_run),
        "--wasm",
        str(source_path),
        "-o",
        str(wasm_path),
    ]
    return recorded_command, compile_filter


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
    compile_filter: dict[str, object] | None,
    inputs: list[object] | None,
    outputs: list[object] | None,
    validity: dict[str, object] | None,
    validation: dict[str, object] | None,
    uncertainty: dict[str, object] | None,
    derivatives: list[object] | None,
    created_at: str,
) -> dict[str, object]:
    wasm_hash = sha256_file(wasm_path)
    wasm_size = wasm_path.stat().st_size
    imports, exports, wasm_metadata = parse_wasm_surface(wasm_path)
    export_names = {str(item["name"]) for item in exports}
    missing_exports = [name for name in required_exports if name not in export_names]
    if missing_exports:
        names = ", ".join(missing_exports)
        raise RuntimeError(f"WASM module is missing required export(s): {names}")

    source_hash = sha256_file(source_path) if source_path else None
    source_contracts = parse_ulg_source_contracts(source_path)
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
    entry_export = choose_entry_export(exports, required_exports)
    entry_signature = next(
        (
            item.get("signature")
            for item in exports
            if item.get("name") == entry_export and item.get("kind") == "function"
        ),
        None,
    )

    artifact: dict[str, object] = {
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
            "entrySignature": entry_signature,
            "hasStartSection": wasm_metadata["hasStartSection"],
            "startFunctionIndex": wasm_metadata["startFunctionIndex"],
            "module": {
                "url": module_url,
                "sha256": f"sha256:{wasm_hash}",
                "byteLength": wasm_size,
            },
            "wasmMetadata": wasm_metadata,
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
            "sourceSha256": f"sha256:{source_hash}" if source_hash else None,
            "wasmSha256": f"sha256:{wasm_hash}",
            "codeVersion": TOOL_VERSION,
            "createdAt": created_at,
            "compileCommand": compile_command,
            "sourceContractCompileFilter": compile_filter,
            "sourceContracts": source_contracts,
            "notes": [
                "Generated from Eshkol AOT WASM output.",
                "No JIT, eval, dynamic import, or network behavior is required by this artifact.",
            ],
        },
    }
    apply_closure_metadata(
        artifact,
        inputs=inputs,
        outputs=outputs,
        validity=validity,
        validation=validation,
        uncertainty=uncertainty,
        derivatives=derivatives,
    )
    validate_source_contracts(source_contracts, artifact)
    attach_production_dispatch_preflight_check_results(artifact)
    validate_production_handler_boundary(artifact)
    validate_closure_tensor_runtime_contract(artifact)
    return artifact


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Compile or inspect Eshkol WASM and emit a ULG closure artifact JSON file."
    )
    parser.add_argument("input", type=Path, help="Eshkol .esk source or an existing .wasm module")
    parser.add_argument("--artifact", type=Path, required=True, help="Output ULG closure artifact JSON path")
    parser.add_argument("--wasm-output", type=Path, help="WASM output path for .esk inputs")
    parser.add_argument("--eshkol-run", type=Path, help="Path to eshkol-run; defaults to build/eshkol-run or PATH")
    parser.add_argument("--closure-id", help="Override the generated closureId")
    parser.add_argument("--closure-kind", help="ULG closureKind value")
    parser.add_argument("--source-service", default="eshkol", help="ULG sourceService value")
    parser.add_argument(
        "--metadata-json",
        help=(
            "JSON object or JSON file path with closureKind, inputs, outputs, validity, "
            "validation, uncertainty, and/or derivatives"
        ),
    )
    parser.add_argument("--inputs-json", help="JSON array or JSON file path for top-level inputs")
    parser.add_argument("--outputs-json", help="JSON array or JSON file path for top-level outputs")
    parser.add_argument("--validity-json", help="JSON object or JSON file path merged into validity")
    parser.add_argument("--validation-json", help="JSON object or JSON file path for top-level validation metadata")
    parser.add_argument("--uncertainty-json", help="JSON object or JSON file path for uncertainty")
    parser.add_argument("--derivatives-json", help="JSON array or JSON file path for derivatives")
    parser.add_argument(
        "--created-at",
        help="ISO-8601 creation timestamp for reproducible artifact metadata; defaults to current UTC time",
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
    input_path = args.input
    artifact_path = args.artifact
    artifact_path.parent.mkdir(parents=True, exist_ok=True)
    created_at = normalize_created_at(args.created_at)
    metadata = load_optional_json_argument(args.metadata_json, dict, "--metadata-json") or {}
    unsupported = sorted(set(metadata) - SUPPORTED_METADATA_FIELDS)
    if unsupported:
        names = ", ".join(unsupported)
        raise RuntimeError(f"--metadata-json contains unsupported field(s): {names}")

    metadata_closure_kind = metadata_value(metadata, "closureKind", str)
    closure_kind = args.closure_kind or metadata_closure_kind or "wasm-reference"
    if not isinstance(closure_kind, str) or not closure_kind:
        raise RuntimeError("closureKind must be a non-empty string")

    metadata_inputs = metadata_value(metadata, "inputs", list)
    metadata_outputs = metadata_value(metadata, "outputs", list)
    metadata_validity = metadata_value(metadata, "validity", dict)
    metadata_validation = metadata_value(metadata, "validation", dict)
    metadata_uncertainty = metadata_value(metadata, "uncertainty", dict)
    metadata_derivatives = metadata_value(metadata, "derivatives", list)

    cli_inputs = load_optional_json_argument(args.inputs_json, list, "--inputs-json")
    cli_outputs = load_optional_json_argument(args.outputs_json, list, "--outputs-json")
    cli_validity = load_optional_json_argument(args.validity_json, dict, "--validity-json")
    cli_validation = load_optional_json_argument(args.validation_json, dict, "--validation-json")
    cli_uncertainty = load_optional_json_argument(args.uncertainty_json, dict, "--uncertainty-json")
    cli_derivatives = load_optional_json_argument(args.derivatives_json, list, "--derivatives-json")

    compile_command = None
    compile_filter = None
    if args.no_compile or input_path.suffix == ".wasm":
        source_path = None
        wasm_path = input_path
    else:
        source_path = input_path
        wasm_path = normalize_wasm_output(args.wasm_output or artifact_path.with_suffix(".wasm"))
        eshkol_run = args.eshkol_run or find_default_eshkol_run(repo_root)
        if eshkol_run is None:
            raise RuntimeError("eshkol-run was not found; pass --eshkol-run")
        compile_command, compile_filter = compile_wasm(eshkol_run, source_path, wasm_path)

    if not wasm_path.exists():
        raise RuntimeError(f"WASM module not found: {wasm_path}")

    artifact = build_artifact(
        source_path=source_path,
        wasm_path=wasm_path,
        artifact_path=artifact_path,
        closure_kind=closure_kind,
        closure_id=args.closure_id,
        source_service=args.source_service,
        required_exports=args.require_export,
        compile_command=compile_command,
        compile_filter=compile_filter,
        inputs=cli_inputs if cli_inputs is not None else metadata_inputs,
        outputs=cli_outputs if cli_outputs is not None else metadata_outputs,
        validity=cli_validity if cli_validity is not None else metadata_validity,
        validation=cli_validation if cli_validation is not None else metadata_validation,
        uncertainty=cli_uncertainty if cli_uncertainty is not None else metadata_uncertainty,
        derivatives=cli_derivatives if cli_derivatives is not None else metadata_derivatives,
        created_at=created_at,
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
