import threading, time, runpy, uvicorn
server = uvicorn.Server(uvicorn.Config("main:app",log_level="error"))
worker = threading.Thread(target=server.run)
worker.start()
try:
    for _ in range(100):
        if server.started:
            break
        time.sleep(.05)
    assert server.started
    runpy.run_path("smoke.py")
    import subprocess, json
    for data, code in [("{}",422),('{"text":"test"}',404)]:
        out = subprocess.check_output(["curl","-sS","-H","Content-Type: application/json","-d",data,
            "http://127.0.0.1:8000/api/v1/agent/sessions/unknown/messages"])
        assert json.loads(out)["code"]==code and set(json.loads(out))=={"code","message"}
        print(out.decode())
    out = subprocess.check_output(["curl","-sS","http://127.0.0.1:8000/api/v1/agent/sessions"])
    assert json.loads(out) == {"code":405,"message":"方法不支持"}
    print(out.decode())
finally:
    server.should_exit = True
    worker.join()
