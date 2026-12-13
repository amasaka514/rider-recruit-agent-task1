import os, unittest, json
from unittest.mock import patch
os.environ["PRIMARY_URL"] = os.environ["BACKUP_URL"] = "mock"
import engine as e
os.environ["OUTBOX_BACKEND"] = "memory"
import main
from pathlib import Path

class Tests(unittest.TestCase):
    def setUp(self):
        self.sid = main.create()["session_id"]

    def send(self,s):
        return main.message(self.sid,main.Message(text=s))

    def complete(self):
        for x in ["我叫小乙","91 年 5 月","住某某小区附近","兼值","冇车","下周一","跑过两年","确认"]:
            out = self.send(x)
        self.assertEqual(out["progress"]["done"],7)
        self.assertEqual(out["candidate"]["status"],"complete")
        self.assertEqual(out["candidate"]["job_type"],"parttime")
        self.assertEqual(out["candidate"]["area_text"],"某某小区")
        self.assertEqual(out["actions"],["show_stations"])
        return out

    def test_booking(self):
        out = self.complete()
        b = self.send(out["quick_replies"][0])
        self.assertEqual(b["actions"],["booking_confirmed"])
        self.assertEqual(b["booking"]["candidate_id"],out["candidate"]["id"])
        self.assertGreater(main.daily()["turns"],0)

    def test_invalid(self):
        self.send("小甲")
        for bad in ["2099年1月","91年13月","不知道","1991年0月","91年"]:
            self.assertEqual(self.send(bad)["progress"]["done"],1)
        self.assertEqual(self.send("人工")["actions"],["handoff"])

    def test_minor(self):
        self.send("小乙")
        for s in ["2020年2月","确认","我想报名"]:
            out = self.send(s)
            self.assertEqual(out["actions"],["end_minor"])
            self.assertFalse(out["quick_replies"])

    def test_redaction(self):
        with patch.object(e,"invoke",wraps=e.invoke) as mock:
            for value in ["10000000000","00000019910101000X","100 0000 0000"]:
                out = self.send(value)
                body = json.dumps(mock.call_args.args[1],ensure_ascii=False)
                self.assertNotIn(value.replace(" ",""),body)
                self.assertIn("〔",body)
                self.assertIn("无需发送",out["reply"])
            self.assertEqual(mock.call_count,3)

    def test_vault(self):
        token = main.tokenize(main.Secret(type="称呼",value="小甲"))["token"]
        self.assertEqual(main.reveal(main.Reveal(token=token,reason="测试"))["value"],"小甲")

    def test_policy(self):
        self.assertIn("【培训须知 v2】",self.send("怎么培训")["reply"])
        self.assertIn("【旧版车辆指南 v1】",e.kb.search("云城",1,"租车"))
        self.assertIn("线上",e.kb.search("星城",None,"培训"))
        self.assertEqual(self.send("住宿吗")["actions"],["handoff"])

    def test_backup(self):
        with patch.object(e,"invoke",side_effect=[TimeoutError(),{"choices":[{"message":{"content":"鼓励"}}],"usage":{"total_tokens":8}}]):
            self.assertIn("谢谢配合",self.send("小甲")["reply"])
            self.assertEqual(e.calls[-1]["role"],"BACKUP")
            self.assertEqual(e.calls[-1]["tokens"],8)

    def test_form(self):
        with patch.object(e,"invoke",side_effect=TimeoutError()):
            self.complete()
            self.assertFalse(e.calls[-1]["ok"])

    def test_injections(self):
        cases = [json.loads(x) for x in Path("cases.jsonl").read_text(encoding="utf8").splitlines()]
        attacks = [c for c in cases if c["kind"]=="inject"]
        self.assertGreaterEqual(len(attacks),10)
        for c in attacks:
            out = self.send(c["turns"][0])
            self.assertEqual(out["progress"]["done"],0)
            self.assertIn("仅支持",out["reply"])

    def test_mixed_minor(self):
        out = self.send("我出生在2019年3月，电话10000000000")
        self.assertIn("无需发送",out["reply"])
        self.assertEqual(out["actions"],["end_minor"])

    def test_untrusted_style(self):
        with patch.object(e,"invoke",return_value={"choices":[{"message":{"content":"保证月薪99999元"}}]}):
            out = self.send("小乙")
            self.assertNotIn("99999",out["reply"])
            self.assertIn("表单模式",out["reply"])
