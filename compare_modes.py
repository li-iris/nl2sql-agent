"""P5 方案对比：同一套测试题，分别用 6 种方案跑，比执行准确率、耗时、token、自修正次数。
用法：
  python3 compare_modes.py                 全部方案、全部题（约 31×6 次调用，后台跑 20–40 分钟）
  python3 compare_modes.py --modes A,E     只跑某几种方案
  python3 compare_modes.py --only 7,14     只跑某几题（调试用）
  python3 compare_modes.py --check-pool    只检查 few-shot 示例池的 SQL 能不能跑（不调模型）
"""
import os, re, sys, json, time
import yaml, psycopg
from testset_v2 import T
import nl2sql

MODES = {
    "A": ("零样本",            dict(fewshot="none")),
    "B": ("固定 few-shot",     dict(fewshot="static")),            # = 现在 ask.py 的做法（基线）
    "C": ("动态 few-shot",     dict(fewshot="dynamic")),
    "D": ("表结构召回",         dict(fewshot="static", recall=True)),
    "E": ("自修正",            dict(fewshot="static", fix=2)),
    "F": ("组合 C+D+E",        dict(fewshot="dynamic", recall=True, fix=2)),
    "G": ("LangGraph 图（动态few-shot+EXPLAIN预检+自修正≤2）", dict(graph=True)),
}
# 判定：和 eval_run_v2 同一套（数值容差）
def nums(rows):
    out = []
    for r in rows:
        for v in r:
            if v is None: continue
            try: f = float(v)
            except Exception: continue
            out.append(f)
    return out

def found(f, text):
    # v2.1: 数值容差判定。标准答案有 d 位小数，模型输出里任一数字与它相差 < 0.5×10^-d 就算命中
    # （模型答 32.548… 而标准是 32.5 时，旧版按字符串找「32.5」会误判为错）。
    d = len(repr(f).split('.')[1].rstrip('0')) if '.' in repr(f) else 0
    tol = 0.5 * 10 ** (-d) if d else 0.5
    for m in re.finditer(r'-?\d[\d,]*\.?\d*', text):
        try: n = float(m.group().replace(',', ''))
        except ValueError: continue
        if abs(n - f) < tol + 1e-9: return True
    return False



def arg(name):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else None


conn = psycopg.connect(f"dbname={os.environ.get('PGDATABASE', 'rental_dwh_sim')}")

if "--check-pool" in sys.argv:
    for ex in nl2sql.POOL:
        try:
            with conn.cursor() as cur:
                cur.execute(ex["sql"]); print("✅", ex["q"], "→", cur.fetchall()[:3])
        except Exception as e:
            conn.rollback(); print("❌", ex["q"], "→", str(e).split("\n")[0])
    sys.exit(0)

modes = (arg("--modes") or ",".join(MODES)).split(",")
only = set(int(x) for x in arg("--only").split(",")) if arg("--only") else None
tests = [t for t in T if not only or t[0] in only]

gold = {}
for no, cat, q, sql in tests:
    with conn.cursor() as cur:
        cur.execute(sql); gold[no] = nums(cur.fetchall())

summary, detail = [], open("compare_detail.jsonl", "a", encoding="utf-8")
for m in modes:
    label, kw = MODES[m]
    ok = sec = tok = wait = fixed = 0
    marks = {}
    for no, cat, q, sql in tests:
        try:
            if kw.get("graph"):
                import graph
                r = graph.ask(q, f"eval-{m}-{no}-{time.time()}")
            else:
                r = nl2sql.answer(q, **kw)
        except Exception as e:
            r = {"sql": "", "rows": [], "tries": [{"sql": "", "error": str(e)[:200]}], "tokens": 0, "seconds": 0, "rate_wait": 0}
        text = str(r["rows"])
        hit = bool(gold[no]) and bool(r["rows"]) and all(found(x, text) for x in gold[no])
        ok += hit; sec += r["seconds"]; tok += r["tokens"]; wait += r["rate_wait"]
        fixed += hit and len(r["tries"]) > 1
        last_err = r["tries"][-1]["error"] if r["tries"] else None
        marks[no] = "✅" if hit else ("💥" if last_err else "❌")       # 💥=最后还报错（语法/执行错）；❌=能跑但结果不对
        detail.write(json.dumps({"mode": m, "no": no, "cat": cat, "q": q, "hit": hit, "tries": r["tries"],
                                 "rows": text[:300], "gold": gold[no]}, ensure_ascii=False, default=str) + "\n")
        print(m, no, marks[no], r["seconds"], "s", flush=True)
    n = len(tests)
    summary.append((m, label, ok, n, sec / n, tok / n, wait / n, fixed, marks))

lines = ["| 方案 | 说明 | 准确率 | 平均秒 | 其中限流等待秒 | 平均 token | 靠自修正救回 |", "|---|---|---|---|---|---|---|"]
for m, label, ok, n, s, t, w, f, _ in summary:
    lines.append(f"| {m} | {label} | {ok}/{n} = {ok/n:.0%} | {s:.1f} | {w:.1f} | {t:.0f} | {f} |")
lines += ["", "逐题：✅ 对 / ❌ 能跑但结果错 / 💥 最后仍报错", "| # | 题型 | " + " | ".join(summary_m[0] for summary_m in summary) + " |",
          "|---|---|" + "---|" * len(summary)]
for no, cat, q, sql in tests:
    lines.append(f"| {no} | {cat} | " + " | ".join(s[8][no] for s in summary) + " |")
open("compare_result.md", "w", encoding="utf-8").write("\n".join(lines) + "\n")
print("\n".join(lines))
