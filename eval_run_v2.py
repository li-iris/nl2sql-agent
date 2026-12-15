import os, re, sys, subprocess, psycopg
os.environ.setdefault("PGDATABASE", "rental_dwh_sim")
DB = os.environ["PGDATABASE"]
LAST = "(select max(month_start) from gold.fact_rent_roll_month)"
RPT = "gold.rpt_rent_received_month"
T = [
 # (no, 题型, 问题, 标准 SQL)
 (1, "选表", "一共有多少个房间？", "select sum(bedrooms) from gold.dim_property_layout"),
 (3, "选表/换问法", "我们手上的房子加起来总共有几间卧室？", "select sum(bedrooms) from gold.dim_property_layout"),
 (4, "边界词", "三室以上的房子有多少套？", "select count(*) from gold.dim_property_layout where bedrooms >= 3"),
 (5, "边界词", "超过两个卫生间的房子有几套？", "select count(*) from gold.dim_property_layout where bathrooms > 2"),
 (6, "时间口径", "这个月一共有多少套房在出租？", f"select count(distinct property_id) from gold.fact_rent_roll_month where month_start = {LAST} and days_with_tenancy > 0"),
 (7, "时间口径/分组/枚举", "这个月整租和单租的应收租金各是多少？", f"select case when rent_basis = 'unit_rent' then '整租' else '单租' end, round(sum(expected_rent_with_rules_aud), 2) from {RPT} where month_start = (select max(month_start) from {RPT}) and rent_basis in ('unit_rent', 'room_rent', 'room_rents_estimated') group by 1 order by 1"),
 (9, "时间窗口", "最近6个月每个月有多少套房在出租？", f"select count(distinct property_id) from gold.fact_rent_roll_month where month_start >= {LAST} - interval '5 month' and days_with_tenancy > 0 group by month_start order by month_start"),
 (10, "计数", "一共有多少个换租案例？", "select count(*) from gold.fact_turnover_case"),
 (11, "字段/空值", "平均空置天数是多少？", "select round(avg(vacancy_days), 1) from gold.fact_turnover_case"),
 (13, "枚举口径", "一共查过多少次房？", "select count(*) from gold.fact_inspection_notice where notice_type = 'routine'"),
 (14, "时间窗口", "最近3个月每个月有几次查房？", "select count(*) from gold.fact_inspection_notice where notice_type = 'routine' and notice_date >= date_trunc('month', (select max(notice_date) from gold.fact_inspection_notice where notice_type = 'routine')) - interval '2 month' group by date_trunc('month', notice_date) order by 1"),
 (16, "窗口函数/口径", "截至2025年12月，有几套房累计欠租？", f"with bal as (select property_id, month_start, sum(recorded_minus_expected_with_rules_aud) over (partition by property_id order by month_start) as rb from {RPT}) select count(*) from bal where month_start = date '2025-12-01' and rb < 0"),
 (17, "枚举口径", "消防检查一共做了多少次？", "select count(*) from gold.fact_inspection_notice where notice_type = 'fire'"),
 (18, "聚合/口径", "2025年12月的应收租金一共多少？", f"select round(sum(expected_rent_with_rules_aud), 2) from {RPT} where month_start = date '2025-12-01'"),
 (19, "边界词", "两个卫生间以上的房子有几套？", "select count(*) from gold.dim_property_layout where bathrooms >= 2"),
 (20, "时间口径", "上个月有多少套房在出租？", f"select count(distinct property_id) from gold.fact_rent_roll_month where month_start = {LAST} - interval '1 month' and days_with_tenancy > 0"),
 (21, "计数", "一共管理多少套房产？", "select count(*) from gold.dim_property"),
 (22, "布尔筛选", "按房间出租的房产有多少套？", "select count(*) from gold.dim_property where is_rented_by_room"),
 (23, "枚举口径", "还没给租客开发票的水费有多少笔？", "select count(*) from gold.fact_water_bill where invoice_status = 'invoice_not_sent'"),
 (24, "枚举口径", "逾期未付的水费有多少笔？", "select count(*) from gold.fact_water_bill where follow_up_status = 'payment_overdue'"),
 (25, "聚合/指定月", "2026年10月的实收租金一共多少？", f"select round(sum(total_recorded_aud), 2) from {RPT} where month_start = date '2026-10-01'"),
 (26, "聚合/口径", "2025年12月实收比应收一共差多少？", f"select round(sum(recorded_minus_expected_with_rules_aud), 2) from {RPT} where month_start = date '2025-12-01'"),
 (27, "平均/格式", "平均每套房有几个卧室？保留一位小数", "select round(avg(bedrooms), 1) from gold.dim_property_layout"),
 (28, "布尔筛选", "有多少个换租案例已经找到了下一个租客？", "select count(*) from gold.fact_turnover_case where has_next_tenant"),
 (29, "边界词/字段", "空置超过30天的换租案例有几个？", "select count(*) from gold.fact_turnover_case where vacancy_days > 30"),
 (30, "时间筛选", "2026年一共做了多少次消防检查？", "select count(*) from gold.fact_inspection_notice where notice_type = 'fire' and notice_date >= date '2026-01-01' and notice_date < date '2027-01-01'"),
 (31, "分组+平均", "三室的房子平均有几个卫生间？保留一位小数", "select round(avg(bathrooms), 1) from gold.dim_property_layout where bedrooms = 3"),
 (32, "时间范围/分组", "按月列出2026年1到6月每个月的应收租金", f"select round(sum(expected_rent_with_rules_aud), 2) from {RPT} where month_start between date '2026-01-01' and date '2026-06-01' group by month_start order by month_start"),
 (33, "窗口函数/换月份", "截至2026年11月，有几套房累计欠租？", f"with bal as (select property_id, month_start, sum(recorded_minus_expected_with_rules_aud) over (partition by property_id order by month_start) as rb from {RPT}) select count(*) from bal where month_start = date '2026-11-01' and rb < 0"),
 (34, "多指标", "水费一共有多少笔，总金额是多少？", "select count(*), round(sum(amount), 2) from gold.fact_water_bill"),
 (35, "分组计数", "查房和消防检查各做了多少次？", "select notice_type, count(*) from gold.fact_inspection_notice where notice_type in ('routine', 'fire') group by 1 order by 1"),
]
PENDING = {8: "周租最高前5（当前在租口径待定）",
           12: "未办完换租（rpt_turnover_open_items 未入语义层）",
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
    # v2.1: 数值容差判定。标准答案有 d 位小数，模型输出里任一数字与它相差 < 0.5×10^-d 就算命中
    # （模型答 32.548… 而标准是 32.5 时，旧版按字符串找「32.5」会误判为错）。
    d = len(repr(f).split('.')[1].rstrip('0')) if '.' in repr(f) else 0
    tol = 0.5 * 10 ** (-d) if d else 0.5
    for m in re.finditer(r'-?\d[\d,]*\.?\d*', text):
        try: n = float(m.group().replace(',', ''))
        except ValueError: continue
        if abs(n - f) < tol + 1e-9: return True
    return False

conn = psycopg.connect(f"dbname={DB}")
if "--gold-only" in sys.argv:
    for no, cat, q, sql in T:
        try:
            with conn.cursor() as cur:
                cur.execute(sql); print(no, q, "→", cur.fetchall())
        except Exception as e:
            conn.rollback(); print(no, q, "→ SQL 报错:", e)
    sys.exit(0)
lines = ["| # | 题型 | 问题 | 标准答案 | 判定 | 秒 |", "|---|---|---|---|---|---|"]
ok = 0
import time
for no, cat, q, sql in T:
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
    lines.append(f"| {no} | {cat} | {q} | {', '.join(str(x) for x in g)} | {mark} | {sec} |")
    with open(f"eval_out_{no}.txt", "w") as fh: fh.write(out)
    print(no, mark, sec, "s", flush=True)
for no, why in PENDING.items():
    lines.append(f"| {no} | – | {why} | 口径待定 | – | – |")
lines.append(f"\n准确率：{ok}/{len(T)} = {ok/len(T):.0%}（{len(PENDING)} 题口径待定不计）")
open("eval_result_v2_1.md", "w").write("\n".join(lines) + "\n")
print("\n".join(lines))
