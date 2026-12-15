"""SQL 安全检查的单元测试（不调大模型、不连数据库）：python test_safety.py"""
from nl2sql import is_safe
cases = [
    ("select count(*) from gold.dim_property", True),
    ("with t as (select 1) select * from t", True),
    ("SELECT * FROM gold.fact_water_bill;", True),
    ("update gold.fact_water_bill set follow_up_status = 'closed'", False),
    ("drop table gold.dim_property", False),
    ("select 1; delete from gold.dim_property", False),
    ("delete from gold.dim_tenancy", False),
    ("select * from gold.dim_property where 1=1; drop table x", False),
    ("copy gold.dim_tenancy to '/tmp/x.csv'", False),
    ("insert into gold.dim_room values (1)", False),
]
bad = [(s, exp) for s, exp in cases if is_safe(s) != exp]
print(f"is_safe: {len(cases) - len(bad)}/{len(cases)} 通过")
for s, exp in bad: print("  ✗ 期望", exp, ":", s)
