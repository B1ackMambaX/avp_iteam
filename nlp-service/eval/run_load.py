import json
import re
import math
import os
import sys
import time
import urllib.parse
import urllib.request

from avp_auth import basic_auth_header

BASE = os.environ.get("AVP_BASE", "http://localhost:8080")
PROM = os.environ.get("AVP_PROM", "http://localhost:9090")
OUT = os.environ.get("AVP_REPORT_DIR") or os.path.join(os.path.dirname(os.path.abspath(__file__)), "load")
RUN_QUERY = os.environ.get("AVP_RUN_QUERY", "")   # например maxSeconds=1800
NLP = os.environ.get("AVP_NLP", "http://localhost:8001")
USAGE = """usage: python run_load.py <label> [expected_ops]
  label         - имя файла eval/load/<label>.json; существующий файл не перезаписывается (AVP_OVERWRITE=1 - разрешить)
  expected_ops  - сколько операций ждём на стенде (DEMO + CHAOS, x1 = 12000, x10 = 120000);
                  если не задано - берётся фактическое число демо-операций на стенде"""

def call(path, method="GET"):
    req = urllib.request.Request(BASE + path, b"" if method == "POST" else None,
                                 basic_auth_header("admin"), method=method)
    with urllib.request.urlopen(req, timeout=3600) as r:
        raw = r.read()
    return json.loads(raw) if raw[:1] in (b"{", b"[") else None


def prom_max(query):
    url = PROM + "/api/v1/query?" + urllib.parse.urlencode({"query": query})
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            result = json.load(r)["data"]["result"]
        return max(float(x["value"][1]) for x in result) if result else None
    except Exception:
        return None


def nlp_health():
    """Состояние NLP-сервиса (STRUCTURAL_RULE, CLASSIFY_WINDOW), чтобы в файле было видно, с чем шёл прогон."""
    try:
        with urllib.request.urlopen(NLP + "/health", timeout=10) as r:
            return json.load(r)
    except Exception:
        return {}


def scalars(d):
    return {k: v for k, v in (d or {}).items() if isinstance(v, (int, float, str, bool))}


def check_size(stats, report, expected):
    total = report["total"] + report["chaos"]["total"]
    actual = sum(stats["operationsByStatus"].values())
    if not total or actual != total or (expected is not None and total != expected):
        raise SystemExit(f"STAND SIZE: demo+chaos={total}, all={actual}, expected={expected}. No reset.")
    if stats["contracts"] != int(os.environ.get("AVP_EXPECTED_CONTRACTS", "1000000")):
        raise SystemExit("Unexpected contract count. No reset.")
    return total


