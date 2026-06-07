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

function compileWasm(eshkolRun, source, wasmPath) {
  const compile = spawnSync(eshkolRun, ["--wasm", source, "-o", wasmPath], {
    encoding: "utf8",
    stdio: ["ignore", "pipe", "pipe"],
  });
  if (compile.status !== 0) {
    throw new Error(`eshkol-run --wasm failed for ${source}\n${compile.stdout}\n${compile.stderr}`);
  }
}

function countChangedBytes(left, right) {
  assert.equal(left.length, right.length);
  let changed = 0;
  for (let index = 0; index < left.length; index += 1) {
    if (left[index] !== right[index]) changed += 1;
  }
  return changed;
}

function assertApproxArray(actual, expected, label) {
  assert.equal(actual.length, expected.length, `${label} length`);
  for (let index = 0; index < actual.length; index += 1) {
    assert.ok(
      Math.abs(actual[index] - expected[index]) < 1e-12,
      `${label}[${index}] expected ${expected[index]}, got ${actual[index]}`,
    );
  }
}

function expectedMagnetarSmoke(sample) {
  const state = sample.inputTensors["magnetar-state-vector"];
  const control = sample.inputTensors["closure-control-vector"];
  const [radius, density, pressure, magnetic, temperature, alpha, beta, phase] = state;
  const [dt, dx, coupling, damping] = control;
  return {
    update: [
      dt * (density + pressure),
      -dt * magnetic,
      dt * coupling * pressure,
      -dt * damping * magnetic,
      dt * temperature,
      dt * (alpha - 1.0),
      dt * beta,
      dt * (phase + (0.0 * radius) + (0.0 * dx)),
    ],
    residual: [(damping * magnetic) + (coupling * pressure)],
  };
}

