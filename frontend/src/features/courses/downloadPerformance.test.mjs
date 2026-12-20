import { createServer } from "node:http";
import { performance } from "node:perf_hooks";

const MAX_BYTES = 20 * 1024 * 1024;
const ITERATIONS = 20;
const LOCAL_SIZES = [
  { label: "1 MiB", bytes: 1 * 1024 * 1024 },
  { label: "10 MiB", bytes: 10 * 1024 * 1024 },
  { label: "20 MiB", bytes: 20 * 1024 * 1024 },
];
const liveMode = process.argv.includes("--live");

function percentile95(samples) {
  const sorted = [...samples].sort((a, b) => a - b);
  return sorted[Math.ceil(sorted.length * 0.95) - 1];
}

function assertSize(sizeBytes, description) {
  if (sizeBytes > MAX_BYTES) {
    throw new Error(`${description} is larger than the 20 MiB limit.`);
  }
}

async function consume(response) {
  if (!response.ok) {
    throw new Error(`HTTP ${response.status} ${response.statusText}`);
  }

  const headerSize = Number(response.headers.get("content-length"));
  if (Number.isFinite(headerSize) && headerSize > 0) {
    assertSize(headerSize, "Response");
  }

  const bytes = await response.arrayBuffer();
  assertSize(bytes.byteLength, "Downloaded payload");
  return bytes.byteLength;
}

function printResults(results) {
  console.log("\nDownload performance (p95 target: < 2000 ms)");
  console.log("| Mode | Payload | Runs | p95 (ms) | Max (ms) | Result |");
  console.log("|---|---:|---:|---:|---:|---|");
  for (const result of results) {
    console.log(
      `| ${result.mode} | ${result.payload} | ${result.samples.length} | ${result.p95.toFixed(1)} | ${result.max.toFixed(1)} | ${result.passed ? "PASS" : "FAIL"} |`
    );
  }
}

async function runLocalBenchmarks() {
  let payload = Buffer.alloc(MAX_BYTES, 0x61);
  const server = createServer((request, response) => {
    const requestUrl = new URL(request.url, "http://localhost");
    const requestedBytes = Number(requestUrl.searchParams.get("bytes"));
    if (
      request.method !== "GET" ||
      requestUrl.pathname !== "/download" ||
      !Number.isInteger(requestedBytes) ||
      requestedBytes < 1 ||
      requestedBytes > MAX_BYTES
    ) {
      response.writeHead(400).end("Invalid local benchmark request");
      return;
    }
    response.writeHead(200, {
      "Content-Type": "application/octet-stream",
      "Content-Length": requestedBytes,
    });
    response.end(payload.subarray(0, requestedBytes));
  });

  await new Promise((resolve, reject) => {
    server.once("error", reject);
    server.listen(0, "127.0.0.1", resolve);
  });

  try {
    const address = server.address();
    const results = [];
    for (const size of LOCAL_SIZES) {
      const samples = [];
      for (let iteration = 0; iteration < ITERATIONS; iteration += 1) {
        const startedAt = performance.now();
        const response = await fetch(
          `http://127.0.0.1:${address.port}/download?bytes=${size.bytes}`
        );
        const receivedBytes = await consume(response);
        if (receivedBytes !== size.bytes) {
          throw new Error(
            `Local fixture sent ${receivedBytes} bytes; expected ${size.bytes}.`
          );
        }
        samples.push(performance.now() - startedAt);
      }
      const p95 = percentile95(samples);
      results.push({
        mode: "local/mock",
        payload: size.label,
        samples,
        p95,
        max: Math.max(...samples),
        passed: p95 < 2000,
      });
    }
    return results;
  } finally {
    payload = null;
    await new Promise((resolve, reject) => {
      server.close((error) => (error ? reject(error) : resolve()));
    });
  }
}

async function runLiveBenchmark() {
  const courseId = process.env.COURSE_ID;
  const materialId = process.env.MATERIAL_ID;
  const coursesService =
    process.env.COURSES_SERVICE_URL ||
    process.env.VITE_COURSES_API_URL ||
    "http://localhost:8001";

  if (!courseId || !materialId) {
    throw new Error(
      "Live mode requires COURSE_ID and MATERIAL_ID environment variables. Optional: COURSES_SERVICE_URL and COURSE_DOWNLOAD_AUTH_TOKEN."
    );
  }

  const endpoint = new URL(
    `/api/courses/${encodeURIComponent(courseId)}/materials/${encodeURIComponent(materialId)}/download`,
    coursesService
  );
  const headers = process.env.COURSE_DOWNLOAD_AUTH_TOKEN
    ? { Authorization: `Bearer ${process.env.COURSE_DOWNLOAD_AUTH_TOKEN}` }
    : {};
  const samples = [];
  let payloadBytes = 0;

  for (let iteration = 0; iteration < ITERATIONS; iteration += 1) {
    const startedAt = performance.now();
    const response = await fetch(endpoint, { headers });
    if (!response.ok) {
      throw new Error(`Download endpoint returned HTTP ${response.status}.`);
    }

    const contentType = response.headers.get("content-type") || "";
    if (contentType.includes("application/json")) {
      const downloadInfo = await response.json();
      if (Number.isFinite(Number(downloadInfo.file_size_bytes))) {
        assertSize(Number(downloadInfo.file_size_bytes), "Material");
      }
      if (!downloadInfo.download_url) {
        throw new Error("Download response did not include download_url.");
      }
      const fileResponse = await fetch(downloadInfo.download_url);
      payloadBytes = await consume(fileResponse);
    } else {
      payloadBytes = await consume(response);
    }

    samples.push(performance.now() - startedAt);
  }

  const p95 = percentile95(samples);
  return [{
    mode: "live service",
    payload: `${(payloadBytes / (1024 * 1024)).toFixed(2)} MiB`,
    samples,
    p95,
    max: Math.max(...samples),
    passed: p95 < 2000,
  }];
}

try {
  const results = liveMode
    ? await runLiveBenchmark()
    : await runLocalBenchmarks();
  printResults(results);
  if (results.some((result) => !result.passed)) {
    process.exitCode = 1;
  }
  if (!liveMode) {
    console.log(
      "\nFor the live endpoint, set COURSE_ID and MATERIAL_ID (and optionally COURSE_DOWNLOAD_AUTH_TOKEN / COURSES_SERVICE_URL), then rerun with --live. Local fixture timings do not represent service or storage latency."
    );
  }
} catch (error) {
  console.error(`Performance test failed: ${error.message}`);
  process.exitCode = 1;
}
