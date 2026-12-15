"""P5 方案对比用的核心模块：同一个问题，可以用不同「方案」生成 SQL。
方案开关（可以自由组合）：
  fewshot = "none" / "static" / "dynamic"   零样本 / 固定示例 / 按相似度动态选示例
  recall  = False / True                    是否只把和问题相关的表放进提示词（表结构召回）
  fix     = 0 / 1 / 2                       SQL 报错后，把报错回传给模型自动修正的最多次数
"""
import os, re, time
import yaml, psycopg
from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()
MODEL = os.getenv("LLM_MODEL", "openai/gpt-oss-120b")
client = OpenAI(api_key=os.environ["GROQ_API_KEY"], base_url="https://api.groq.com/openai/v1")

SEM = yaml.safe_load(open("semantic.yaml", encoding="utf-8"))           # 语义层读成字典，方便按块拼装
POOL = yaml.safe_load(open("fewshot_pool.yaml", encoding="utf-8"))      # 动态 few-shot 的示例池（和测试集不重复）

RULES = """你是一个 PostgreSQL 专家，根据下面的语义层，把用户的问题翻译成一条 SQL。
规则：
1. 只能写 SELECT 查询，表名前加 gold.
2. 只用语义层里出现的表和字段；sensitive 字段除非用户明确要求，否则不要查；excluded_columns 绝对不要用
3. 业务词按 metrics 里的口径写
4. 只输出 SQL 本身，不要解释，不要用 ``` 包起来"""


# 🖐️ 核心 1：字符二元组相似度（中文不分词也能用）
def bigrams(text):
    t = re.sub(r"\s+", "", text.lower())
    return {t[i:i + 2] for i in range(len(t) - 1)}


def sim(a, b):
    A, B = bigrams(a), bigrams(b)
    return len(A & B) / (len(A | B) or 1)          # Jaccard：交集 / 并集，0~1


# 🖐️ 核心 2：动态 few-shot —— 从示例池里挑和问题最像的 k 个
def pick_examples(question, k=3):
    ranked = sorted(POOL, key=lambda ex: sim(question, ex["q"]), reverse=True)
    return ranked[:k]


# 🖐️ 核心 3：表结构召回 —— 只留和问题相关的表
def recall_tables(question, k=3):
    tables = SEM["tables"]
    score = {}
    for name, t in tables.items():
        text = name + str(t.get("description", "")) + " ".join(str(v) for v in (t.get("columns") or {}).values())
        score[name] = sim(question, text)
    for metric, definition in (SEM.get("metrics") or {}).items():      # 问题里提到某个指标 → 指标里写到的表直接入选
        if sim(question, metric) > 0.15 or metric in question:
            for name in tables:
                if name in str(definition):
                    score[name] += 1
    keep = sorted(score, key=score.get, reverse=True)[:k]
    return {n: tables[n] for n in keep}


def build_prompt(question, fewshot="static", recall=False):
    sem = {k: v for k, v in SEM.items() if k not in ("few_shot", "example_questions")}   # 先去掉示例 → 零样本
    if recall:
        sem["tables"] = recall_tables(question)
    if fewshot == "static":
        sem["few_shot"] = SEM.get("few_shot", [])
    elif fewshot == "dynamic":
        sem["few_shot"] = pick_examples(question)
    return RULES + "\n语义层：\n" + yaml.safe_dump(sem, allow_unicode=True, sort_keys=False)


def chat(messages):
    """调模型。Groq 免费版按「每分钟 token 数」限流：每次提示约 4–5 千 token，一分钟只能跑一两次。
    被限流时，按报错里给的「Please try again in Xs」等够了再试，最多 6 次。"""
    waited = 0
    for attempt in range(6):
        try:
            r = client.chat.completions.create(model=MODEL, temperature=0, messages=messages)
            sql = re.sub(r"^```(sql)?|```$", "", r.choices[0].message.content.strip()).strip()
            return sql, r.usage.total_tokens, waited
        except Exception as e:
            msg = str(e)
            if "429" not in msg and "rate" not in msg.lower():
                raise
            m = re.search(r"try again in ([\d.]+)(ms|s|m)", msg)
            sec = float(m.group(1)) * {"ms": 0.001, "s": 1, "m": 60}[m.group(2)] if m else 20 * (attempt + 1)
            time.sleep(sec + 1); waited += sec + 1
    raise RuntimeError("连续限流 6 次，放弃")


def is_safe(sql):
    s = sql.strip().rstrip(";").lower()
    if not (s.startswith("select") or s.startswith("with")) or ";" in s:
        return False
    return re.search(r"\b(insert|update|delete|drop|alter|create|truncate|grant|copy)\b", s) is None


def run_sql(sql):
    with psycopg.connect(f"dbname={os.environ.get('PGDATABASE', 'rental_dwh')}",
                         options="-c default_transaction_read_only=on") as conn:
        with conn.cursor() as cur:
            cur.execute(f"select * from ({sql.rstrip(';')}) t limit 50")
            return [d.name for d in cur.description], cur.fetchall()


# 🖐️ 核心 4：生成 → 安全检查 → 执行 → 报错就把错误回传给模型重写（最多 fix 次）
def answer(question, fewshot="static", recall=False, fix=0):
    t0 = time.time()
    messages = [{"role": "system", "content": build_prompt(question, fewshot, recall)},
                {"role": "user", "content": question}]
    tokens, waited, tries = 0, 0, []
    for attempt in range(fix + 1):
        sql, tok, w = chat(messages)
        tokens += tok; waited += w
        try:
            if not is_safe(sql):
                raise ValueError("SQL 没通过安全检查：只允许单条 SELECT/WITH 查询")
            cols, rows = run_sql(sql)
            tries.append({"sql": sql, "error": None})
            return {"sql": sql, "cols": cols, "rows": rows, "tries": tries, "tokens": tokens,
                    "seconds": round(time.time() - t0, 1), "rate_wait": waited}
        except Exception as e:
            err = str(e).split("\n")[0]
            tries.append({"sql": sql, "error": err})
            messages += [{"role": "assistant", "content": sql},
                         {"role": "user", "content": f"这条 SQL 执行报错：{err}\n请改正后只输出新的 SQL。"}]
    return {"sql": sql, "cols": [], "rows": [], "tries": tries, "tokens": tokens,
            "seconds": round(time.time() - t0, 1), "rate_wait": waited}
