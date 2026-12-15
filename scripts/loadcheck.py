"""A small load check: several people use the busiest screens at once, and the timings are shown.

Run it against a test copy, never a live gym: it signs in repeatedly and reads a lot.
    GYMFLOW_URL=http://127.0.0.1:5173 GYMFLOW_EMAIL=owner@example.com GYMFLOW_PASSWORD=... \\
        python scripts/loadcheck.py [users=20] [rounds=10]

It reads only; it changes nothing. It exits with 1 if any request fails or the slowest 5% of
requests take longer than 1.5 seconds.
"""

import http.cookiejar
import json
import os
import statistics
import sys
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

BASE = os.environ.get("GYMFLOW_URL", "http://127.0.0.1:5173").rstrip("/")
EMAIL = os.environ["GYMFLOW_EMAIL"]
PASSWORD = os.environ["GYMFLOW_PASSWORD"]
USERS = int(sys.argv[1]) if len(sys.argv) > 1 else 20
ROUNDS = int(sys.argv[2]) if len(sys.argv) > 2 else 10
SLOW_P95 = 1.5


def session():
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    return opener


def call(opener, path, body=None):
    request = urllib.request.Request(
        BASE + "/api/v1" + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "Origin": BASE},
    )
    started = time.perf_counter()
    with opener.open(request, timeout=30) as response:
        payload = json.loads(response.read() or "null")
    return payload, time.perf_counter() - started


def one_person(_):
    opener = session()
    _, took = call(opener, "/auth/login", {"email": EMAIL, "password": PASSWORD})
    timings = [("login", took)]
    me, took = call(opener, "/auth/me")
    gym = me["data"]["gyms"][0]["tenant"]["id"]
    branch = call(opener, f"/tenants/{gym}/branches")[0]["data"][0]["id"]
    screens = {
        "dashboard": f"/tenants/{gym}/attendance/summary?branch_id={branch}",
        "members": f"/tenants/{gym}/members?page_size=20",
        "renewals": f"/tenants/{gym}/renewals?page_size=20",
        "dues": f"/tenants/{gym}/billing/dues?page_size=20",
        "timetable": f"/tenants/{gym}/branches/{branch}/class-sessions?days=7",
    }
    failures = 0
    for _round in range(ROUNDS):
        for name, path in screens.items():
            try:
                _, took = call(opener, path)
                timings.append((name, took))
            except Exception:
                failures += 1
    return timings, failures


started = time.perf_counter()
with ThreadPoolExecutor(max_workers=USERS) as pool:
    results = list(pool.map(one_person, range(USERS)))
elapsed = time.perf_counter() - started

by_name: dict[str, list[float]] = {}
failures = sum(f for _, f in results)
for timings, _ in results:
    for name, took in timings:
        by_name.setdefault(name, []).append(took)

everything = sorted(t for values in by_name.values() for t in values)
p95 = everything[int(len(everything) * 0.95) - 1]
print(f"{USERS} people at once, {len(everything)} requests in {elapsed:.1f}s, {failures} failed")
for name, values in by_name.items():
    values.sort()
    p = values[max(int(len(values) * 0.95) - 1, 0)]
    print(f"  {name:10} median {statistics.median(values) * 1000:6.0f} ms   p95 {p * 1000:6.0f} ms")
print(f"  all        p95 {p95 * 1000:6.0f} ms (limit {SLOW_P95 * 1000:.0f} ms)")
sys.exit(1 if failures or p95 > SLOW_P95 else 0)
