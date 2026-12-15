"""第 9 步：压测库 rental_dwh_stress（单独的库，绝不碰 rental_dwh / rental_dwh_sim 的数据）。
做法：用 rental_dwh_sim 当模板复制出一个新库，然后在新库里把数据放大：
  - 房产 × K（默认 10）：每套房复制出 K-1 套「分身」，各种 id 加后缀 _sN，地址加 #N
  - 时间 × 2：所有有日期的事实表再复制一份、日期整体往前推 18 个月，相当于多了一段历史
结果大约 1500 套房 × 36 个月。只用来测查询耗时和索引效果；数字是放大出来的，不代表真实业务。
用法：python build_stress_db.py [--k 10] [--rebuild]"""
import argparse, subprocess, sys, psycopg
TARGET, TEMPLATE = "rental_dwh_stress", "rental_dwh_sim"
ap = argparse.ArgumentParser(); ap.add_argument("--k", type=int, default=10); ap.add_argument("--rebuild", action="store_true")
a = ap.parse_args()

def sh(*cmd):
    print("$", " ".join(cmd)); subprocess.run(cmd, check=True)
exists = TARGET in subprocess.run(["psql", "-Atc", "select datname from pg_database", "postgres"], capture_output=True, text=True, check=True).stdout.split()
if exists and not a.rebuild: sys.exit(f"{TARGET} 已存在；要重建请加 --rebuild")
if exists: sh("dropdb", TARGET)                       # 只会删这个名字的库
sh("createdb", "-T", TEMPLATE, TARGET)                # 模板库不能有人连着；如报错先关掉 Streamlit / psql

IDS = {"property_id", "property_key", "tenancy_id", "water_bill_id", "notice_id", "case_id"}
ADDR = {"master_address_raw", "address_raw"}
PROP_TABLES = ["dim_property", "dim_property_layout", "dim_tenancy", "fact_rent_roll_month", "rpt_rent_received_month",
               "fact_water_bill", "fact_inspection_notice", "fact_turnover_case"]
TIME_TABLES = ["dim_tenancy", "fact_rent_roll_month", "rpt_rent_received_month", "fact_water_bill", "fact_inspection_notice", "fact_turnover_case"]

with psycopg.connect(f"dbname={TARGET}", autocommit=True) as c:
    assert c.execute("select current_database()").fetchone()[0] == TARGET     # 第二道保险
    def cols(t):
        return c.execute("select column_name, data_type from information_schema.columns where table_schema='gold' and table_name=%s order by ordinal_position", (t,)).fetchall()
    before = {t: c.execute(f"select count(*) from gold.{t}").fetchone()[0] for t in PROP_TABLES}
    for t in PROP_TABLES:                                   # ① 房产 × K
        cs = cols(t)
        sel = ", ".join(f"{n} || '_s' || k" if n in IDS else f"{n} || ' #' || k" if n in ADDR else n for n, _ in cs)
        c.execute(f"insert into gold.{t} select {sel} from gold.{t} cross join generate_series(1, {a.k - 1}) k")
    for t in TIME_TABLES:                                   # ② 时间 × 2：日期往前推 18 个月
        cs = cols(t)
        sel = ", ".join(f"({n} - interval '18 month')::date" if typ == "date" else
                        f"{n} || '_t'" if n in IDS - {"property_id", "property_key"} else n for n, typ in cs)
        c.execute(f"insert into gold.{t} select {sel} from gold.{t}")
    for t in PROP_TABLES: c.execute(f"analyze gold.{t}")
    print(f"\n{'表':28} {'原来':>8} {'放大后':>9}")
    for t in PROP_TABLES:
        print(f"{t:28} {before[t]:8,} {c.execute(f'select count(*) from gold.{t}').fetchone()[0]:9,}")
    print("月份范围：", c.execute("select min(month_start), max(month_start) from gold.fact_rent_roll_month").fetchone())
