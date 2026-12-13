import hashlib
import hmac
import json
import os
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from unittest.mock import patch
from tempfile import TemporaryDirectory

os.environ["OUTBOX_BACKEND"] = "memory"
os.environ["PRIMARY_URL"] = os.environ["BACKUP_URL"] = "mock"
import main
import webhook
from outbox import Outbox


class Contract(unittest.TestCase):
    def setUp(self):
        self.box = Outbox()
        self.addCleanup(self.box.db.close)
        swap = patch.object(main,"outbox",self.box)
        swap.start()
        self.addCleanup(swap.stop)
        self.sid = main.create()["session_id"]

    def send(self,text):
        return main.message(self.sid,main.Message(text=text))

    def types(self):
        return [json.loads(x)["type"] for x in self.box.pending()]

    def test_lifecycle(self):
        c = main.sessions[self.sid]["candidate"]
        self.assertEqual(set(c),set("id name_token phone_token birth_ym area_text job_type has_ebike start_text experience_text health_cert source_channel station_id status consent_version consent_at retention_until created_at updated_at".split()))
        self.assertEqual(c["status"],"new")
        self.assertEqual(self.types(),["candidate.created"])
        for i,x in enumerate(["小甲","91年5月","东区","未定","有","明天","新手"],1):
            out = self.send(x)
            self.assertEqual(out["candidate"]["status"],"collecting" if i<7 else "complete")
            self.assertEqual(self.types().count("candidate.updated"),i)
            self.assertEqual(self.types().count("candidate.completed"),int(i==7))
        self.assertEqual(out["candidate"]["job_type"],"undecided")
        self.assertIn("岗位 未定",out["reply"])
        choice = self.send("确认")["quick_replies"][0]
        self.assertNotIn("booking.created",self.types())
        booked = self.send(choice)
        self.assertEqual(booked["candidate"]["status"],"booked")
        self.assertEqual(self.types()[-1],"booking.created")
        self.send(choice)
        cancelled = self.send("取消预约")
        self.assertEqual(cancelled["candidate"]["status"],"complete")
        self.assertEqual(cancelled["booking"]["status"],"cancelled")
        self.assertEqual(self.types()[-1],"booking.cancelled")
        self.send("取消预约")
        self.assertEqual(self.send("人工")["candidate"]["status"],"handoff")
        self.send("人工")
        events = list(map(json.loads,self.box.pending()))
        for kind in ("booking.created","booking.cancelled","candidate.completed","handoff.requested"):
            self.assertEqual(self.types().count(kind),1)
        self.assertEqual([x["booking_id"] for x in events if "booking_id" in x],[booked["booking"]["id"]]*2)
        self.assertTrue(all(x["candidate_id"]==c["id"] for x in events))

    def test_enums(self):
        self.assertEqual(self.send("17岁")["candidate"]["status"],"rejected")
        for s,expected in [("全职","fulltime"),("兼职","parttime"),("未定","undecided")]:
            self.assertEqual(main.e.extract(3,s),expected)

    def test_write_failure(self):
        with patch.object(self.box,"append",side_effect=OSError()):
            with self.assertRaises(OSError):
                self.send("小甲")
        self.assertEqual(main.sessions[self.sid]["candidate"]["status"],"new")

    def test_sqlite_reopen(self):
        with TemporaryDirectory(dir=".") as d, patch.dict(os.environ,OUTBOX_BACKEND="sqlite",OUTBOX_PATH=d+"/events.sqlite3"):
            first = Outbox()
            first.append(list(map(json.loads,self.box.pending())))
            first.db.close()
            second = Outbox()
            self.assertEqual(second.pending(),self.box.pending())
            second.db.close()

    def test_signed_delivery(self):
        received = []
        class Receiver(BaseHTTPRequestHandler):
            def log_message(self,*args):
                pass

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                received.append((body,self.headers["X-Signature"]))
                self.send_response(503 if len(received)==1 else 204)
                self.end_headers()

        with HTTPServer(("127.0.0.1",0),Receiver) as server, patch.dict(
                os.environ,WEBHOOK_SECRET="fictional-test-only",
                WEBHOOK_URL=f"http://127.0.0.1:{server.server_port}/receive"):
            thread = threading.Thread(target=server.serve_forever,args=(.02,))
            thread.start()
            try:
                with self.assertRaises(RuntimeError):
                    webhook.deliver(self.box)
                self.assertEqual(len(self.box.pending()),1)
                self.assertEqual(webhook.deliver(self.box),1)
                self.assertEqual(self.box.pending(),[])
                self.assertEqual(received[0],received[1])
                body,sig = received[1]
                expected = hmac.new(b"fictional-test-only",body,hashlib.sha256).hexdigest()
                self.assertEqual(sig,"sha256="+expected)
                self.assertTrue(webhook.verify(body,sig))
                self.assertFalse(webhook.verify(body+b" ",sig))
            finally:
                server.shutdown()
                thread.join()

