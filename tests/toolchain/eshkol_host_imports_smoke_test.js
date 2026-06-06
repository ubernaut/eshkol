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
  const metadataPath = path.join(args.repoRoot, "examples", "magnetar_closure.ulg-metadata.json");
  const hostImportsPath = path.join(args.repoRoot, "site", "static", "eshkol-host-imports.js");
  const {
    createEshkolHostImportObject,
    createEshkolTensorMemoryBinding,
  } = require(hostImportsPath);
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

  const metadata = JSON.parse(fs.readFileSync(metadataPath, "utf8"));
  const descriptorBinding = metadata.validation.closureDescriptor.descriptorBinding;
  const linearMemoryBinding = descriptorBinding.closureTensorRuntimeContract.linearMemoryBinding;
  const sample = descriptorBinding.ulgInterpolationTable.samples[0];
  const tensorBinding = createEshkolTensorMemoryBinding(host.memory, linearMemoryBinding);
  assert.equal(tensorBinding.descriptorFor("magnetar-state-vector").byteOffset, 131072);
  assert.equal(tensorBinding.descriptorFor("closure-control-vector").byteLength, 32);
  assert.equal(tensorBinding.descriptorFor("magnetar-closure-update").consumedByEntryExport, false);

  tensorBinding.writeTensor("magnetar-state-vector", sample.inputTensors["magnetar-state-vector"]);
  tensorBinding.writeTensor("closure-control-vector", sample.inputTensors["closure-control-vector"]);
  assert.deepEqual(
    tensorBinding.readTensor("magnetar-state-vector"),
    sample.inputTensors["magnetar-state-vector"],
  );
  assert.deepEqual(
    tensorBinding.readTensor("closure-control-vector"),
    sample.inputTensors["closure-control-vector"],
  );
  tensorBinding.fillTensor("magnetar-closure-update", 0);
  tensorBinding.fillTensor("closure-residual", 0);
  assert.deepEqual(tensorBinding.readTensor("magnetar-closure-update"), Array(8).fill(0));
  assert.deepEqual(tensorBinding.readTensor("closure-residual"), [0]);
  tensorBinding.writeTensor("magnetar-closure-update", sample.outputTensors["magnetar-closure-update"]);
  tensorBinding.writeTensor("closure-residual", sample.outputTensors["closure-residual"]);
  assert.deepEqual(
    tensorBinding.readTensor("magnetar-closure-update"),
    sample.outputTensors["magnetar-closure-update"],
  );
  assert.deepEqual(tensorBinding.readTensor("closure-residual"), sample.outputTensors["closure-residual"]);
  assert.throws(
    () => tensorBinding.writeTensor("closure-control-vector", [1, 2]),
    /expected 4 values/,
  );

  const overclaimBinding = JSON.parse(JSON.stringify(linearMemoryBinding));
  overclaimBinding.entryExportConsumesOffsets = true;
  assert.throws(
    () => createEshkolTensorMemoryBinding(host.memory, overclaimBinding),
    /must not claim entry-export consumption/,
  );

  console.log("PASS");
}

main().catch((error) => {
  console.error(`FAIL: ${error.message || error}`);
  process.exit(1);
});
