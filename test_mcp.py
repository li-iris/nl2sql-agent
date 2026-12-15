"""本地验证 MCP 服务：像客户端一样启动它、列出工具、调用 describe_data（不耗大模型额度）。
加参数 --ask 会再真问一题：python test_mcp.py --ask"""
import asyncio, sys, json
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

async def main():
    params = StdioServerParameters(command=sys.executable, args=["mcp_server.py"])
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            tools = await s.list_tools()
            print("工具：", [t.name for t in tools.tools])
            d = await s.call_tool("describe_data", {})
            print("describe_data →", d.content[0].text[:300], "...")
            if "--ask" in sys.argv:
                a = await s.call_tool("ask_rental_data", {"question": "一共管理多少套房产？"})
                print("ask_rental_data →", a.content[0].text[:600])
asyncio.run(main())
