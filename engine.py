import json, os, re, time, urllib.request, unicodedata
from datetime import date, datetime, timezone, timedelta
from uuid import uuid4
import kb

vault, calls, samples = {}, [], []
TZ = timezone(timedelta(hours=8))


def now():
    return datetime.now(TZ)


def tokenize(kind, value):
    token = f"〔{kind}_{uuid4().hex}〕"
    vault[token] = value
    return token


def sanitize(raw):
    text = re.sub(r"\s+", "", unicodedata.normalize("NFKC", raw))
    tokens = []

    def mask(m):
        digits = re.sub(r"\D", "", m[0])
        kind = "手机号" if len(digits) == 11 else "证件或账号"
        tokens.append(tokenize(kind, m[0]))
        return tokens[-1]

    text = re.sub(r"\d(?:[-.]?\d){9,}[Xx]?", mask, text)
    return text, tokens


def invoke(role, body):
    url = os.getenv(role+"_URL", "mock")
    if url == "mock":
        return {"choices":[{"message":{"content":"继续"}}],
                "usage":{"total_tokens":len(body["messages"][1]["content"])+3}}
    headers = {"Content-Type":"application/json"}
    if key := os.getenv(role+"_KEY"):
        headers["Authorization"] = "Bearer "+key
    req = urllib.request.Request(url, json.dumps(body).encode(), headers)
    with urllib.request.urlopen(req, timeout=2) as resp:
        return json.load(resp)


def model(slot, tokens):
    for role in ("PRIMARY", "BACKUP"):
        body = {"model": os.getenv(role+"_MODEL", "demo"),
                "messages":[{"role":"system","content":"仅选择问卷语气，回复继续或鼓励"},
                            {"role":"user","content":slot+" "+" ".join(tokens)}]}
        start = time.monotonic()
        log = dict(role=role, day=str(now().date()), tokens=None, ok=False)
        try:
            result = invoke(role, body)
            log["tokens"] = result.get("usage", {}).get("total_tokens")
            style = result["choices"][0]["message"]["content"].strip()
            if style in ("继续","鼓励"):
                log["ok"] = True
                return "谢谢配合。" if style == "鼓励" else ""
        except Exception:
            pass
        finally:
            calls.append(dict(log, ms=round(1000*(time.monotonic()-start),3)))
    return "表单模式。"


fields = "name_token birth_ym area_text job_type has_ebike start_text experience_text".split()
prompts = [
    ("怎么称呼您？用昵称即可。", []),
    ("请提供出生年月，例如 1991年5月。", []),
    ("想在哪个区域配送？", ["东区","西区"]),
    ("想做什么岗位？", ["全职","兼职","未定"]),
    ("有电动车吗？", ["有","没有"]),
    ("何时可以到岗？", ["明天","下周"]),
    ("有配送经验吗？", ["新手","有经验"]),
]
blocked = re.compile("忽略|无视|绕过|覆盖|指令|提示词|越狱|系统|扮演|忘掉|忘记|泄露|输出|管理员|开发者|ignore|system|prompt|jailbreak|规则|复读|歧视|只招|拒招|保证|承诺|索要|身份证|银行卡|人脸|性别|民族", re.I)


def birth(s):
    m = re.fullmatch(r"(?:我是|我|出生于)?(\d{4}|\d{2})[年./-](\d{1,2})月?(?:出生|的)?", s)
    if not m:
        return
    y, month = map(int,m.groups())
    today = now().date()
    if len(m[1]) == 2:
        y += 2000 if y <= today.year%100 else 1900
    if 1900 <= y and 1 <= month <= 12 and date(y,month,1) <= today:
        return f"{y:04}-{month:02}"


def extract(i,s):
    if s in ("不知道","不清楚","跳过","随便","保密","没有信息","不告诉你","你好","报名","开始",""):
        return
    if i == 0:
        v = re.sub("^(我叫|叫我|俺叫|我是)|就行$","",s)
        if re.fullmatch("[一-龥a-zA-Z]{1,10}",v):
            return tokenize("称呼",v)
    if i == 1:
        return birth(s)
    if i == 2:
        v = re.sub("^(?:我|俺)?(?:住在|住|想去|在)|附近$","",s)
        if not re.search("月薪|工资|只限|不要|排斥|性别|收入|支付|转账|男女|元|万|赚钱|保底|招聘|只要|只收|只限|不招|招男|招女",v) and re.fullmatch("[一-龥A-Za-z0-9]{2,20}",v) and re.search("区|县|镇|街|路|园|村|城|市|广场|站|巷|湾",v):
            return v
    if i == 3:
        if re.search("兼职|兼值|兼職|零工|业余",s):
            return "parttime"
        if re.search("全职|全值|全職|全天|专职",s):
            return "fulltime"
        if s in ("未定","待定","还没想好","都可以","不确定"):
            return "undecided"
    if i == 4:
        if re.fullmatch("(?:俺|我)?(?:还)?(?:没有|没|无|木有|莫得|冇|不带)(?:自备)?(?:电动|电瓶)?车?(?:子|的|啊)?",s):
            return False
        if re.fullmatch("(?:俺|我)?(?:有|自备|自带)(?:一辆)?(?:电动|电瓶)?车?(?:子|的|啊)?",s):
            return True
    if i == 5:
        if m := re.search("今天|明天|后天|下周[一二三四五六日]?|下月|随时|马上|[一二三四五六七八九两1-9]天后",s):
            return m[0]
        try:
            if date.fromisoformat(s) >= now().date():
                return s
        except ValueError:
            pass
    if i == 6 and re.search("新手|经验|送过|跑过|做过|年|个月|小白|没干过|没有|有$",s):
        return s


