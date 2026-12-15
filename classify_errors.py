"""P5 错题分类：读 compare_detail.jsonl，把每道错题自动归到 4 类，再出一张统计表。
规则（先自动粗分，再人工复核）：
  语法错  = 最后一次执行仍报错（💥）
  选错表  = 模型 SQL 用到的表 和 标准 SQL 的表不一样
  字段错  = 表对了，但用到的列和标准 SQL 不一样
  口径错  = 表和列都对，结果还是不对（筛选条件 / 时间 / 分组等业务口径不同）
用法：python3 classify_errors.py   （输出 error_classes.md）
"""
import json, re
from collections import Counter, defaultdict
from testset_v2 import T

GOLD = {no: sql for no, cat, q, sql in T}
COLS = set()
for sql in GOLD.values():
    COLS |= set(re.findall(r"\b[a-z_]{4,}\b", sql.lower()))


def tables(sql):
    return set(re.findall(r"\bgold\.([a-z_]+)", sql.lower()))


def columns(sql):
    words = set(re.findall(r"\b[a-z_]{4,}\b", sql.lower()))
    return {w for w in words if "_" in w} - tables(sql)


def classify(rec):
    last = rec["tries"][-1] if rec["tries"] else {"sql": "", "error": "无输出"}
    if last.get("error"):
        return "语法错", last["error"][:60]
    gold = GOLD[rec["no"]]
    mt, gt = tables(last["sql"]), tables(gold)
    if mt != gt:
        return "选错表", f"用了 {sorted(mt)}，应为 {sorted(gt)}"
    mc, gc = columns(last["sql"]), columns(gold)
    if not gc <= mc:
        return "字段错", f"缺 {sorted(gc - mc)}"
    return "口径错", "表和列都对，条件/时间/分组不同"


recs = [json.loads(l) for l in open("compare_detail.jsonl", encoding="utf-8")]
by_mode = defaultdict(Counter)
lines = ["# 错题分类（自动粗分，需人工复核）", "", "| 方案 | # | 题型 | 类别 | 依据 |", "|---|---|---|---|---|"]
for r in recs:
    if r["hit"]:
        continue
    c, why = classify(r)
    by_mode[r["mode"]][c] += 1
    lines.append(f"| {r['mode']} | {r['no']} | {r['cat']} | {c} | {why} |")
cats = ["选错表", "字段错", "口径错", "语法错"]
lines += ["", "| 方案 | " + " | ".join(cats) + " | 合计 |", "|---|" + "---|" * (len(cats) + 1)]
for m in sorted(by_mode):
    lines.append(f"| {m} | " + " | ".join(str(by_mode[m][c]) for c in cats) + f" | {sum(by_mode[m].values())} |")
open("error_classes.md", "w", encoding="utf-8").write("\n".join(lines) + "\n")
print("\n".join(lines))