def main():
    if len(sys.argv) not in (2, 3):
        print(USAGE)
        sys.exit(2)
    label = sys.argv[1]
    expected = int(sys.argv[2]) if len(sys.argv) == 3 else None
    if not re.fullmatch(r"[a-zA-Z0-9_-]+", label):
        raise SystemExit("Use letters, digits, '-' or '_' for label")
    os.makedirs(OUT, exist_ok=True)
    out_file = os.path.join(OUT, f"{label}.json")
    if os.path.exists(out_file) and os.environ.get("AVP_OVERWRITE") != "1":
        print(f"{out_file} уже есть - выберите другую метку или AVP_OVERWRITE=1")
        sys.exit(2)
    nlp = nlp_health()
    if nlp.get("status") != "ok":
        raise SystemExit("NLP unavailable. No reset.")
    stats_before = call("/api/pipeline/stats")
    before = call("/api/demo/report")
    count = check_size(stats_before, before, expected)
    statuses = stats_before["operationsByStatus"]
    if statuses.get("WAITING_NLP") or statuses.get("PARSED"):
        raise SystemExit("Unfinished pipeline. No reset.")
    if statuses.get("PENDING", 0) not in (0, count):
        raise SystemExit("Partially processed dataset. No reset.")
    print(f"Preflight OK: {count} operations. Running pipeline...", flush=True)

    t0 = time.time()
    if statuses.get("PENDING") != count:
        # Preserve the last result before clearing derived demo data.
        with open(os.path.join(OUT, label + ".before.json"), "x", encoding="utf-8") as f:
            json.dump({"stats": stats_before, "report": before}, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        reset = call("/api/demo/reset", "POST")
        if reset["operations"] != count:
            raise SystemExit("Unexpected reset count. Pipeline not started.")
    reset_s = time.time() - t0

    t1 = time.time()
    run = call("/api/pipeline/run" + ("?" + RUN_QUERY if RUN_QUERY else ""), "POST")
    run_s = time.time() - t1
    finished_at = int(time.time())

    report = call("/api/demo/report")
    w = math.ceil(reset_s + run_s) + 30
    prom = {
        "hikari_pending_max": prom_max(f"max_over_time(hikaricp_connections_pending[{w}s])"),
        "hikari_active_max": prom_max(f"max_over_time(hikaricp_connections_active[{w}s])"),
        "heap_mb_max": prom_max(
            f'max_over_time(sum(jvm_memory_used_bytes{{area="heap"}})[{w}s:15s]) / 1048576'),
        "cpu_max": prom_max(f"max_over_time(process_cpu_usage[{w}s])"),
        "classify_avg_ms": prom_max(
            f'1000 * sum(increase(http_request_duration_seconds_sum{{handler="/classify"}}[{w}s]))'
            f' / sum(increase(http_request_duration_seconds_count{{handler="/classify"}}[{w}s]))'),
    }

    stats = (run or {}).get("stats", {})
    intake = (run or {}).get("intake", 0)

    # Фактический размер стенда: все DEMO- и CHAOS-операции (их и обрабатывает прогон)
    stand_ops = (report or {}).get("total", 0) + ((report or {}).get("chaos") or {}).get("total", 0)

    summary = {
        "label": label,
        "total_ops": stand_ops,
        "expected_ops": expected,
        "structural_rule": nlp.get("structuralRule"),
        "classify_window": nlp.get("classifyWindow"),
        "reset_s": round(reset_s, 1),
        "run_s": round(run_s, 1),
        "ops_per_s": round(intake / run_s, 1) if run_s > 0 else 0,
        "contracts": stats.get("contracts"),
        "started_at": int(t0),
        "finished_at": finished_at,
        **prom
    }

    with open(out_file, "w" if os.environ.get("AVP_OVERWRITE") == "1" else "x", encoding="utf-8") as f:
        json.dump({"summary": summary, "run": run, "report": report}, f,
                  ensure_ascii=False, indent=2)

    print(json.dumps(summary))
    print("run:", json.dumps(scalars(run)))
    print("report:", json.dumps(scalars(report)))
    print("chaos:", json.dumps(scalars((report or {}).get("chaos"))))

    # проверки
    checks = []
    expected_contracts = int(os.environ.get("AVP_EXPECTED_CONTRACTS", "1000000"))

    if stats.get("contracts") != expected_contracts:
        checks.append(f"BASE CORRUPTED: contracts={stats.get('contracts')} (expected {expected_contracts})")

    if expected is not None and stand_ops != expected:
        checks.append(f"STAND SIZE: на стенде {stand_ops} демо-операций, ожидалось {expected} "
                      f"(DEMO_OPERATIONS стенда не совпадает с меткой)")

    if intake != stand_ops:
        checks.append(f"INTAKE {intake} != операций на стенде {stand_ops}")
    if run.get("mapped") != count or run.get("nlpFailed"):
        checks.append("Incomplete mapping or NLP failures")
    if run.get("parser") == "NLP" and run.get("nlpDone") != count:
        checks.append("Incomplete NLP processing")

    for name, part in (("demo", report or {}), ("chaos", (report or {}).get("chaos") or {})):
        if part.get("wrongAutoMapped"):
            checks.append(f"WRONG AUTO ({name}): {part['wrongAutoMapped']}")
        if part.get("notProcessedYet"):
            checks.append(f"NOT PROCESSED ({name}): {part['notProcessedYet']}")

    if (run or {}).get("timedOut"):
        checks.append("TIMED OUT")

    for c in checks:
        print("CHECK FAILED:", c)
    if not checks:
        print("CHECKS OK")

    if run_s < 5 and stand_ops >= 10000:
        print("WARNING: run returned in <5s - pipeline may be asynchronous")
    if checks:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
