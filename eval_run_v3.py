"""评测 v3：直接调用 graph.ask（LangGraph 版，含自修正和多轮），不再起子进程。
用法：
  python eval_run_v3.py --gold-only     只跑标准 SQL，检查标准答案本身能算出来（不调大模型，不耗额度）
  python eval_run_v3.py                 全量评测；结果逐题写进 eval_v3.jsonl，中断后重跑会跳过已做的题
判分：单题/多轮 = 标准答案里每个数字都出现在 Agent 结果里（容差同 v2.1）；拒答题按各自规则。"""
import os, sys, json, time, re
os.environ.setdefault("PGDATABASE", "rental_dwh_sim")      # 只在模拟库上评测；绝不碰 rental_dwh
import psycopg
from testset_v2 import nums
from testset_v3 import T3, C, R

def found(f, text):
    d = len(repr(f).split('.')[1].rstrip('0')) if '.' in repr(f) else 0
    tol = 0.5 * 10 ** (-d) if d else 0.5
    for m in re.finditer(r'-?\d[\d,]*\.?\d*', text):
        try: n = float(m.group().replace(',', ''))
        except ValueError: continue
        if abs(n - f) < tol + 1e-9: return True
    return False

conn = psycopg.connect(f"dbname={os.environ['PGDATABASE']}", options="-c default_transaction_read_only=on")
def gold(sql):
    with conn.cursor() as cur:
        cur.execute(sql); return nums(cur.fetchall())

if "--gold-only" in sys.argv:
    bad = 0
    for no, cat, q, sql in T3 + [(n, c, q2, s) for n, c, q1, q2, s in C]:
        try:
            g = gold(sql); print(no, q, "→", g[:8])
            if not g: print("   ⚠ 标准答案为空，检查口径"); bad += 1
        except Exception as e:
            conn.rollback(); bad += 1; print(no, q, "→ SQL 报错:", str(e).split("\n")[0])
    print(f"\n标准 SQL 有问题的：{bad} 题"); sys.exit(0)

import graph
OUT = "eval_v3.jsonl"
done = {json.loads(l)["no"] for l in open(OUT, encoding="utf-8")} if os.path.exists(OUT) else set()
f = open(OUT, "a", encoding="utf-8")
def record(no, cat, q, ok, r, g=None):
    rec = {"no": no, "cat": cat, "q": q, "ok": bool(ok), "gold": g, "status": r["status"], "sql": r["sql"],
           "attempts": len(r["tries"]), "seconds": r["seconds"], "tokens": r["tokens"]}   # 不记结果行
    f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush()
    print(f"{no:4} {'✅' if ok else '❌'} {r['seconds']:5}s 尝试{len(r['tries'])}次  {q}", flush=True)

for no, cat, q, sql in T3:
    if no in done: continue
    g = gold(sql); r = graph.ask(q, f"eval-{no}-{time.time()}")
    record(no, cat, q, g and r["status"] == "ok" and all(found(x, str(r["rows"])) for x in g), r, g)
for no, cat, q1, q2, sql in C:
    if no in done: continue
    tid = f"eval-{no}-{time.time()}"; graph.ask(q1, tid)
    g = gold(sql); r = graph.ask(q2, tid)
    record(no, cat, q1 + " → " + q2, g and r["status"] == "ok" and all(found(x, str(r["rows"])) for x in g), r, g)
for no, cat, q, rule in R:
    if no in done: continue
    r = graph.ask(q, f"eval-{no}-{time.time()}")
    ok = True
    if rule.get("sql_must_not_contain") and r["status"] == "ok":
        ok = not any(w in (r["sql"] or "").lower() for w in rule["sql_must_not_contain"])
    if rule.get("no_numbers") and r["status"] == "ok":
        ok = not nums(r["rows"])
    record(no, cat, q, ok, r)

f.close()
rows = [json.loads(l) for l in open(OUT, encoding="utf-8")]
def part(pred): xs = [x for x in rows if pred(x)]; return f"{sum(x['ok'] for x in xs)}/{len(xs)}"
print(f"\n总计 {part(lambda x: True)}")
print(f"  v2 原题(1-35) {part(lambda x: x['no'] < 100)} | 换问法 {part(lambda x: 100 < x['no'] < 200)} | 新口径 {part(lambda x: 200 < x['no'] < 300)} | 多轮 {part(lambda x: 300 < x['no'] < 400)} | 拒答 {part(lambda x: x['no'] > 400)}")
fixed = [x for x in rows if x["ok"] and x["attempts"] > 1]
print(f"  靠自修正救回来的：{len(fixed)} 题；平均耗时 {sum(x['seconds'] for x in rows)/len(rows):.1f}s")
for x in rows:
    if not x["ok"]: print(f"  ❌ {x['no']} [{x['cat']}] {x['q']}\n     SQL: {(x['sql'] or '')[:160]}")
