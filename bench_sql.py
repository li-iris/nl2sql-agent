"""压测：把测试集 v3 的 53 条标准 SQL 在不同库上各跑 5 次，比较耗时（不调大模型）。
  python bench_sql.py rental_dwh_sim
  python bench_sql.py rental_dwh_stress
  python bench_sql.py rental_dwh_stress --index     先在压测库建索引再测（只允许压测库）
目的：回答「数据量变大以后慢在哪」——SQL 本身是毫秒级，还是大模型生成那几秒。"""
import sys, time, statistics, psycopg
from testset_v3 import T3, C
db = sys.argv[1]
INDEXES = ["create index if not exists ix_rr_prop_month on gold.fact_rent_roll_month (property_id, month_start)",
           "create index if not exists ix_rr_month on gold.fact_rent_roll_month (month_start)",
           "create index if not exists ix_rpt_prop_month on gold.rpt_rent_received_month (property_id, month_start)",
           "create index if not exists ix_insp_type_date on gold.fact_inspection_notice (notice_type, notice_date)",
           "create index if not exists ix_water_status on gold.fact_water_bill (follow_up_status, invoice_status)"]
with psycopg.connect(f"dbname={db}", autocommit=True) as c:
    if "--index" in sys.argv:
        assert db == "rental_dwh_stress", "只在压测库建索引"
        for s in INDEXES: c.execute(s)
        c.execute("analyze")
    res = []
    for no, cat, q, sql in T3 + [(n, cat, q2, s) for n, cat, q1, q2, s in C]:
        ts = []
        for _ in range(5):
            t0 = time.perf_counter(); c.execute(sql).fetchall(); ts.append((time.perf_counter() - t0) * 1000)
        res.append((statistics.median(ts), no, q))
    res.sort(reverse=True)
    ms = [r[0] for r in res]
    print(f"{db}{' +索引' if '--index' in sys.argv else ''}：{len(ms)} 条 SQL，中位数 {statistics.median(ms):.1f} ms，"
          f"P95 {sorted(ms)[int(len(ms)*0.95)-1]:.1f} ms，最慢 {ms[0]:.1f} ms")
    for m, no, q in res[:5]: print(f"  {m:8.1f} ms  #{no} {q}")
