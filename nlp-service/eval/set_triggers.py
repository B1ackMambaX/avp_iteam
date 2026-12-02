import base64, json, os, sys, urllib.request, urllib.error

BASE = os.getenv("AVP_BASE", "http://localhost:8080")
URL = BASE + "/api/admin/nlp/settings"
USER = os.getenv("AVP_ADMIN_USER", "admin")
PWD = os.environ["AVP_ADMIN_PASSWORD"]

REMOVE = ["счет*"]
ADD = ["бенефициар*", "поручени*", "имени", "вместо", "за"]
COMMENT = "V5: убран счет*, добавлены бенефициар*, поручени*, имени, вместо, за"

def out(s):
    print(str(s).encode("ascii", "replace").decode())

def call(method, body=None):
    data = None if body is None else json.dumps(body, ensure_ascii=True).encode("ascii")
    req = urllib.request.Request(URL, data=data, method=method)
    token = base64.b64encode(f"{USER}:{PWD}".encode("utf-8")).decode()
    req.add_header("Authorization", "Basic " + token)
    req.add_header("Content-Type", "application/json")
    req.add_header("Accept", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        txt = e.read().decode("utf-8", "replace")
        out(f"HTTP {e.code}: {txt}")
        sys.exit(1)

st, cur = call("GET")
out(f"before: version={cur['version']} threshold={cur['threshold']} triggers={len(cur['triggerWords'])}")

words = [w for w in cur["triggerWords"] if w not in REMOVE]
for w in ADD:
    if w not in words:
        words.append(w)

if words == cur["triggerWords"]:
    out("nothing to change")
    sys.exit(0)

body = {
    "version": cur["version"],
    "threshold": cur["threshold"],
    "triggerWords": words,
    "negationWords": cur["negationWords"],
    "comment": COMMENT,
}
st, resp = call("PUT", body)
out(f"PUT status={st}")

st, new = call("GET")
exp = set(words)
out(f"after: version={new['version']} changedBy={new['changedBy']} triggers={len(new['triggerWords'])}")
out(f"triggers match expected: {set(new['triggerWords']) == exp}")
out(f"schet removed: {'счет*' not in new['triggerWords']}")
out(f"all added present: {all(w in new['triggerWords'] for w in ADD)}")
out(f"threshold unchanged: {new['threshold'] == cur['threshold']}")
out(f"negations unchanged: {new['negationWords'] == cur['negationWords']}")