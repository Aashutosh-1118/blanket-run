"""Fire many volunteers at the same bundle at the same moment. Exactly one should win.

Usage:  python scripts/race.py http://localhost:3000
        python scripts/race.py https://YOUR-API-ID.execute-api.REGION.amazonaws.com
Needs no extra packages.
"""
import json
import sys
import threading
import urllib.error
import urllib.request


def call(base, method, path, body=None):
    req = urllib.request.Request(
        base.rstrip("/") + path,
        data=None if body is None else json.dumps(body).encode(),
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def main(base, n=20):
    _, bundle = call(base, "POST", "/bundles", {"collection_point": "Race test", "item": "blanket", "qty": 2})
    _, need = call(base, "POST", "/needs", {"shelter": "Race shelter", "item": "blanket", "requested": 50})
    print(f"Bundle {bundle['id']} (2 blankets). {n} volunteers will claim it at the same moment...\n")

    results = []
    gate = threading.Barrier(n)

    def worker(i):
        name = f"Volunteer {i + 1:02d}"
        gate.wait()  # everyone fires together
        try:
            code, data = call(base, "POST", f"/bundles/{bundle['id']}/claim", {"need_id": need["id"], "volunteer": name})
            results.append((name, code, data.get("error", "claimed")))
        except Exception as err:  # network problem, not a claim result
            results.append((name, 0, f"network error: {err}"))

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    [t.start() for t in threads]
    [t.join() for t in threads]

    for name, code, msg in sorted(results):
        print(f"{name}  {code}  {msg}")
    winners = [r for r in results if r[1] == 200]
    _, state = call(base, "GET", "/state")
    reserved = next(x for x in state["needs"] if x["id"] == need["id"])["reserved"]
    rejected = [r for r in results if r[1] == 409]
    errors = [r for r in results if r[1] not in (200, 409)]
    print(f"\nWinners: {len(winners)}   Rejected: {len(rejected)}   Errors: {len(errors)}   Shelter reserved: {reserved} (should be 2)")
    ok = len(winners) == 1 and reserved == 2 and not errors
    print("PASS: exactly one volunteer got the bundle." if ok else "FAIL: stock is inconsistent!")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://localhost:3000")