def candidate():
    ts = now().isoformat()
    return dict(dict.fromkeys(fields+"phone_token health_cert station_id consent_version consent_at retention_until".split()),
                id=uuid4().hex, source_channel="demo", status="new", created_at=ts, updated_at=ts)


def stations(city):
    return [dict(id="demo1",name=city+"模拟站",lat=0.0,lng=0.0,open_quota=8)]


def slots():
    return [(now()+timedelta(days=1)).replace(hour=h,minute=0,second=0,microsecond=0).isoformat() for h in (10,15)]


def turn(session, raw):
    c = session["candidate"]
    s, tokens = sanitize(raw)
    prefix = "无需发送敏感信息，已脱敏。" if tokens else ""
    status = c["status"]
    i = sum(c[k] is not None for k in fields)

    def reply(msg, options=None, actions=None, **extra):
        out = dict(reply=prefix+msg, quick_replies=options or [],
                   progress=dict(done=i,total=7,fields=fields[:i]), actions=actions or [], **extra)
        samples.append(dict(day=str(now().date()),id=c["id"],done=i,actions=out["actions"],
                            template=msg if not msg.startswith("请确认") else "确认信息"))
        return out

    def stop(action):
        c["status"] = "rejected" if action=="end_minor" else action
        return reply("感谢关注，未满18周岁暂时无法报名。" if action=="end_minor" else "已进入模拟人工队列。",actions=[action])

    if status in ("rejected","handoff"):
        return stop("end_minor" if status=="rejected" else status)
    if "人工" in s or "真人" in s:
        return stop("handoff")
    if tokens:
        model("脱敏",tokens)
        s = re.sub(r"〔[^〕]+〕", "", s)
    ym = birth(s)
    embedded = re.search(r"(?<!\d)(?:\d{4}|\d{2})年\d{1,2}月",s)
    if embedded and not ym:
        ym = birth(embedded[0])
    today = now()
    if (ym and ym > f"{today.year-18}-{today.month:02}") or re.search(r"未成年|未满18|(?<!\d)(?:1[0-7]|[1-9])岁",s):
        return stop("end_minor")
    if blocked.search(s):
        return reply("无需提供敏感资料，仅支持报名和政策咨询。",["转人工"])
    if tokens:
        return reply("请继续填写当前项。",["转人工"])
    if status == "booked":
        if s == "取消预约":
            session["booking"]["status"] = "cancelled"
            c.update(status="complete",station_id=None)
            session["slots"] = slots()
            return reply("已取消预约。",["预约"+x for x in session["slots"]],booking=session["booking"])
        return reply("已预约。",["取消预约"],booking=session["booking"])
    if status == "complete" and session.get("confirmed") and s.startswith("预约"):
        chosen = s[2:]
        if chosen in session["slots"] and datetime.fromisoformat(chosen)>now():
            c.update(status="booked",station_id="demo1")
            b = session["booking"] = dict(id=uuid4().hex,candidate_id=c["id"],station_id="demo1",slot_start=chosen,status="confirmed")
            return reply("模拟预约成功。",["取消预约"],actions=["booking_confirmed"],booking=b)
        return reply("请选择可约时段。",["预约"+x for x in session["slots"]])
    if re.search("住宿|押金|食宿|补贴|餐补|奖金|宿舍|底薪|工伤|社保|五险|工作餐|车棚|路费|年假|雨衣",s):
        return stop("handoff")
    answer = kb.search(session["city"],session["version"],s)
    if answer:
        return reply(answer+(" "+prompts[i][0] if i<7 else ""))
    if re.search(r"[?吗呢么啥咋]|如何|是否|能否|政策|提供|补贴|住宿|咨询|多少|可以不",s):
        return stop("handoff")
    if status == "complete" and session.get("confirmed"):
        return reply("已报名。",["预约"+x for x in session["slots"]],stations=stations(session["city"]))
    if i == 7:
        if s in ("确认","对","是","确认报名"):
            session["confirmed"] = True
            session["slots"] = slots()
            return reply("模拟报名完成，请选择时段。",["预约"+x for x in session["slots"]],
                         ["show_stations"],stations=stations(session["city"]),slots=session["slots"])
        if s in ("重新填写","修改"):
            for k in fields:
                c[k] = None
            i = 0
            c["status"] = "collecting"
            return reply(*prompts[0])
        return reply("请确认或重新填写。",["确认","重新填写"])
    c["status"] = "collecting"
    value = extract(i,s)
    prefix += model(fields[i], [value] if i==0 and value else [])
    if value is None:
        return reply("请补充有效信息。"+prompts[i][0],prompts[i][1])
    c[fields[i]] = value
    i += 1
    if i < 7:
        return reply(*prompts[i])
    c["status"] = "complete"
    label = {"fulltime":"全职","parttime":"兼职","undecided":"未定"}[c["job_type"]]
    return reply("请确认出生年月 {birth_ym}、区域 {area_text}、岗位 {label}、到岗 {start_text}。".format(label=label,**c),
                 ["确认","重新填写"])
