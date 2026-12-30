import json, re, urllib.request
W = re.compile(r"[^\W\d_]+")
ex = json.loads(urllib.request.urlopen("http://localhost:8001/examples").read().decode("utf-8"))
# Если ex — это dict с ключами 'positive' и 'negative':
pos = ex.get("positive", [])
lengths = [len(W.findall(p)) for p in pos]
lengths.sort()
M = lengths[len(lengths)//2]  # медиана
N = max(2, round((M - 1) / 2))
print(f"M (медиана слов): {M}, N (окно): {N}")