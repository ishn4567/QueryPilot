"""Offline transport tests with the real graph, database nodes and HTTP server."""
import json
import os
from pathlib import Path
import socket
import sys
import threading
import time
from types import SimpleNamespace

import duckdb
import httpx
import pytest
import sqlalchemy as sa
import uvicorn
from fastapi import FastAPI

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("GROQ_API_KEYS", "offline-test")
from agents import graph
from routers import chat
from services import source_store, session_store
from services.db_connector import DBType


@pytest.fixture
def server(monkeypatch):
    release = threading.Event()
    def code(state):
        return {"generated_code": state["user_question"]}
    def correct(state):
        return {"generated_code": "select 42 as corrected", "retry_count": 1}
    def explain(state):
        if not release.wait(6):
            raise RuntimeError("Client did not receive SQL rows in time")
        return {"insight_narrative": "Finished"}

    monkeypatch.setattr(graph.semantic_agent, "run", lambda s: {"resolved_question": s["user_question"]})
    monkeypatch.setattr(graph.coder_agent, "run", code)
    monkeypatch.setattr(graph.coder_agent, "run_correction", correct)
    monkeypatch.setattr(graph.critic_agent, "run", lambda s: {"is_verified": True})
    monkeypatch.setattr(graph.narrator_agent, "run", explain)
    monkeypatch.setattr(chat, "compiled_graph", graph.build_graph())
    monkeypatch.setattr(chat, "recommend_viz", lambda *args: {})
    monkeypatch.setattr(source_store, "_sources", {})
    monkeypatch.setattr(session_store, "_sessions", {})
    db = duckdb.connect()
    engine = sa.create_engine("sqlite://")
    for sid, conn in [("csv", db), ("sqlite", None)]:
        source_store.add_source(SimpleNamespace(
            source_id=sid, session_id=sid, name=sid, safe_name=sid,
            db_type=DBType.CSV if conn else DBType.SQLITE, schema={},
            duckdb_conn=conn, engine=engine, dataframe=None,
        ))
    app = FastAPI()
    app.include_router(chat.router)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        service = uvicorn.Server(uvicorn.Config(app, log_level="error", ws="none"))
        thread = threading.Thread(target=service.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(200):
                if service.started:
                    break
                time.sleep(.01)
            assert service.started
            yield f"http://127.0.0.1:{port}/api/chat", release
        finally:
            release.set()
            service.should_exit = True
            thread.join(5)
            db.close()
            engine.dispose()


@pytest.mark.parametrize("session,sql,count", [
    ("csv", "select * from range(610)", 500),
    ("sqlite", "with recursive t(x) as (select 1 union all select x+1 from t where x<112) select x from t", 112),
    ("csv", "select * from missing_table", 1),
])
def test_rows_arrive_before_narration(server, session, sql, count):
    url, release = server
    body = {"session_id": session, "message": sql, "mode": "quick"}
    rows, resets, final = [], 0, None
    with httpx.stream("POST", url, trust_env=False, headers={"Accept": "text/event-stream"}, json=body, timeout=4) as res:
        assert res.headers["content-type"].startswith("text/event-stream")
        for line in res.iter_lines():
            if line.startswith("event: "):
                event = line[7:]
            if not line.startswith("data: "):
                continue
            data = json.loads(line[6:])
            if event == "reset":
                resets += 1
                rows.clear()
            elif event == "rows":
                assert 0 < len(data["rows"]) <= 50
                rows.extend(data["rows"])
                if len(rows) == count:
                    release.set()
            else:
                assert event == "result", data
                final = data
    assert len(rows) == count
    assert final["execution_result"]["rows"] == rows
    assert final["insight_narrative"] == "Finished"
    if count == 1:
        assert resets >= 2 and rows == [[42]]
    assert len(session_store.get_history(session)) == 2


def test_json_compatibility(server):
    url, release = server
    release.set()
    result = httpx.post(url, trust_env=False, json={"session_id": "csv", "message": "select 7", "mode": "quick"})
    assert result.json()["execution_result"]["rows"] == [[7]]
