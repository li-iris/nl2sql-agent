# 租房数据问数 Agent（NL2SQL）

一家悉尼租房中介的老板用自然语言提问（"这个月有多少套房在出租？""截至 12 月有几套房累计欠租？"），Agent 自动生成 SQL、执行前预检、出错自修正，在只读数据库上返回结果。数据来自同一作者搭建的 dbt 数据仓库（bronze → silver → gold，约 60 个模型、约 230 条数据测试）。

**真实数据从不离开老板的电脑。** 开发与评测在模拟库 `rental_dwh_sim` 上进行：真实库复制而来，录入缺失的月份按业务规律补齐并标记 `[assumed]`。

## 架构

```
问题 ─► build：语义层 + 动态 few-shot（从 14 个示例里按字符二元组相似度选 3 个）+ 前几轮对话
     ─► generate：大模型写 SQL（Groq gpt-oss-120b，temperature 0）
     ─► precheck：① 只允许单条 SELECT/WITH  ② EXPLAIN 检查表名、字段、语法（不真正执行）
     ─► execute：只读账号 + 只读事务 + 10 秒超时 + 最多 50 行
     ─► 出错 → fix：把数据库报错原文发回模型重写，最多 2 次；仍失败就如实返回失败，不编数字
     ─► finish：记日志（问题、SQL、耗时、token，不记结果行）
多轮追问：LangGraph checkpoint，按 thread_id 记住前几轮的问题和 SQL
```

| 文件 | 作用 |
|---|---|
| `semantic.yaml` | 语义层：8 张表的业务含义、敏感/排除字段、指标口径、时间/边界词/空值/窗口函数等规则 |
| `nl2sql.py` | 提示词构建、动态 few-shot、表召回、安全检查、只读执行 |
| `graph.py` | LangGraph 流程（上面的 6 个节点 + 两处条件边） |
| `api.py` | FastAPI：`POST /ask`、`GET /ask/stream`（SSE 逐节点推送）、`/health` |
| `mcp_server.py` | MCP 工具 `describe_data`、`ask_rental_data`，结果出本机前脱敏 |
| `app_streamlit.py` | 演示页：每一问显示 SQL、出错与修正过程、结果表；默认脱敏 |
| `privacy.py` | 地址、姓名等列换成稳定假名（同一真实值 → 同一假名，不影响分组计数） |
| `testset_v2.py` / `testset_v3.py` | 测试集：31 题 / 79 题（含换问法、多轮、拒答） |
| `eval_run_v2.py` / `eval_run_v3.py` | 执行准确率评测（标准 SQL 现场算答案，数值容差比对） |
| `compare_modes.py` | 方案对比：零样本 / 固定 few-shot / 动态 few-shot / 表召回 / 自修正 / 组合 |
| `build_stress_db.py` / `bench_sql.py` | 压测库与查询耗时基准 |
| `test_safety.py` | SQL 安全检查单元测试 |
| `Dockerfile` / `docker-compose.yml` | 容器化；GitHub Actions 构建镜像并冒烟测试 `/health` |

## 结果

| 评测 | 数据 | 结果 |
|---|---|---|
| v1 | 14 题 | 79% |
| v2 → v2.1 | 31 题（修语义层、修评测器） | 90% → 94% |
| LangGraph 版 | 同 31 题 | 30/31 = 97%（固定 few-shot 基线同为 97%，**说明题目已饱和**，所以扩到 v3） |
| v3 | 79 题：v2 31 + 换问法 15 + 新口径 22 + 多轮 6 + 拒答 5 | 标准 SQL 全部可执行；Agent 评测待跑 |
| SQL 安全单元测试 | 10 条 | 10/10 |

压测（`rental_dwh_stress`：模拟库复制后房产 ×10、时间 ×2，仅用于测性能）：

| 库 | 规模 | 74 条标准 SQL 中位数 | P95 | 最慢 |
|---|---|---|---|---|
| sim | 149 套房，月度表 2,410 行 | 0.5 ms | 3.4 ms | 8 ms |
| stress | 1,490 套房，月度表 48,200 行 | 2.0 ms | 85 ms | 583 ms |
| stress + 复合索引 | 同上 | 1.5 ms | 41 ms | 297 ms |

结论：绝大部分查询在毫秒级，一次问数的耗时主要在大模型生成；唯一的瓶颈是累计欠租的窗口函数（数据 ×20，耗时 ×70），索引减半，下一步是用 dbt 预计算累计余额。

## 踩过的坑（节选）

- **错题根因在说明书，不在模型**：v1 的 3 道错题里有 2 道是语义层写错（指标指向了错误的列、口径写死了月份）。之后定流程：改数仓模型 → 同步语义层 → 跑评测回归。
- **窗口函数先过滤后开窗**：模型在开窗前按月份 WHERE，累计余额被截断 → `window_rule`：先在全部历史上开窗，外层再筛月份。
- **选错表的根因是数据覆盖不全**："一共多少房间"答 30，因为房间表只录了 5 套 → 补一张覆盖全部房产的房型表 + 负向说明。
- **NULL 语义**：`GREATEST(x, 0)` 把 NULL 变成 0，平均空置天数从 32.5 掉到 19。
- **评测器和标准答案也要审**：字符串匹配把 32.548 判错 → 改数值容差；两道题的标准答案口径本身错了。
- **随机数被缓存**：补数脚本里相关子查询的 `random()` 被 PostgreSQL 缓存 → 改用 `md5(property_id || 月份)` 派生的确定性伪随机，可复现。
- **依赖锁版本**：mcp 2.x 改了接口名 → `mcp<2`。

## 安全与隐私

- 只读角色 `nl2sql_ro`（只授 gold/entry 的 SELECT，`default_transaction_read_only`，`statement_timeout` 10 s）
- 代码层：只允许单条 SELECT/WITH，EXPLAIN 预检，结果最多 50 行
- 语义层排除签证日期等字段；查询日志不记结果行；MCP 与演示页对地址、姓名脱敏
- 真实库 `rental_dwh` 只在老板电脑上；所有评测、压测在模拟库或压测库上进行

## 运行

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt          # 含 mcp<2
echo "GROQ_API_KEY=..." > .env           # 不要提交（已在 .gitignore）
export PGDATABASE=rental_dwh_sim PGUSER=nl2sql_ro

python ask.py "一共管理多少套房产？"        # 单轮命令行
uvicorn api:api --port 8000              # API
streamlit run app_streamlit.py           # 演示页
python test_mcp.py                       # MCP 自测
python eval_run_v3.py --gold-only        # 先验证标准答案（不调模型）
python eval_run_v3.py                    # 全量评测（断点续跑）
python test_safety.py
```

## 已知局限

- 测试集 31 题已饱和，LangGraph 与固定 few-shot 准确率相同；v3（79 题）的 Agent 结果待补
- 31 题回归中自修正一次都没有触发，自修正的实际收益还没有被测出来
- LangGraph 版平均 18.5 s，固定 few-shot 版 5.3 s，慢的原因（动态 few-shot、EXPLAIN 额外连接、限流重试）待拆分
- 模拟库里补齐的数据只用于测试 Agent 的 SQL 能力，不代表真实经营数字