async function main() {
  const args = parseArgs(process.argv.slice(2));
  const helloSource = path.join(args.repoRoot, "examples", "hello.esk");
  const magnetarSource = path.join(args.repoRoot, "examples", "magnetar_closure.esk");
  const metadataPath = path.join(args.repoRoot, "examples", "magnetar_closure.ulg-metadata.json");
  const hostImportsPath = path.join(args.repoRoot, "site", "static", "eshkol-host-imports.js");
  const {
    createEshkolHostImportObject,
    createEshkolTensorMemoryBinding,
    describeEshkolProductionHostImportRequirements,
  } = require(hostImportsPath);
  const tempRoot = fs.mkdtempSync(path.join(os.tmpdir(), "eshkol-host-imports-"));
  const wasmPath = path.join(tempRoot, "hello.wasm");

  compileWasm(args.eshkolRun, helloSource, wasmPath);
  const wasm = fs.readFileSync(wasmPath);
  assert.equal(wasm[0], 0x00);
  assert.equal(wasm[1], 0x61);
  assert.equal(wasm[2], 0x73);
  assert.equal(wasm[3], 0x6d);

  const host = createEshkolHostImportObject({ traceCalls: true });
  assert.equal(Object.prototype.hasOwnProperty.call(host.env, "arena_allocate_tensor_with_header"), false);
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
  const productionHostRequirements = describeEshkolProductionHostImportRequirements();
  assert.equal(productionHostRequirements.schema, "eshkol.ulg.production-host-import-candidate.v0");
  assert.equal(productionHostRequirements.status, "production-candidate-runtime-imports-implemented");
  assert.equal(productionHostRequirements.runtimeScope, "production-candidate-host-imports");
  assert.equal(productionHostRequirements.implementationStatus, "production-candidate-runtime-imports-present");
  assert.equal(productionHostRequirements.runtimeSmokeStubsAllowed, false);
  assert.deepEqual(productionHostRequirements.tensorMemoryImports, ["ulg_read_f64", "ulg_write_f64"]);
  assert.ok(productionHostRequirements.requiredNonStubImports.includes("arena_allocate_tensor_with_header"));
  assert.ok(productionHostRequirements.readinessRequires.includes("non-stub-host-runtime-imports"));
  assert.ok(productionHostRequirements.readinessRequires.includes("full-physics-validation-pass"));
  assert.deepEqual(productionHostRequirements.blockedBy, ["full-physics-validation-not-run"]);
  assert.deepEqual(
    descriptorBinding.productionHandlerBoundary.hostImports.productionCandidate,
    productionHostRequirements,
  );
  productionHostRequirements.tensorMemoryImports.push("mutation-check");
  assert.deepEqual(describeEshkolProductionHostImportRequirements().tensorMemoryImports, [
    "ulg_read_f64",
    "ulg_write_f64",
  ]);
  const linearMemoryBinding = descriptorBinding.closureTensorRuntimeContract.linearMemoryBinding;
  const sample = descriptorBinding.ulgInterpolationTable.samples[0];
  const tensorBinding = createEshkolTensorMemoryBinding(host.memory, linearMemoryBinding);
  assert.equal(tensorBinding.descriptorFor("magnetar-state-vector").byteOffset, 131072);
  assert.equal(tensorBinding.descriptorFor("closure-control-vector").byteLength, 32);
  assert.equal(tensorBinding.descriptorFor("magnetar-closure-update").consumedByEntryExport, true);
  assert.equal(linearMemoryBinding.entryExportOffsetProbe.status, "runtime-smoke-passed");
  assert.deepEqual(linearMemoryBinding.entryExportOffsetProbe.entrySignature.parameters, ["i32", "i32"]);
  assert.deepEqual(linearMemoryBinding.entryExportOffsetProbe.entrySignature.results, ["i32"]);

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
  overclaimBinding.scientificValidation = true;
  assert.throws(
    () => createEshkolTensorMemoryBinding(host.memory, overclaimBinding),
    /must not claim physics validation/,
  );

  const magnetarWasmPath = path.join(tempRoot, "magnetar_closure.wasm");
  compileWasm(args.eshkolRun, magnetarSource, magnetarWasmPath);
  const magnetarWasm = fs.readFileSync(magnetarWasmPath);
  const expectedSmoke = expectedMagnetarSmoke(sample);

  const runMagnetarSmoke = async (entryArgs) => {
    const smokeHost = createEshkolHostImportObject({ traceCalls: true, runtimeSmokeStubs: true });
    const { instance: smokeInstance } = await WebAssembly.instantiate(magnetarWasm, smokeHost.importObject);
    assert.equal(typeof smokeInstance.exports.main, "function");
    assert.equal(smokeInstance.exports.main.length, 2);
    const smokeBinding = createEshkolTensorMemoryBinding(smokeHost.memory, linearMemoryBinding);
    smokeBinding.writeTensor("magnetar-state-vector", sample.inputTensors["magnetar-state-vector"]);
    smokeBinding.writeTensor("closure-control-vector", sample.inputTensors["closure-control-vector"]);
    smokeBinding.fillTensor("magnetar-closure-update", 0);
    smokeBinding.fillTensor("closure-residual", 0);

    const { baseOffset, totalByteLength } = linearMemoryBinding.memoryImport;
    const before = new Uint8Array(smokeHost.memory.buffer, baseOffset, totalByteLength).slice();
    const result = smokeInstance.exports.main(...entryArgs);
    const after = new Uint8Array(smokeHost.memory.buffer, baseOffset, totalByteLength).slice();
    return {
      result,
      output: smokeHost.getOutput(),
      changedBytesInTensorRange: countChangedBytes(before, after),
      update: smokeBinding.readTensor("magnetar-closure-update"),
      residual: smokeBinding.readTensor("closure-residual"),
      callNames: smokeHost.calls.map((entry) => entry.name),
    };
  };

  const offsetArgRun = await runMagnetarSmoke([131072, 131136]);
  assert.equal(offsetArgRun.result, 0);
  assert.equal(offsetArgRun.output, "");
  assert.equal(offsetArgRun.changedBytesInTensorRange, 64);
  assertApproxArray(offsetArgRun.update, expectedSmoke.update, "magnetar update");
  assertApproxArray(offsetArgRun.residual, expectedSmoke.residual, "magnetar residual");
  assert.equal(offsetArgRun.callNames.filter((name) => name === "ulg_read_f64").length, 12);
  assert.equal(offsetArgRun.callNames.filter((name) => name === "ulg_write_f64").length, 9);

  const productionCandidateHost = createEshkolHostImportObject({
    traceCalls: true,
    productionCandidateRuntimeImports: true,
  });
  assert.equal(productionCandidateHost.runtimeScope, "production-candidate-host-imports");
  assert.equal(productionCandidateHost.implementationStatus, "production-candidate-runtime-imports-present");
  const { instance: productionCandidateInstance } = await WebAssembly.instantiate(
    magnetarWasm,
    productionCandidateHost.importObject,
  );
  const productionCandidateBinding = createEshkolTensorMemoryBinding(
    productionCandidateHost.memory,
    linearMemoryBinding,
  );
  productionCandidateBinding.writeTensor("magnetar-state-vector", sample.inputTensors["magnetar-state-vector"]);
  productionCandidateBinding.writeTensor("closure-control-vector", sample.inputTensors["closure-control-vector"]);
  productionCandidateBinding.fillTensor("magnetar-closure-update", 0);
  productionCandidateBinding.fillTensor("closure-residual", 0);
  const productionCandidateRange = linearMemoryBinding.memoryImport;
  const productionCandidateBefore = new Uint8Array(
    productionCandidateHost.memory.buffer,
    productionCandidateRange.baseOffset,
    productionCandidateRange.totalByteLength,
  ).slice();
  assert.equal(productionCandidateInstance.exports.main(131072, 131136), 0);
  const productionCandidateAfter = new Uint8Array(
    productionCandidateHost.memory.buffer,
    productionCandidateRange.baseOffset,
    productionCandidateRange.totalByteLength,
  ).slice();
  assert.equal(productionCandidateHost.getOutput(), "");
  const productionCandidateChangedBytes = countChangedBytes(productionCandidateBefore, productionCandidateAfter);
  assertApproxArray(
    productionCandidateBinding.readTensor("magnetar-closure-update"),
    expectedSmoke.update,
    "production candidate magnetar update",
  );
  assertApproxArray(
    productionCandidateBinding.readTensor("closure-residual"),
    expectedSmoke.residual,
    "production candidate magnetar residual",
  );
  const productionCandidateCallNames = productionCandidateHost.calls.map((entry) => entry.name);
  assert.equal(productionCandidateCallNames.filter((name) => name === "ulg_read_f64").length, 12);
  assert.equal(productionCandidateCallNames.filter((name) => name === "ulg_write_f64").length, 9);
  const productionCandidateProbe =
    descriptorBinding.productionHandlerBoundary.productionCandidateRuntimeProbe;
  assert.equal(productionCandidateProbe.schema, "eshkol.ulg.production-candidate-runtime-probe.v0");
  assert.equal(productionCandidateProbe.status, "production-candidate-runtime-smoke-passed");
  assert.equal(productionCandidateProbe.runtimeScope, productionCandidateHost.runtimeScope);
  assert.equal(productionCandidateProbe.implementationStatus, productionCandidateHost.implementationStatus);
  assert.equal(
    productionCandidateProbe.executionClaim,
    "production-candidate-host-import-runtime-smoke-only",
  );
  assert.deepEqual(productionCandidateProbe.entryArgs, [131072, 131136]);
  assert.equal(productionCandidateProbe.expectedEntryResult, 0);
  assert.equal(productionCandidateProbe.hostImportOptions.productionCandidateRuntimeImports, true);
  assert.equal(productionCandidateProbe.hostImportOptions.runtimeSmokeStubs, false);
  assert.equal(productionCandidateProbe.changedBytesInDeclaredTensorRange, productionCandidateChangedBytes);
  assert.equal(productionCandidateProbe.outputTensorsProducedByEntryExport, true);
  assert.equal(productionCandidateProbe.hostImportCallCounts.ulg_read_f64, 12);
  assert.equal(productionCandidateProbe.hostImportCallCounts.ulg_write_f64, 9);
  assertApproxArray(
    productionCandidateProbe.expectedOutputTensors["magnetar-closure-update"],
    expectedSmoke.update,
    "production candidate probe update",
  );
  assertApproxArray(
    productionCandidateProbe.expectedOutputTensors["closure-residual"],
    expectedSmoke.residual,
    "production candidate probe residual",
  );
  assert.equal(productionCandidateProbe.productionHandlerReady, true);
  assert.equal(productionCandidateProbe.productionHandlerRuntimeExecution, true);
  assert.equal(productionCandidateProbe.scientificValidation, false);
  assert.equal(productionCandidateProbe.fullPhysicsValidation, false);

  console.log("PASS");
}

main().catch((error) => {
  console.error(`FAIL: ${error.message || error}`);
  process.exit(1);
});
