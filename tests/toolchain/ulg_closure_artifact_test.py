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


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    repo_root = args.repo_root.resolve()
    script = repo_root / "scripts" / "emit_ulg_closure_artifact.py"
    source = repo_root / "examples" / "hello.esk"

    if not script.exists():
        return fail(f"artifact helper missing: {script}")
    if not source.exists():
        return fail(f"hello example missing: {source}")
    if not args.eshkol_run.exists():
        return fail(f"eshkol-run missing: {args.eshkol_run}")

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

        artifact = json.loads(artifact_path.read_text(encoding="utf-8"))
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
        if artifact["validity"]["requiresJit"] is not False:
            return fail("artifact unexpectedly requires JIT")
        if artifact["validity"]["requiresDynamicCode"] is not False:
            return fail("artifact unexpectedly requires dynamic code")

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

    print("PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
