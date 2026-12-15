import os, re, sys, time                      # 环境变量、正则、命令行参数、计时
import yaml                                   # 读语义层（这一版直接读文本，yaml 包留给后面做表召回用）
import psycopg                                # 连 PostgreSQL
from dotenv import load_dotenv                # 读 .env
from openai import OpenAI                     # 调大模型

load_dotenv()                                                    # 读入 GROQ_API_KEY
MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")            # 模型名可配置
client = OpenAI(api_key=os.environ["GROQ_API_KEY"],
                base_url="https://api.groq.com/openai/v1")       # 指向 Groq

SEMANTIC = open("semantic.yaml", encoding="utf-8").read()        # 整份语义层当作上下文（表少先全塞，表多了再做召回）

SYSTEM = f"""你是一个 PostgreSQL 专家，根据下面的语义层，把用户的问题翻译成一条 SQL。
规则：
1. 只能写 SELECT 查询，表名前加 gold.
2. 只用语义层里出现的表和字段；sensitive 字段除非用户明确要求，否则不要查；excluded_columns 绝对不要用
3. 业务词按 metrics 里的口径写
4. 只输出 SQL 本身，不要解释，不要用 ``` 包起来
语义层：
{SEMANTIC}"""                                                    # 系统提示 = 规则 + 语义层


def generate_sql(question):
    """把问题发给大模型，拿回 SQL 和 token 用量"""
    resp = client.chat.completions.create(
        model=MODEL, temperature=0,                              # 温度 0，同一个问题每次 SQL 一样
        messages=[{"role": "system", "content": SYSTEM},
                  {"role": "user", "content": question}],
    )
    sql = resp.choices[0].message.content.strip()                # 取出回答
    sql = re.sub(r"^```(sql)?|```$", "", sql).strip()            # 万一模型加了 ``` 就去掉
    return sql, resp.usage.total_tokens


def is_safe(sql):
    """执行前检查：只允许单条查询语句"""
    s = sql.strip().rstrip(";").lower()
    if not (s.startswith("select") or s.startswith("with")):     # 必须是查询
        return False
    if ";" in s:                                                 # 不允许一次多条语句
        return False
    banned = r"\b(insert|update|delete|drop|alter|create|truncate|grant|copy)\b"
    return re.search(banned, s) is None                          # 有写操作关键字就拒绝


def run_sql(sql):
    """在数据库里只读执行，最多返回 50 行"""
    with psycopg.connect(f"dbname={os.environ.get('PGDATABASE', 'rental_dwh')}",
                         options="-c default_transaction_read_only=on") as conn:   # 数据库层面强制只读，双保险
        with conn.cursor() as cur:
            cur.execute(f"select * from ({sql.rstrip(';')}) t limit 50")           # 外面套一层，限制行数
            cols = [d.name for d in cur.description]                               # 列名
            return cols, cur.fetchall()                                            # 列名 + 所有行


if __name__ == "__main__":                                       # 直接运行这个文件时才执行下面的代码
    question = " ".join(sys.argv[1:]) or "一共管理多少套房产？"   # 命令行后面的文字就是问题，没写就用默认问题
    start = time.time()
    sql, tokens = generate_sql(question)
    print("问题：", question)
    print("SQL：", sql)
    if not is_safe(sql):
        print("❌ SQL 没通过安全检查，不执行")
        sys.exit(1)
    cols, rows = run_sql(sql)
    print("结果列：", cols)
    for r in rows[:10]:                                          # 本地打印前 10 行（真实数据别发给别人）
        print(r)
    print(f"共 {len(rows)} 行 | 耗时 {time.time() - start:.2f} 秒 | token {tokens}")