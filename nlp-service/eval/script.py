import re
src = "data/customer_examples.txt"
dst = "data/customer_24.tsv"
FIELD = re.compile(r"^\s*\d+\.\s*(Назначение|Бенефициар)\s*:\s*(.*)$")
rows, cur = [], None
with open(src, encoding="utf-8") as f:
    for line in f.read().splitlines():
        m = FIELD.match(line)
        if not m: continue
        key, val = m.group(1), m.group(2).strip()
        if key == "Назначение":
            cur = {"text": val, "ben": ""}
            rows.append(cur)
        elif key == "Бенефициар" and cur is not None:
            cur["ben"] = val
with open(dst, "w", encoding="utf-8") as f:
    for r in rows:
        label = 1 if r["ben"] else 0
        f.write(f"{label}\tcustomer\t{r['text']}\n")
print(f"wrote {len(rows)} rows to {dst}")