import csv, hashlib, math, os, subprocess
from pathlib import Path

with Path(__file__).with_name("policy.csv").open(encoding="utf8") as f:
    rows = list(csv.DictReader(f))


def vector(s):
    a = [0] * 128
    for i in range(len(s)):
        for word in (s[i], s[i:i+2]):
            a[hashlib.sha256(word.encode()).digest()[0] % len(a)] += 1
    norm = math.hypot(*a) or 1
    return [round(x/norm, 7) for x in a]


docs = [vector(r["keywords"] + r["answer"]) for r in rows]
backend = "memory"


def sql(script):
    return subprocess.run(["psql", "-XAtq", "-v", "ON_ERROR_STOP=1"],
                          input=script, capture_output=True, timeout=4,
                          text=True, check=True).stdout.splitlines()


if os.getenv("PGHOST"):
    try:
        values = ",".join(f"({i},'{v}')" for i, v in enumerate(docs))
        sql("BEGIN; CREATE EXTENSION IF NOT EXISTS vector; "
            "CREATE TABLE IF NOT EXISTS demo_policy(id int PRIMARY KEY, v vector(128));"
            f"TRUNCATE demo_policy; INSERT INTO demo_policy VALUES {values}; COMMIT;")
        backend = "pgvector"
    except (OSError, subprocess.SubprocessError):
        pass


def search(city, version, query):
    global backend
    scope = [i for i,r in enumerate(rows) if r["city"] == city]
    ver = version or max((int(rows[i]["version"]) for i in scope), default=0)
    hits = {i: sum(k in query for k in rows[i]["keywords"].split("|"))
            for i in scope if int(rows[i]["version"]) == ver}
    if not any(hits.values()):
        return None
    q = vector(query)
    sim = {i: sum(x*y for x,y in zip(q, docs[i])) for i in hits}
    if backend == "pgvector":
        try:
            for line in sql(f"SELECT id, 1-(v <=> '{q}'::vector) FROM demo_policy;"):
                i, score = line.split("|")
                sim[int(i)] = float(score)
        except (OSError, subprocess.SubprocessError, ValueError):
            backend = "memory"
    best = max(hits, key=lambda i: .7*min(hits[i],2)/2 + .3*sim[i])
    r = rows[best]
    return f"{r['answer']}【{r['doc']} v{ver}】"
