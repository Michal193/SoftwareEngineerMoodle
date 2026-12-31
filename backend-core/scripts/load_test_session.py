"""Basic load test + session-expiry check for #261 (US 104), run from backend-core/.

    python scripts/load_test_session.py [--requests 400] [--concurrency 20] [--latency-ms 80]

What it does (everything is LOCAL; it never talks to the real, shared Supabase project and it
never logs in, so no account can be locked):
  1. starts a stand-in for Supabase (auth + profiles + security log) that answers after a fixed
     delay, like a real network round trip;
  2. starts the real backend-core (uvicorn) pointed at that stand-in;
  3. sends GET /api/core/me/role with a valid token many times in parallel, once with the
     session cache OFF (before #258) and once ON (after #258), and prints p50 / p95 / throughput /
     error rate for both;
  4. checks session termination: a token older than the maximum age gets HTTP 401 even though
     the stand-in (the "provider") would still accept it and even though it sits in the cache.

The numbers measure OUR code's overhead per request against a fixed provider delay. They are not
a measurement of the real Supabase and must be described that way.
"""
import argparse
import base64
import json
import os
import socket
import statistics
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx

BACKEND_DIR = Path(__file__).resolve().parent.parent
UID = "11111111-2222-3333-4444-555555555555"
URL = "/api/core/me/role"


def make_token(age_seconds: float = 5, lifetime: float = 3600) -> str:
    """An unsigned JWT-shaped token. Only the stand-in provider sees it, and it accepts anything."""
    def part(data):
        return base64.urlsafe_b64encode(json.dumps(data).encode()).decode().rstrip("=")
    now = int(time.time())
    return f"{part({'alg': 'none'})}.{part({'iat': now - int(age_seconds), 'exp': now + int(lifetime)})}.x"


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def start_provider(latency: float):
    calls = {"auth": 0, "profiles": 0, "log": 0}
    lock = threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body=None):
            data = b"" if body is None else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            time.sleep(latency)
            kind = "auth" if self.path.startswith("/auth/v1/user") else "profiles"
            with lock:
                calls[kind] += 1
            self._send(200, {"id": UID} if kind == "auth" else [{"role": "admin", "status": "active"}])

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            with lock:
                calls["log"] += 1
            self._send(200, True)  # log_unauthorized_access() returns true

    server = ThreadingHTTPServer(("127.0.0.1", free_port()), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, calls


def start_backend(provider_url: str, **extra_env):
    port = free_port()
    env = {**os.environ, "SUPABASE_URL": provider_url, "SUPABASE_KEY": "stand-in-anon-key",
           "BACKUP_SCHEDULE_ENABLED": "false", **{k: str(v) for k, v in extra_env.items()}}
    process = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(port), "--log-level", "warning"],
        cwd=BACKEND_DIR, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(f"{base}/health", timeout=1).status_code == 200:
                return process, base
        except httpx.HTTPError:
            time.sleep(0.2)
    process.kill()
    raise SystemExit("backend-core did not start (is uvicorn installed?)")


def percentile(values, p):
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, int(round(p / 100 * (len(ordered) - 1))))]


def run_load(base: str, requests: int, concurrency: int):
    token = make_token()
    headers = {"Authorization": f"Bearer {token}"}
    latencies, errors = [], 0
    lock = threading.Lock()

    def worker(count):
        nonlocal errors
        with httpx.Client(base_url=base, timeout=15) as client:
            for _ in range(count):
                started = time.perf_counter()
                try:
                    ok = client.get(URL, headers=headers).status_code == 200
                except httpx.HTTPError:
                    ok = False
                elapsed = (time.perf_counter() - started) * 1000
                with lock:
                    latencies.append(elapsed)
                    errors += 0 if ok else 1

    per_worker = requests // concurrency
    started = time.perf_counter()
    with ThreadPoolExecutor(concurrency) as pool:
        for _ in range(concurrency):
            pool.submit(worker, per_worker)
    total = time.perf_counter() - started
    done = per_worker * concurrency
    return {"requests": done, "p50_ms": round(percentile(latencies, 50), 1), "p95_ms": round(percentile(latencies, 95), 1),
            "mean_ms": round(statistics.fmean(latencies), 1), "req_per_s": round(done / total, 1),
            "errors": errors, "error_rate_pct": round(100 * errors / done, 2)}


