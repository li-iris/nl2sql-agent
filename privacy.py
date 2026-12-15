"""结果脱敏：语义层里标了 sensitive / excluded 的列（地址、租客姓名、签证日期），
在结果离开本机（发给 MCP 客户端的大模型）或在屏幕共享演示时，替换成稳定的假名，如「地址#3fa1」。
同一个真实值总是得到同一个假名，所以分组、计数、排序的结果不受影响。"""
import hashlib, yaml
SEM = yaml.safe_load(open("semantic.yaml", encoding="utf-8"))
SENSITIVE = set()
for t in SEM["tables"].values():
    SENSITIVE |= set(t.get("sensitive") or []) | set(t.get("excluded_columns") or [])
HINTS = ("addr", "tenant_name", "tenant", "visa", "地址", "姓名")      # 模型给列起了别名（如 addr）时的兜底

def is_sensitive(col):
    c = col.lower()
    return c in SENSITIVE or any(h in c for h in HINTS)

def pseudo(v, col):
    tag = "地址" if "addr" in col.lower() or "地址" in col else "姓名" if "name" in col.lower() else "敏感"
    return f"{tag}#{hashlib.sha256(str(v).encode()).hexdigest()[:4]}"

def mask(cols, rows):
    idx = [i for i, c in enumerate(cols) if is_sensitive(c)]
    if not idx: return [list(r) for r in rows], []
    out = []
    for r in rows:
        r = list(r)
        for i in idx:
            if r[i] is not None: r[i] = pseudo(r[i], cols[i])
        out.append(r)
    return out, [cols[i] for i in idx]
