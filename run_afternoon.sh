#!/bin/bash
# 面试后一键跑：要调用大模型的三件事。用法：bash ~/Desktop/nl2sql-agent/run_afternoon.sh
# 额度：gpt-oss-120b 每天约 20 万 token，项目 1 的 79 题一天跑不完（每题约 4–5 千 token）；
#       脚本支持断点续跑，今天跑多少算多少，明天再运行同一条命令接着跑。
#       项目 2 出题改用 gpt-oss-20b（单独的额度），两边不抢。
set -u
echo "== 1/3 项目 1：MCP 真问一题 =="
cd ~/Desktop/nl2sql-agent && source .venv/bin/activate
python test_mcp.py --ask 2>&1 | tail -3

echo; echo "== 2/3 项目 2：补齐出题（小模型，断点续跑）=="
cd ~/Desktop/govgraph-rag
cp -n qa_big.jsonl qa_big_reviewed_v1.jsonl
GROQ_MODEL=openai/gpt-oss-20b python3 21_make_qa_big.py 2>&1 | tail -4
cp qa_big.jsonl ~/Desktop/qa_big_for_review.jsonl

echo; echo "== 3/3 项目 1：测试集 v3 评测（大模型，断点续跑）=="
cd ~/Desktop/nl2sql-agent && source .venv/bin/activate
python eval_run_v3.py 2>&1 | tail -40
echo; echo "完成。把上面的输出贴给我；再把桌面上的 qa_big_for_review.jsonl 拖过来，我审新题。"
