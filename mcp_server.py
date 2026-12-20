"""第 12 站：把问数 Agent 包装成 MCP 工具，Claude Desktop 等任何 MCP 客户端都能直接调用。
两个工具：
  describe_data     告诉客户端有哪些表、能问什么口径（只给结构，不给数据）
  ask_rental_data   用自然语言问数，返回 SQL、列名、结果（最多 50 行）、尝试次数
安全设计（面试重点）：
  1. 结果会被发给客户端的大模型 → 地址、租客姓名等敏感列一律脱敏（privacy.py）
  2. 默认连模拟库 rental_dwh_sim + 只读账号；SQL 层面仍走 graph 里的安全检查、只读事务、超时
  3. stdio 传输：stdout 是协议通道，代码里不能 print"""
import os, sys, json
from pathlib import Path
os.chdir(Path(__file__).resolve().parent)          # graph/nl2sql 用相对路径读 semantic.yaml 和 .env
os.environ.setdefault("PGDATABASE", "rental_dwh_sim")
os.environ.setdefault("QUERY_LOG", "logs/queries_mcp.jsonl")
Path("logs").mkdir(exist_ok=True)
from mcp.server.fastmcp import FastMCP
import graph
from privacy import mask, SEM

mcp = FastMCP("rental-nl2sql")

@mcp.tool()
def describe_data() -> dict:
    """列出可以问的数据：每张表的用途和常用业务口径（不含任何真实数据）。"""
    return {"business": SEM.get("business"),
            "tables": {k: v.get("description") for k, v in SEM["tables"].items()},
            "metrics": list((SEM.get("metrics") or {}).keys()),
            "example_questions": SEM.get("example_questions", [])}

@mcp.tool()
def ask_rental_data(question: str, thread_id: str = "mcp") -> dict:
    """用自然语言问租房公司的经营数据，例如「这个月有多少套房在出租？」「截至2025年12月有几套房累计欠租？」。
    同一个 thread_id 支持追问（如「那上个月呢？」）。返回生成的 SQL 和查询结果；地址、姓名已脱敏。"""
    r = graph.ask(question, thread_id)
    rows, masked = mask(r["cols"], r["rows"][:50])
    return json.loads(json.dumps({
        "status": r["status"], "sql": r["sql"], "columns": r["cols"], "rows": rows,
        "masked_columns": masked, "attempts": len(r["tries"]),
        "errors_fixed": [t["error"] for t in r["tries"] if t["error"]],
        "seconds": r["seconds"]}, default=str, ensure_ascii=False))

if __name__ == "__main__":
    mcp.run()          # 默认 stdio
