import { createServer } from "node:http";
import { performance } from "node:perf_hooks";

const CONCURRENCY_TIERS = [100, 500, 1000];
const TARGET_P95_MS = 2000;

function percentile(samples, p) {
  const sorted = [...samples].sort((a, b) => a - b);
  const index = Math.min(sorted.length - 1, Math.max(0, Math.ceil(sorted.length * p) - 1));
  return sorted[index];
}

function buildSampleTasks(count) {
  return Array.from({ length: count }, (_, i) => ({
    id: `task-${i + 1}`,
    title: `Assignment ${i + 1}`,
    course_id: `CS${300 + (i % 5)}`,
    status: i % 7 === 0 ? "completed" : "pending",
    due_date: new Date(Date.UTC(2027, 0, 1 + (i % 28))).toISOString(),
  }));
}

async function runHttpTier(baseUrl, concurrency) {
  const latencies = [];
  let errors = 0;

  await Promise.all(
    Array.from({ length: concurrency }, async (_, idx) => {
      const start = performance.now();
      try {
        const params = new URLSearchParams({ open_only: "true", course_id: `CS${300 + (idx % 5)}` });
        const res = await fetch(`${baseUrl}/api/analytics/tasks?${params}`);
        if (!res.ok) errors += 1;
        else await res.arrayBuffer();
      } catch {
        errors += 1;
      } finally {
        latencies.push(performance.now() - start);
      }
    })
  );

  const p95 = percentile(latencies, 0.95);
  const p99 = percentile(latencies, 0.99);
  const max = Math.max(...latencies);
  const errorRate = (errors / concurrency) * 100;
  return { concurrency, p95, p99, max, errorRate, passed: errors === 0 && p95 < TARGET_P95_MS };
}

function benchmarkClientSort(taskCount) {
  const tasks = buildSampleTasks(taskCount);
  const start = performance.now();
  const openSorted = tasks.filter((t) => t.status !== "completed").sort((a, b) => a.due_date.localeCompare(b.due_date));
  return { count: openSorted.length, elapsedMs: performance.now() - start };
}

function benchmarkAverageCalculation(taskCount) {
  const tasks = buildSampleTasks(taskCount);
  const start = performance.now();
  const pending = tasks.filter((t) => t.status !== "completed");
  const avgPerCourse = pending.length / 5;
  return { count: pending.length, avgPerCourse, elapsedMs: performance.now() - start };
}

async function main() {
  const sampleTasks = buildSampleTasks(250);
  const server = createServer((req, res) => {
    const url = new URL(req.url ?? "/", "http://127.0.0.1");
    if (req.method === "GET" && url.pathname === "/api/analytics/tasks") {
      const body = JSON.stringify(sampleTasks);
      res.writeHead(200, { "Content-Type": "application/json", "Content-Length": Buffer.byteLength(body) });
      res.end(body);
      return;
    }
    res.writeHead(404);
    res.end();
  });

  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address();
  const baseUrl = `http://127.0.0.1:${port}`;

  try {
    console.log(`\nDashboard load benchmark (p95 target: < ${TARGET_P95_MS} ms)`);
    console.log("| Concurrency | p95 (ms) | p99 (ms) | Max (ms) | Error % | Result |");
    console.log("|---:|---:|---:|---:|---:|---|");
    let allPassed = true;
    for (const tier of CONCURRENCY_TIERS) {
      const r = await runHttpTier(baseUrl, tier);
      allPassed = allPassed && r.passed;
      console.log(`| ${r.concurrency} | ${r.p95.toFixed(1)} | ${r.p99.toFixed(1)} | ${r.max.toFixed(1)} | ${r.errorRate.toFixed(1)}% | ${r.passed ? "PASS" : "FAIL"} |`);
    }
    const sortBench = benchmarkClientSort(1000);
    const avgBench = benchmarkAverageCalculation(1000);
    console.log(`\nClient filter/sort (1,000 tasks -> ${sortBench.count} open): ${sortBench.elapsedMs.toFixed(2)} ms`);
    console.log(`Average calculation (1,000 tasks): ${avgBench.elapsedMs.toFixed(2)} ms`);
    if (!allPassed || sortBench.elapsedMs >= TARGET_P95_MS || avgBench.elapsedMs >= TARGET_P95_MS) process.exitCode = 1;
  } finally {
    server.close();
  }
}

main();