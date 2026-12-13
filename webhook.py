"""Explicit single-consumer delivery. No automatic requests on API startup."""
import hashlib
import hmac
import http.client
import json
import os
from urllib.parse import urlsplit
from outbox import Outbox


def sign(body):
    secret = os.environ["WEBHOOK_SECRET"]
    if not secret:
        raise ValueError("WEBHOOK_SECRET is empty")
    return "sha256="+hmac.new(secret.encode(),body,hashlib.sha256).hexdigest()


def verify(body, signature):
    return hmac.compare_digest(sign(body),signature)


def deliver(box):
    url = urlsplit(os.environ["WEBHOOK_URL"])
    if url.scheme == "https":
        connection = http.client.HTTPSConnection
    elif url.scheme == "http" and url.hostname in ("localhost","127.0.0.1","::1"):
        connection = http.client.HTTPConnection
    else:
        raise ValueError("HTTPS required outside loopback")
    sent = 0
    for raw in box.pending():
        body = raw.encode()
        event_id = json.loads(raw)["id"]
        headers = {"Content-Type":"application/json","X-Event-Id":event_id,
                   "X-Signature":sign(body)}
        client = connection(url.hostname,url.port,timeout=5)
        try:
            client.request("POST",(url.path or "/")+("?"+url.query if url.query else ""),body,headers)
            response = client.getresponse()
            if not 200 <= response.status < 300:
                raise RuntimeError(f"Webhook returned {response.status}")
            box.mark_sent(event_id)
            sent += 1
        finally:
            client.close()
    return sent


if __name__ == "__main__":
    if os.getenv("OUTBOX_BACKEND","memory") == "memory":
        raise SystemExit("Use sqlite or postgres to share the API outbox")
    print("sent",deliver(Outbox()))

