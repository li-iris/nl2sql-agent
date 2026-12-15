import os
import time
import os                                         # 读环境变量
import time                                       # 计时
from dotenv import load_dotenv                    # 读 .env 文件
from openai import OpenAI                         # Groq 兼容 OpenAI 的接口写法

load_dotenv()                                     # 把 .env 里的变量读进环境变量

MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")   # 模型名：.env 里写了 LLM_MODEL 就用它，没写就默认 gpt-oss-120b

client = OpenAI(
    api_key=os.environ["GROQ_API_KEY"],           # Key 从环境变量取，代码里不出现
    base_url="https://api.groq.com/openai/v1",    # 请求发到 Groq
)

start = time.time()                               # 记下开始时间
resp = client.chat.completions.create(
    model=MODEL,
    temperature=0,                                # 温度 0，回答最稳定
    messages=[
        {"role": "system", "content": "你是一个 PostgreSQL 专家，只输出一条 SQL，不要解释。"},
        {"role": "user", "content": "表 gold.fact_water_bill 里一共有多少行？"},
    ],
)
elapsed = time.time() - start                     # 用了多少秒

print("模型回答：", resp.choices[0].message.content)
print(f"模型：{MODEL}｜耗时：{elapsed:.2f} 秒")
print(f"token：输入 {resp.usage.prompt_tokens}，输出 {resp.usage.completion_tokens}，合计 {resp.usage.total_tokens}")