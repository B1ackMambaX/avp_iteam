"""Замер /extract-name: 13 бенефициаров заказчика + положительные строки independent_v3 (be2).

Вызывает app.parser.extract_beneficiary_name(text, 0, organizations=True) в процессе - ровно то, что делает
POST /extract-name. Ничего не настраивает.

Совпадение с эталоном:
  yes     - строки равны после нормализации (регистр, ё/е, кавычки, пунктуация, пометки в скобках);
  partial - совпала ключевая часть: основа фамилии (4 буквы) или слово названия организации;
  no      - ничего не совпало или имя не извлечено.
На отрицательных строках v3 (be2, метка 0) считается, сколько раз что-то извлеклось.

Запуск (из nlp-service):  python eval/extract_name_eval.py before|after
Консоль - только ASCII; таблицы - eval/results_customer/extract_name_<label>.json и .md
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))

from app.parser import extract_beneficiary_name  # noqa: E402
from customer_examples import SRC, kind, parse  # noqa: E402

V3 = os.path.join(HERE, "data", "independent_v3.tsv")
V3_EXPECTED = os.path.join(HERE, "data", "extract_name_expected_v3.tsv")
OUT = os.path.join(HERE, "results_customer")

FORMS = {"ооо", "ао", "пао", "зао", "оао", "нко", "ано", "ип", "гуп", "муп", "фгуп"}


def norm(s):
    s = (s or "").lower().replace("ё", "е")
    s = re.sub(r"\([^)]*\)", " ", s)
    s = re.sub(r"[^\w\s]", " ", s)
    return " ".join(s.split())


def match(expected, got, k):
    if not got:
        return "no"
    e, g = norm(expected), norm(got)
    if e == g:
        return "yes"
    et, gt = e.split(), g.split()
    if k == "org":
        core = [t for t in et if t not in FORMS and t not in ("благотворительный", "фонд")]
        return "partial" if any(t in gt for t in core) else "no"
    surname = next((t for t in et if t not in FORMS and len(t) > 1), "")
    return "partial" if surname and any(t[:4] == surname[:4] for t in gt) else "no"


def v3_rows():
    rows = []
    with open(V3, encoding="utf-8-sig") as f:
        for n, line in enumerate(f, 1):
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            label, rest = line.rstrip("\n").split("\t", 1)
            m = re.match(r"\s*(\S+)\s+(.*)$", rest.replace("\t", " "))
            rows.append((n, int(label), m.group(1), m.group(2).strip()))
    return rows


def v3_expected():
    out = {}
    with open(V3_EXPECTED, encoding="utf-8") as f:
        for line in f:
            if line.startswith("#") or not line.strip():
                continue
            p = line.rstrip("\n").split("\t")
            out[int(p[0])] = (p[1], p[2])
    return out


def main():
    label = sys.argv[1] if len(sys.argv) > 1 else "run"
    rows = []
    for i, it in enumerate(parse(SRC), 1):
        if it["beneficiary"]:
            k = kind(it["beneficiary"])
            rows.append({"set": "customer", "id": i, "kind": k, "expected": it["beneficiary"], "text": it["text"]})
    exp = v3_expected()
    negatives = []
    for n, lab, src, text in v3_rows():
        if src != "be2":
            continue
        if lab == 1:
            k, e = exp[n]
            rows.append({"set": "v3", "id": n, "kind": k, "expected": e, "text": text})
        else:
            negatives.append({"set": "v3_neg", "id": n, "text": text})

    for r in rows:
        r["got"] = extract_beneficiary_name(r["text"], 0, organizations=True)
        r["match"] = match(r["expected"], r["got"], "org" if r["kind"] == "org" else r["kind"])
    for r in negatives:
        r["got"] = extract_beneficiary_name(r["text"], 0, organizations=True)

    summary = {}
    for r in rows:
        key = f"{r['set']}/{r['kind']}"
        s = summary.setdefault(key, {"yes": 0, "partial": 0, "no": 0})
        s[r["match"]] += 1
    summary["v3_neg/extracted_something"] = {"count": sum(1 for r in negatives if r["got"]), "of": len(negatives)}

    print(f"label={label}")
    for key, s in sorted(summary.items()):
        print(f"  {key:28s} {json.dumps(s)}")

    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, f"extract_name_{label}.json"), "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "rows": rows, "negatives": negatives}, f, ensure_ascii=False, indent=1)
    md = [f"# /extract-name: {label}\n", "| набор | № | вид | ожидается | извлечено | совпало |", "|---|---|---|---|---|---|"]
    for r in rows:
        md.append(f"| {r['set']} | {r['id']} | {r['kind']} | {r['expected']} | {r['got'] or '—'} | {r['match']} |")
    md.append("\nОтрицательные строки v3 (be2), где что-то извлеклось:\n")
    md += [f"- {r['id']}: {r['text']} → {r['got']}" for r in negatives if r["got"]] or ["- нет"]
    with open(os.path.join(OUT, f"extract_name_{label}.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(md) + "\n")
    print("written: results_customer/extract_name_%s.{json,md}" % label)


if __name__ == "__main__":
    main()
