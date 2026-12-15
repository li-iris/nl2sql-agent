"""P6：用 LangGraph 把 nl2sql.answer() 的固定流程改成图。
节点：build → generate → precheck → execute → finish；出错走 fix 回到 generate。
多轮：同一个 thread_id 的历史问答会带进下一轮提示词（支持「那上个月呢」这种追问）。"""
import os, sys, time
from typing import TypedDict, Any
import psycopg
from langgraph.graph import StateGraph, START, END
try:
    from langgraph.checkpoint.memory import InMemorySaver
except ImportError:
    from langgraph.checkpoint.memory import MemorySaver as InMemorySaver
from nl2sql import build_prompt, chat, is_safe, run_sql

MAX_FIX = int(os.getenv("MAX_FIX", "2"))         # 最多自修正几次
FEWSHOT = os.getenv("FEWSHOT", "dynamic")        # static / dynamic / none
RECALL = os.getenv("RECALL", "0") == "1"         # 是否做表召回
HISTORY_TURNS = 3                                # 追问时最多带前几轮


class State(TypedDict, total=False):
    question: str
    history: list          # [{"q":..., "sql":...}] 之前几轮成功的问答
    messages: list         # 发给模型的对话
    sql: str
    error: str
    cols: list
    rows: Any
    attempts: int          # 已经生成过几次 SQL
    tries: list            # 每次尝试的 sql + error，方便评测和讲解
    tokens: int
    waited: float
    t0: float
    status: str            # ok / failed


def build(s: State) -> State:
    """召回表 + 拼系统提示词，并把最近几轮问答作为上下文（多轮追问）"""
    msgs = [{"role": "system", "content": build_prompt(s["question"], FEWSHOT, RECALL)}]
    for h in (s.get("history") or [])[-HISTORY_TURNS:]:
        msgs += [{"role": "user", "content": h["q"]}, {"role": "assistant", "content": h["sql"]}]
    msgs.append({"role": "user", "content": s["question"]})
    return {"messages": msgs, "attempts": 0, "tries": [], "tokens": 0, "waited": 0.0,
            "error": "", "sql": "", "cols": [], "rows": [], "t0": time.time(), "status": ""}


def generate(s: State) -> State:
    sql, tok, w = chat(s["messages"])
    return {"sql": sql, "attempts": s["attempts"] + 1,
            "tokens": s["tokens"] + tok, "waited": s["waited"] + w, "error": ""}


def precheck(s: State) -> State:
    """执行前两道关：① 只允许单条只读查询 ② EXPLAIN 不真正跑，只检查表名/字段/语法"""
    sql = s["sql"]
    if not is_safe(sql):
        return {"error": "SQL 没通过安全检查：只允许单条 SELECT/WITH 查询"}
    try:
        with psycopg.connect(f"dbname={os.environ.get('PGDATABASE', 'rental_dwh')}",
                             options="-c default_transaction_read_only=on") as conn:
            conn.execute(f"explain {sql.rstrip(';')}")
    except Exception as e:
        return {"error": "预检失败：" + str(e).split("\n")[0]}
    return {"error": ""}


def execute(s: State) -> State:
    try:
        cols, rows = run_sql(s["sql"])
        return {"cols": cols, "rows": rows, "error": ""}
    except Exception as e:
        return {"error": "执行报错：" + str(e).split("\n")[0]}


def fix(s: State) -> State:
    """把出错的 SQL 和错误信息回传给模型，让它改"""
    tries = s["tries"] + [{"sql": s["sql"], "error": s["error"]}]
    msgs = s["messages"] + [
        {"role": "assistant", "content": s["sql"]},
        {"role": "user", "content": f"这条 SQL 有问题：{s['error']}\n请改正后只输出新的 SQL。"}]
    return {"messages": msgs, "tries": tries}


import json, datetime
LOG = os.getenv("QUERY_LOG", "logs/queries.jsonl")


def log_query(s, ok):
    rec = {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "question": s["question"],
           "sql": s["sql"], "status": "ok" if ok else "failed", "attempts": s["attempts"],
           "error": s.get("error") or None, "tokens": s["tokens"],
           "seconds": round(time.time() - s["t0"], 2), "db_user": os.environ.get("PGUSER", "default")}
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + chr(10))


def finish(s: State) -> State:
    ok = not s.get("error")
    log_query(s, ok)
    tries = s["tries"] + [{"sql": s["sql"], "error": s.get("error") or None}]
    hist = s.get("history") or []
    if ok:
        hist = hist + [{"q": s["question"], "sql": s["sql"]}]
    return {"status": "ok" if ok else "failed", "tries": tries, "history": hist}


def route_after_check(s: State) -> str:
    if not s.get("error"):
        return "ok"
    return "fix" if s["attempts"] <= MAX_FIX else "give_up"


g = StateGraph(State)
for name, fn in [("build", build), ("generate", generate), ("precheck", precheck),
                 ("execute", execute), ("fix", fix), ("finish", finish)]:
    g.add_node(name, fn)
g.add_edge(START, "build")
g.add_edge("build", "generate")
g.add_edge("generate", "precheck")
g.add_conditional_edges("precheck", route_after_check,
                        {"ok": "execute", "fix": "fix", "give_up": "finish"})
g.add_conditional_edges("execute", route_after_check,
                        {"ok": "finish", "fix": "fix", "give_up": "finish"})
g.add_edge("fix", "generate")
g.add_edge("finish", END)
app = g.compile(checkpointer=InMemorySaver())


def ask(question: str, thread_id: str = "cli") -> dict:
    """给评测脚本和 FastAPI 用的统一入口：返回和 nl2sql.answer() 一样的字段"""
    out = app.invoke({"question": question}, config={"configurable": {"thread_id": thread_id}})
    return {"sql": out["sql"], "cols": out.get("cols", []), "rows": out.get("rows", []),
            "tries": out["tries"], "tokens": out["tokens"], "status": out["status"],
            "seconds": round(time.time() - out["t0"], 1), "rate_wait": out["waited"]}


if __name__ == "__main__":
    if len(sys.argv) > 1:                          # 单问：python graph.py 一共多少套房产
        qs = [" ".join(sys.argv[1:])]
    else:                                          # 多轮：直接 python graph.py 进入对话，空行退出
        qs = None
    tid = f"cli-{int(time.time())}"
    while True:
        q = qs.pop(0) if qs else (input("\n问：").strip() if qs is None else "")
        if not q:
            break
        r = ask(q, tid)
        for i, t in enumerate(r["tries"], 1):
            print(f"  第{i}次 SQL：{t['sql']}" + (f"\n    ✗ {t['error']}" if t["error"] else ""))
        print("结果列：", r["cols"])
        for row in r["rows"][:10]:
            print(" ", row)
        print(f"[{r['status']}] {len(r['rows'])} 行 | {r['seconds']}s | token {r['tokens']} | 限流等待 {r['rate_wait']:.0f}s")
        if qs is not None and not qs:
            break
