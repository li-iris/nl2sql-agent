"""演示页：streamlit run app_streamlit.py
面试共享屏幕用。默认连模拟库、默认脱敏（屏幕上不出现真实地址和姓名）。
每一问展示：生成的 SQL → 有没有报错、怎么自修正的 → 结果表 → 耗时和 token。"""
import os, time
os.environ.setdefault("PGDATABASE", "rental_dwh_sim")
import pandas as pd
import streamlit as st
import graph
from privacy import mask

st.set_page_config(page_title="租房数据问数 Agent", layout="wide")
st.title("租房数据问数 Agent")
st.caption(f"数据库：{os.environ['PGDATABASE']}（只读） · LangGraph：生成 → 预检 → 执行 → 出错自修正（≤2 次）")

if "tid" not in st.session_state:
    st.session_state.tid, st.session_state.log = f"web-{time.time()}", []
with st.sidebar:
    hide = st.toggle("脱敏地址和姓名", value=True)
    if st.button("新对话（清空追问上下文）"):
        st.session_state.tid, st.session_state.log = f"web-{time.time()}", []
    st.markdown("**可以试试**\n- 一共管理多少套房产？\n- 这个月有多少套房在出租？\n- 上个月呢？\n- 截至2025年12月，有几套房累计欠租？\n- 三室以上的房子有多少套？")

for item in st.session_state.log:
    with st.chat_message("user"): st.write(item["q"])
    with st.chat_message("assistant"):
        for i, t in enumerate(item["tries"], 1):
            st.code(t["sql"], language="sql")
            if t["error"]: st.error(f"第 {i} 次出错，已把报错发回模型重写：{t['error']}")
        if item["status"] == "ok":
            st.dataframe(item["df"], use_container_width=True, hide_index=True)
        else:
            st.warning("改了 2 次仍然失败，没有给出结果（不会硬编一个数字）。")
        st.caption(f"{item['seconds']}s · {item['tokens']} tokens · 尝试 {len(item['tries'])} 次")

q = st.chat_input("用自然语言问数据，比如：这个月有多少套房在出租？")
if q:
    with st.spinner("生成 SQL 中…"):
        r = graph.ask(q, st.session_state.tid)
    rows, _ = mask(r["cols"], r["rows"]) if hide else ([list(x) for x in r["rows"]], [])
    st.session_state.log.append({"q": q, "tries": r["tries"], "status": r["status"],
                                 "df": pd.DataFrame(rows, columns=r["cols"]),
                                 "seconds": r["seconds"], "tokens": r["tokens"]})
    st.rerun()
