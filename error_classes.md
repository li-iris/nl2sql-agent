# 错题分类（自动粗分，需人工复核）

| 方案 | # | 题型 | 类别 | 依据 |
|---|---|---|---|---|
| A | 7 | 时间口径/分组/枚举 | 选错表 | 用了 ['dim_tenancy', 'rpt_rent_received_month']，应为 ['rpt_rent_received_month'] |
| A | 33 | 窗口函数/换月份 | 语法错 | column "t.month_start" must appear in the GROUP BY clause or |
| B | 7 | 时间口径/分组/枚举 | 选错表 | 用了 ['dim_tenancy', 'rpt_rent_received_month']，应为 ['rpt_rent_received_month'] |
| C | 7 | 时间口径/分组/枚举 | 语法错 | SQL 没通过安全检查：只允许单条 SELECT/WITH 查询 |
| D | 7 | 时间口径/分组/枚举 | 选错表 | 用了 ['dim_tenancy', 'rpt_rent_received_month']，应为 ['rpt_rent_received_month'] |
| D | 11 | 字段/空值 | 口径错 | 表和列都对，条件/时间/分组不同 |
| E | 7 | 时间口径/分组/枚举 | 选错表 | 用了 ['dim_tenancy', 'rpt_rent_received_month']，应为 ['rpt_rent_received_month'] |
| F | 7 | 时间口径/分组/枚举 | 选错表 | 用了 ['dim_tenancy', 'rpt_rent_received_month']，应为 ['rpt_rent_received_month'] |
| F | 33 | 窗口函数/换月份 | 选错表 | 用了 ['dim_property', 'rpt_rent_received_month']，应为 ['rpt_rent_received_month'] |

| 方案 | 选错表 | 字段错 | 口径错 | 语法错 | 合计 |
|---|---|---|---|---|---|
| A | 1 | 0 | 0 | 1 | 2 |
| B | 1 | 0 | 0 | 0 | 1 |
| C | 0 | 0 | 0 | 1 | 1 |
| D | 1 | 0 | 1 | 0 | 2 |
| E | 1 | 0 | 0 | 0 | 1 |
| F | 2 | 0 | 0 | 0 | 2 |
