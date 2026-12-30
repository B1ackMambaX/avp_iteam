import os, sys
from collections import defaultdict

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, ".."))
from app.structural_rule import structural_match

NEG = ("не", "нет", "отсутств*", "без")
FILES = ["customer_24.tsv", "independent_v3.tsv"]

def rows(path):
    n = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.rstrip("\r\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            parts = line.split("\t", 2)
            if len(parts) == 2:
                label, rest = parts
                if rest.startswith("agent") and rest[5:6].isspace():
                    src, text = "agent", rest[5:].strip()
                else:
                    src, text = "be2", rest
            elif len(parts) == 3:
                label, src, text = parts
            else:
                continue
            n += 1
            yield n, label.strip() == "1", src.strip(), text

def rate(a, b):
    return f"{a / b:.2f}" if b else "nan"

errors = []
for name in FILES:
    stat = defaultdict(lambda: [0, 0, 0, 0])  # tp fp fn tn
    for n, label, src, text in rows(os.path.join(HERE, "data", name)):
        pred = structural_match(text, NEG) is not None
        i = (0 if pred else 2) if label else (1 if pred else 3)
        stat[src][i] += 1
        stat["ALL"][i] += 1
        if pred != label:
            kind = "FP" if pred else "FN"
            errors.append(f"{name}\t#{n}\t{src}\t{kind}\t{text}")
    for src, (tp, fp, fn, tn) in stat.items():
        print(f"{name:20s} {src:12s} tp={tp:3d} fp={fp:3d} fn={fn:3d} tn={tn:3d} "
              f"recall={rate(tp, tp + fn)} spec={rate(tn, tn + fp)}")

os.makedirs(os.path.join(HERE, "results_customer"), exist_ok=True)
p = os.path.join(HERE, "results_customer", "structural_errors.txt")
with open(p, "w", encoding="utf-8") as f:
    f.write("\n".join(errors))
print("errors written:", p)