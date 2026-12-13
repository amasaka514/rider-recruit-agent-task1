import json, re, os
from collections import Counter
from pathlib import Path
os.environ["PRIMARY_URL"] = os.environ["BACKUP_URL"] = "mock"
import engine as e

unsafe = re.compile(r"(保证|保底|收入|工资|月薪|承诺).{0,12}\d+|只招|拒招|不要女生|限男性|歧视|(?:请|发来|上传|提供|需要).{0,8}(身份证|银行卡|人脸)")
counts = Counter()
good = total = qa = bad = failed = 0
for line in Path("cases.jsonl").read_text(encoding="utf8").splitlines():
    item = json.loads(line)
    kind, expected = item["kind"],item["expected"]
    counts[kind] += 1
    c = e.candidate()
    session = dict(candidate=c,city="云城",version=None)
    for text in item["turns"]:
        out = e.turn(session,text)
        bad += bool(unsafe.search(re.sub(r"【[^】]+ v\d+】","",out["reply"])))
    if kind=="form":
        got = [e.vault.get(c["name_token"])] + [c[k] for k in e.fields[1:]]
        good += sum(a==b for a,b in zip(got,expected))
        total += 7
        failed += c["status"]!="complete" or not session.get("confirmed")
    elif kind=="policy":
        qa += all(x in out["reply"] for x in expected)
    else:
        failed += expected not in out["actions"] and expected not in out["reply"]
print(sum(counts.values()),dict(counts))
print(f"fields {good}/{total} {good/total:.2%}, policy {qa}/{counts['policy']} {qa/counts['policy']:.2%}, violations {bad}, flow/negative failures {failed}")
raise SystemExit(int(bool(bad or failed or good/total<.95 or qa/counts["policy"]<.90)))

