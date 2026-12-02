import base64, json, os, re, sys, urllib.request

BASE = "http://localhost:8080"
RX = re.compile(r"\b(за|в пользу)\b", re.IGNORECASE)


def call(method, path, body=None):
    tok = base64.b64encode(("admin:" + os.environ["AVP_ADMIN_PASSWORD"]).encode()).decode()
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        BASE + path, data=data, method=method,
        headers={"Authorization": "Basic " + tok, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def dump():
    out = {"settings": call("GET", "/api/admin/nlp/settings"),
           "history": call("GET", "/api/admin/nlp/settings/history")}
    os.makedirs("results_customer", exist_ok=True)
    with open("results_customer/settings_dump.json", "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    s = out["settings"]
    print("settings keys:", sorted(s))
    print("version:", s.get("version"), "threshold:", s.get("threshold"))
    print("written results_customer/settings_dump.json")


def load_tsv(path):
    rows = []
    with open(path, encoding="utf-8-sig") as f:   # utf-8-sig на случай BOM
        for i, raw in enumerate(f, 1):
            line = raw.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue

            parts = line.split("\t")
            if len(parts) >= 3:
                # канонический TSV: label \t source \t text...
                label, source = parts[0], parts[1]
                text = "\t".join(parts[2:])
            elif len(parts) == 2:
                # source и text разделены пробелами
                label, rest = parts[0], parts[1].strip()
                sp = re.split(r"\s+", rest, maxsplit=1)
                if len(sp) != 2:
                    print(f"[WARN] {path}:{i}: не разделить source/text: {line!r}",
                          file=sys.stderr)
                    continue
                source, text = sp
            else:
                # всё через пробелы
                m = re.match(r"^(\S+)\s+(\S+)\s+(.+)$", line)
                if not m:
                    print(f"[WARN] {path}:{i}: не распарсить: {line!r}", file=sys.stderr)
                    continue
                label, source, text = m.groups()

            label = label.lstrip("\ufeff").strip()
            try:
                label = int(label)
            except ValueError:
                print(f"[WARN] {path}:{i}: label не число: {label!r}", file=sys.stderr)
                continue

            rows.append((label, source.strip(), text.strip()))
    if not rows:
        raise SystemExit(f"{path}: не прочитано ни одной валидной строки")
    return rows


SAFE = ["бенефициар*", "поручени*", "имени", "вместо"]
ZA = ["за"]

def variants(trig, neg):
    no_schet = [w for w in trig if not w.startswith("счет")]
    return {
        "V0_current": {},
        "V1_plus_safe": {"triggerWords": trig + SAFE},
        "V2_plus_za": {"triggerWords": trig + ZA},
        "V3_no_schet": {"triggerWords": no_schet},
        "V4_no_schet_safe": {"triggerWords": no_schet + SAFE},
        "V5_no_schet_safe_za": {"triggerWords": no_schet + SAFE + ZA},
    }



def metrics(pairs):
    tp = sum(1 for e, g in pairs if e and g)
    fp = sum(1 for e, g in pairs if not e and g)
    fn = sum(1 for e, g in pairs if e and not g)
    tn = sum(1 for e, g in pairs if not e and not g)
    rec = tp / (tp + fn) if tp + fn else float("nan")
    spec = tn / (tn + fp) if tn + fp else float("nan")
    return tp, fp, fn, tn, rec, spec


def line(name, group, pairs):
    tp, fp, fn, tn, rec, spec = metrics(pairs)
    print(f"{name:26s} {group:12s} tp={tp:3d} fp={fp:3d} fn={fn:3d} tn={tn:3d} "
          f"recall={rec:.2f} spec={spec:.2f}")


def compare(paths):
    s = call("GET", "/api/admin/nlp/settings")
    trig, neg = s["triggerWords"], s["negationWords"]
    sets = {p: load_tsv(p) for p in paths}
    any_pos = False
    for name, ov in variants(trig, neg).items():
        for p, rows in sets.items():
            by_src = {}
            for label, src, text in rows:
                body = {"text": text}
                body.update(ov)
                got = bool(call("POST", "/api/admin/nlp/test", body).get("thirdParty"))
                any_pos = any_pos or got
                by_src.setdefault(src, []).append((label, got))
            # total без agent — чтобы метки не противоречили заказчику
            total_pairs = []
            for src, sp in by_src.items():
                if src != "agent":
                    total_pairs.extend(sp)
            line(name, os.path.basename(p)[:12], total_pairs)
            if len(by_src) > 1:
                for src, sp in sorted(by_src.items()):
                    line("  src=" + src, "", sp)
    for p, rows in sets.items():
        rows_no_agent = [r for r in rows if r[1] != "agent"]
        line("REGEX_baseline", os.path.basename(p)[:12],
             [(l, bool(RX.search(t))) for l, _, t in rows_no_agent])
    if not any_pos:
        print("WARNING: no thirdParty=true anywhere. Check client field isThirdParty")

def probe():
    t1 = call("POST", "/api/admin/nlp/test",
              {"text": "Заказ оплачен полностью", "triggerWords": ["за"]})
    t2 = call("POST", "/api/admin/nlp/test",
              {"text": "Оплата по счёту", "triggerWords": ["счет*"]})
    print("za_as_word_only (want GATED):", t1.get("decision"))
    print("yo_matches_e   (want GATED = bug confirmed):", t2.get("decision"))

if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "dump":
        dump()
    elif cmd == "probe":
        probe()
    else:
        compare(sys.argv[2:])