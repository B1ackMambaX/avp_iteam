import re
import statistics as st
from nlp_tools import load_tsv

W = re.compile(r"[^\W\d_]+")
N = re.compile(r"\d+")


def show(name, rows):
    for lab in (1, 0):
        sub = [t for l, _, t in rows if l == lab]
        if not sub:
            continue
        words = [len(W.findall(t)) for t in sub]
        nums = [len(N.findall(t)) for t in sub]
        print(f"{name:12s} label={lab} n={len(sub):2d} "
              f"words mean={st.mean(words):5.1f} median={st.median(words):5.1f} "
              f"numbers mean={st.mean(nums):4.1f}")


c = load_tsv("data/customer_24.tsv")
v = [r for r in load_tsv("data/independent_v3.tsv") if r[1] == "be2"]
show("customer_24", c)
show("be2", v)