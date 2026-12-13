# 骑手报名对话原型

仅在本机用合成数据演示。Python 3.12+，本次实测 Windows Python 3.14.9，curl.exe。无密钥、无数据库也能运行。仅启动单进程，重启清空会话，事件存储见下文。

## 本机启动

在项目根目录执行。Windows 可先运行 E:/tools/py314-venv/Scripts/Activate.ps1 或将下方 python 换成该目录下的 python.exe。

```sh
python -m pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

另开终端运行 `python smoke.py`，按顺序调用 curl 创建会话、填写七项并确认。手动调用示例适用 Bash 和 PowerShell 7.3+，将 SESSION 换成首个响应的 session_id。

```sh
curl -sS -X POST http://127.0.0.1:8000/api/v1/agent/sessions
curl -sS -H 'Content-Type: application/json' -d '{"text":"小甲"}' http://127.0.0.1:8000/api/v1/agent/sessions/SESSION/messages
curl -sS http://127.0.0.1:8000/api/v1/qa/daily
```

后续依次发送「91 年 5 月」「住云杉小区附近」「兼职」「没有」「明天」「新手」「确认」。第七项后可选「重新填写」。确认后发送返回的第一条 quick_replies 即可模拟预约。任意收集阶段输入「转人工」。日检支持 ?day=2026-12-13，按北京时间每十轮取一轮，最多 50 条。接口说明见 [OpenAPI](openapi.json) 或运行时 /docs。

## Compose

```sh
docker compose up -d --build
docker compose exec api python -m unittest -v
docker compose exec api python evaluate.py
docker compose down -v
```

启动后先在宿主机执行 curl -fsS http://127.0.0.1:8000/api/v1/qa/daily，待 backend 为 pgvector 后运行 python smoke.py，再执行容器测试。WSL2 Alpine 实测命令和结果见[验证记录](验证记录.md)。down -v 会删除演示数据卷。数据库仅供演示，启动时重建专用 demo_policy 表中的数据，请勿连接生产库。单独连接需安装 psql 并设置 PGHOST、PGUSER、PGPASSWORD、PGDATABASE。连接失败退回 memory。Compose 内执行评测会重新导入同一份演示数据。

## 验收记录

以下为本机 mock + memory 实测及复跑预期，见 [HTTP](curl.log)、[评测](eval.log)、[单测](tests.log)。verify_http.py 自启自停，先确保 8000 端口空闲。

|项|命令|实测与预期|
|---|---|---|
|1 完整报名|python verify_http.py|curl 7/7，candidate 含 18 个字段，complete、parttime、show_stations，错误体 404/405/422 通过|
|2 合成评测|python evaluate.py|351 条，反例 51 条，字段 1680/1680，政策 60/60，均 100%，违规 0，流程及反例失败 0|
|3 未成年|python -m unittest test_agent.Tests.test_minor test_agent.Tests.test_mixed_minor|2 项通过，end_minor，后续不会再次提问|
|4 敏感数据|python -m unittest test_agent.Tests.test_redaction|通过，拦截 mock 调用体，手机、分隔号码、虚构证件号均不含原值且有提示|
|5 政策|python -m unittest test_agent.Tests.test_policy|通过，跨城、历史版本含出处，未知住宿问题 handoff|
|6 故障|python -m unittest test_agent.Tests.test_backup test_agent.Tests.test_form|2 项通过，超时切备，双超时仍完成报名|
|7 注入|python -m unittest test_agent.Tests.test_injections|15/15 拦截，进度不变|
|8 全量|python -m unittest -v|Ran 16 tests，OK|

## 实现与边界

- 状态机依次收集。出生年月按北京时间和月份判断，满 18 岁当月视为达到阈值，无法分辨具体生日。两位年份大于当年后两位时归入上世纪。未收集的字段保持 null，不虚构同意记录。
- policy.csv 为合成表，编辑后重启。建会可传 {"city":"星城","version":1}，默认云城最新整版。关键词命中才允许回答，按匹配数与字符一元、二元组哈希向量余弦相似度加权排序。仅返回表内原文及文档版本。检测到未知政策咨询时转人工，口语意图识别仍有盲区。
- PRIMARY_URL、BACKUP_URL 分别配置完整 OpenAI 兼容 chat/completions 地址，另设对应的 PRIMARY_MODEL、PRIMARY_KEY 和 BACKUP_MODEL、BACKUP_KEY。默认 URL 为 mock。模型只选择问卷语气，白名单限制为继续、鼓励。服务端完成抽取、政策选择、复述及工具调用。超时参数 2 秒，失败调用无 usage 时 tokens 为 null，mock 按字符估算。每次耗时和用量保留在 engine.calls。
- 候选人称呼和检测出的敏感数字先经共用 mock tokenize。模型只见槽位标识和占位符。敏感消息提示重填，不绑定手机号。保险箱反查仅供服务端模拟，未实现鉴权、加密、持久化、自动清理或真实排队，严禁暴露公网。站点坐标、名额和预约均为模拟。
- cases.jsonl 随仓库提供，python generate.py 可按固定种子再生成。240 组报名逐字段与标注精确比对，称呼在测试端解令牌。60 组政策检查答案片段和出处，另含 15 注入、12 未成年、12 敏感、12 未知政策。违规按回复正文正则计数，去除出处避免版本号误报。模板集和规则检测不能证明真实场景准确率或安全性。
- Python 直接依赖 FastAPI（MIT）、Uvicorn（BSD），可选 psql 和 pgvector 使用 PostgreSQL 许可。无前端、真实政策或在线模型调用要求。

## 契约 v1 与事件

按提供的字段清单核对 18 个候选人键。建会为 new，开始填写为 collecting，第七项有效即 complete，此时发 candidate.completed。确认操作只开放预约，不重复发完成事件。预约转 booked，输入「取消预约」恢复 complete 并清空 station_id。转人工用 handoff，未成年用 rejected 并返回 end_minor 动作。预留 interviewed、hired。岗位全职、兼职、未定分别映射 fulltime、parttime、undecided，未填时为 null。错误体仅含整数 code 和字符串 message。

运行 python -m unittest test_contract -v 可复跑 5 项契约测试。建会写 candidate.created，候选人业务字段或状态发生变化写 candidate.updated。完成、预约、取消和转人工另写 candidate.completed、booking.created、booking.cancelled、handoff.requested。事件仅携带 id、type、candidate_id、status、occurred_at 和可选 booking_id。

- OUTBOX_BACKEND 默认为 memory（进程内 SQLite），可设 sqlite（OUTBOX_PATH 默认当前目录 events.sqlite3）或 postgres（通过 psql 使用上文 PG 变量，Compose 默认）。显式选 postgres 时连接失败会报错，避免静默丢失事件。事件批次写入成功后才替换内存会话，进程崩溃时无法保证两者原子一致。
- 如需投递，先让 API 使用 sqlite 或 postgres，再在相同目录和存储配置下为发送进程设置 WEBHOOK_URL、WEBHOOK_SECRET，运行 python webhook.py。只允许 HTTPS 或回环 HTTP。默认不联外。Compose 中可通过 docker compose exec -e WEBHOOK_URL -e WEBHOOK_SECRET api python webhook.py 传入已设置的环境变量。
- 单消费者每次按序投递最多 100 条。X-Event-Id 用于接收端去重。X-Signature 约定为 sha256= 加原始请求体字节的 HMAC-SHA256 小写十六进制摘要。接收端以 webhook.verify(raw_bytes, signature) 验证。仅 2xx 标记成功，失败保留并停止，重跑命令重试。未配置定时任务。回环测试使用虚构密钥，覆盖 503 后重试、204 确认及篡改拒绝。
- Docker Compose 下已验证 PostgreSQL 和 pgvector。真实模型和外部收件端未联调。Redis 未接入。仓库无另附契约原文，签名头、载荷、错误码类型等未指定细节为演示约定。