def scenario(name, requests, concurrency, latency, **env):
    provider, calls = start_provider(latency)
    process, base = start_backend(f"http://127.0.0.1:{provider.server_port}", **env)
    try:
        run_load(base, concurrency * 2, concurrency)            # warm-up, not counted
        calls.update(auth=0, profiles=0, log=0)
        result = run_load(base, requests, concurrency)
        result["provider_auth_calls"] = calls["auth"]
        result["provider_profile_calls"] = calls["profiles"]
    finally:
        process.kill()
        provider.shutdown()
    return {"scenario": name, **result}


def check_expiry(latency):
    """Returns a list of (check, passed, detail)."""
    results = []
    provider, calls = start_provider(latency)
    process, base = start_backend(f"http://127.0.0.1:{provider.server_port}", ACCESS_TOKEN_MAX_AGE_SECONDS=3)
    try:
        with httpx.Client(base_url=base, timeout=10) as client:
            token = make_token(age_seconds=0)
            auth = {"Authorization": f"Bearer {token}"}
            first = client.get(URL, headers=auth).status_code
            second = client.get(URL, headers=auth).status_code          # now sits in the cache
            results.append(("fresh token accepted (and cached)", first == 200 and second == 200, f"{first}, {second}"))
            time.sleep(4.5)                                                # older than the 3 s test limit
            after = client.get(URL, headers=auth)
            results.append(("same token after it passed the maximum age -> 401 although cached and provider says yes",
                            after.status_code == 401, str(after.status_code)))
            before = calls["auth"]
            old = client.get(URL, headers={"Authorization": f"Bearer {make_token(age_seconds=60)}"})
            results.append(("token already too old -> 401 without asking the provider",
                            old.status_code == 401 and calls["auth"] == before, f"{old.status_code}, provider calls +{calls['auth'] - before}"))
            none = client.get(URL)
            results.append(("no token -> 401", none.status_code == 401, str(none.status_code)))
    finally:
        process.kill()
        provider.shutdown()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--requests", type=int, default=400)
    parser.add_argument("--concurrency", type=int, default=20)
    parser.add_argument("--latency-ms", type=int, default=80, help="fixed delay of every stand-in provider answer")
    args = parser.parse_args()
    latency = args.latency_ms / 1000

    print(f"requests={args.requests} concurrency={args.concurrency} provider delay={args.latency_ms} ms (stand-in, local)\n")
    runs = [scenario("cache OFF (before #258)", args.requests, args.concurrency, latency, SESSION_CACHE_TTL_SECONDS=0),
            scenario("cache ON, 30 s (after #258)", args.requests, args.concurrency, latency, SESSION_CACHE_TTL_SECONDS=30)]
    columns = ["scenario", "requests", "p50_ms", "p95_ms", "mean_ms", "req_per_s", "errors", "error_rate_pct",
               "provider_auth_calls", "provider_profile_calls"]
    print("| " + " | ".join(columns) + " |")
    print("|" + "---|" * len(columns))
    for run in runs:
        print("| " + " | ".join(str(run[c]) for c in columns) + " |")

    print("\nSession expiry checks (maximum age set to 3 s for the test):")
    checks = check_expiry(latency)
    for name, passed, detail in checks:
        print(f"  [{'PASS' if passed else 'FAIL'}] {name} ({detail})")
    return 0 if all(passed for _, passed, _ in checks) and all(r["errors"] == 0 for r in runs) else 1


if __name__ == "__main__":
    sys.exit(main())
