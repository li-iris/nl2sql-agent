import json
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
import graph

api = FastAPI(title="Rental NL2SQL Agent")


class Q(BaseModel):
    question: str
    thread_id: str = "web"


def safe(obj):
    return json.loads(json.dumps(obj, default=str, ensure_ascii=False))


@api.get("/health")
def health():
    return {"ok": True}


@api.post("/ask")
def ask(q: Q):
    return safe(graph.ask(q.question, q.thread_id))


def sse(obj, event=None):
    head = f"event: {event}\n" if event else ""
    return head + "data: " + json.dumps(obj, default=str, ensure_ascii=False) + "\n\n"


@api.get("/ask/stream")
def ask_stream(question: str, thread_id: str = "web"):
    cfg = {"configurable": {"thread_id": thread_id}}

    def gen():
        for upd in graph.app.stream({"question": question}, config=cfg, stream_mode="updates"):
            for node, val in upd.items():
                ev = {"node": node}
                if node == "generate":
                    ev["sql"] = val.get("sql")
                if val and val.get("error"):
                    ev["error"] = val["error"]
                yield sse(ev)
        st = graph.app.get_state(cfg).values
        yield sse({"status": st.get("status"), "sql": st.get("sql"), "cols": st.get("cols"),
                   "rows": (st.get("rows") or [])[:50], "tokens": st.get("tokens")}, "result")

    return StreamingResponse(gen(), media_type="text/event-stream")
