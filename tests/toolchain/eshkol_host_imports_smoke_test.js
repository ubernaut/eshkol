#!/usr/bin/env node
"use strict";

const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");
const { spawnSync } = require("node:child_process");
const assert = require("node:assert/strict");

function parseArgs(argv) {
  const args = {
    repoRoot: path.resolve(__dirname, "../.."),
    eshkolRun: null,
  };
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    if (arg === "--repo-root") {
      args.repoRoot = path.resolve(argv[index + 1]);
      index += 1;
    } else if (arg === "--eshkol-run") {
      args.eshkolRun = path.resolve(argv[index + 1]);
      index += 1;
    } else {
      throw new Error(`unknown argument: ${arg}`);
    }
  }
  if (!args.eshkolRun) throw new Error("--eshkol-run is required");
  return args;
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const source = path.join(args.repoRoot, "examples", "hello.esk");
  const hostImportsPath = path.join(args.repoRoot, "site", "static", "eshkol-host-imports.js");
  const { createEshkolHostImportObject } = require(hostImportsPath);
  const tempRoot = fs.mkdtempSync(path.join(os.tmpdir(), "eshkol-host-imports-"));
  const wasmPath = path.join(tempRoot, "hello.wasm");

  const compile = spawnSync(args.eshkolRun, ["--wasm", source, "-o", wasmPath], {
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  });
  if (compile.status !== 0) {
    throw new Error(`eshkol-run --wasm failed\n${compile.stdout}\n${compile.stderr}`);
  }
  const wasm = fs.readFileSync(wasmPath);
  assert.equal(wasm[0], 0x00);
  assert.equal(wasm[1], 0x61);
  assert.equal(wasm[2], 0x73);
  assert.equal(wasm[3], 0x6d);

  const host = createEshkolHostImportObject({ traceCalls: true });
  const { instance } = await WebAssembly.instantiate(wasm, host.importObject);
  assert.equal(typeof instance.exports.main, "function");
  const result = instance.exports.main(0, 0);
  assert.equal(result, 0);
  const callNames = host.calls.map((entry) => entry.name);
  assert.ok(callNames.includes("eshkol_runtime_init"));
  assert.ok(callNames.includes("__eshkol_lib_init__"));
  assert.ok(callNames.includes("eshkol_display_value"));
  assert.ok(callNames.includes("fputc"));
  assert.equal(host.getOutput(), "1048560\n1048544\n");

  console.log("PASS");
}

main().catch((error) => {
  console.error(`FAIL: ${error.message || error}`);
  process.exit(1);
});
