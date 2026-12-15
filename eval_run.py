import os, re, sys, subprocess, psycopg
os.environ.setdefault("PGDATABASE", "rental_dwh_sim")
DB = os.environ["PGDATABASE"]
LAST = "(select max(month_start) from gold.fact_rent_roll_month)"
T = [
 (1, "一共有多少个房间？", "select sum(bedrooms) from entry.property_layout"),
 (3, "我们手上的房子加起来总共有几间卧室？", "select sum(bedrooms) from entry.property_layout"),
 (4, "三室以上的房子有多少套？", "select count(*) from entry.property_layout where bedrooms >= 3"),
 (5, "超过两个卫生间的房子有几套？", "select count(*) from entry.property_layout where bathrooms > 2"),
 (6, "这个月一共有多少套房在出租？", f"select count(distinct property_id) from gold.fact_rent_roll_month where month_start = {LAST} and days_with_tenancy > 0"),
 (9, "最近6个月每个月有多少套房在出租？", f"select count(distinct property_id) from gold.fact_rent_roll_month where month_start >= {LAST} - interval '5 month' and days_with_tenancy > 0 group by month_start order by month_start"),
 (10, "一共有多少个换租案例？", "select count(*) from gold.fact_turnover_case"),
 (11, "平均空置天数是多少？", "select round(avg(vacancy_days), 1) from gold.fact_turnover_case"),
 (13, "一共查过多少次房？", "select count(*) from gold.fact_inspection_notice where notice_type = 'routine'"),
 (16, "截至2025年12月，有几套房累计欠租？", "with bal as (select property_id, month_start, sum(recorded_minus_expected_aud) over (partition by property_id order by month_start) as rb from gold.fact_rent_roll_month) select count(*) from bal where month_start = date '2025-12-01' and rb < 0"),
 (17, "消防检查一共做了多少次？", "select count(*) from gold.fact_inspection_notice where notice_type = 'fire'"),
 (18, "2025年12月的应收租金一共多少？", "select round(sum(expected_rent_aud), 2) from gold.fact_rent_roll_month where month_start = date '2025-12-01'"),
 (19, "两个卫生间以上的房子有几套？", "select count(*) from entry.property_layout where bathrooms >= 2"),
 (20, "上个月有多少套房在出租？", f"select count(distinct property_id) from gold.fact_rent_roll_month where month_start = {LAST} - interval '1 month' and days_with_tenancy > 0"),
]
PENDING = {7: "整租/单租应收（rent_basis 口径待定）", 8: "周租最高前5（是否只看在租待定）",
           12: "未办完换租（步骤表未入语义层）", 14: "最近3个月查房（generate_series 规则待加）",
           15: "查房最多前5（并列规则待加）"}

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
    cands = {str(f), f"{f:.2f}", f"{f:.1f}", f"{f:,.2f}"}
    if f == int(f): cands |= {str(int(f)), f"{int(f):,}"}
    return any(re.search(r'(?<![\d.])' + re.escape(c) + r'(?![\d])', text) for c in cands)

conn = psycopg.connect(f"dbname={DB}")
lines = ["| # | 问题 | 标准答案 | 判定 | 秒 |", "|---|---|---|---|---|"]
ok = 0
import time
for no, q, sql in T:
    with conn.cursor() as cur:
        cur.execute(sql); gold = cur.fetchall()
    g = nums(gold)
    t0 = time.time()
    try:
        p = subprocess.run([sys.executable, "ask.py", q], input=q + "\n", capture_output=True, text=True, timeout=120)
        out = p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        out = "TIMEOUT"
    sec = round(time.time() - t0)
    hit = bool(g) and all(found(x, out) for x in g)
    ok += hit
    mark = "✅" if hit else "❌"
    lines.append(f"| {no} | {q} | {', '.join(str(x) for x in g)} | {mark} | {sec} |")
    with open(f"eval_out_{no}.txt", "w") as fh: fh.write(out)
    print(no, mark, sec, "s", flush=True)
for no, why in PENDING.items():
    lines.append(f"| {no} | {why} | 口径待定 | – | – |")
lines.append(f"\n准确率：{ok}/{len(T)} = {ok/len(T):.0%}（{len(PENDING)} 题口径待定不计）")
open("eval_result.md", "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
