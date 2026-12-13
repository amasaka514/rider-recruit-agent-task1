"""Run against a local uvicorn instance with python smoke.py."""
import subprocess, json, sys
from shutil import which

url = "http://127.0.0.1:8000/api/v1/agent/sessions"
def post(path, data):
    result = subprocess.run([which("curl.exe") or "curl","-fsS","-H","Content-Type: application/json",
                             "--data-binary","@-",url+path],
                            input=json.dumps(data).encode(),capture_output=True,check=True)
    return json.loads(result.stdout)

sid = post("",{})["session_id"]
for text in ["叫我小甲","91 年 5 月","住云杉小区附近","兼职","没有","明天","新手","确认"]:
    out = post("/"+sid+"/messages",{"text":text})
    print(out["progress"]["done"],out["reply"])
print(json.dumps(out,ensure_ascii=False))
assert out["progress"]["done"]==7 and out["candidate"]["status"]=="complete" and out["candidate"]["job_type"]=="parttime"
assert out["candidate"]["birth_ym"]=="1991-05" and out["actions"]==["show_stations"]
