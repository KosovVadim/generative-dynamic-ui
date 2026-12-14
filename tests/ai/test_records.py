import os
import sys
import time

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from ai_engine.agent_loop import run_agent_loop
from ai_engine.schemas import AgentRequest, AnalysisResult
from backend.canvas import apply_messages
from backend.database import Database
from backend.service import Workbench, save_canvas, uid
from backend.tables import metadata


async def create_register(db, owner, title, fields):
    class AnalystFixture:
        async def complete_json(self, *, role, system_prompt, **kwargs):
            assert role == "analyst" and "record_app" in system_prompt
            return AnalysisResult(domain="record_app", intent=title, parameters={"fields": fields}).model_dump(), {}

    request = AgentRequest(session_id=owner, query=title)
    events = [e async for e in run_agent_loop(request, llm_client=AnalystFixture())]
    spec, = [e.payload for e in events if e.type == "a2ui_spec"]
    canvas = apply_messages({}, spec["messages"])
    chat = await Workbench(db).create(owner, title)
    async with db.transaction(owner, True) as repo:
        await save_canvas(repo, chat, canvas, {"request_id": uid(), "answer": "", "sources": []})
    return chat["id"]


async def client_check(url, owner, chat, record, append):
    params = StdioServerParameters(command=sys.executable, args=["-m", "mcp_server.records"], env={
        "PYTHONPATH": os.getenv("PYTHONPATH", "."), "FORMA_RECORDS_DB": url, "FORMA_OWNER": owner,
        "FORMA_CHAT": chat, "FORMA_APPEND": str(int(append)),
    })
    async with stdio_client(params) as streams, ClientSession(*streams) as session:
        await session.initialize()
        tools = await session.list_tools()
        assert {t.name for t in tools.tools} == ({"list_records", "add_record"} if append else {"list_records"})
        assert (await session.call_tool("add_record", {"record": dict(record, id="bad")})).is_error
        result = await session.call_tool("add_record", {"record": record})
        assert result.is_error != append, result
        assert not (await session.call_tool("list_records", {})).is_error


@pytest.mark.parametrize("title,record", [
    ("Клиенты", {"name": "Анна", "company": "Маяк"}),
    ("Тренировки", {"exercise": "Плавание", "minutes": 45}),
])
async def test_roundtrip(tmp_path, title, record):
    url = os.getenv("FORMA_TEST_DB", f"sqlite+aiosqlite:///{tmp_path}/records.db")
    db = Database(url)
    try:
        async with db.engine.begin() as conn:
            await conn.run_sync(metadata.create_all)
        owner = uid()
        await db.register(owner, int(time.time()) + 600)
        fields = [dict(key=k, label=k, format="text" if isinstance(v, str) else "number")
                  for k, v in record.items()]
        chat = await create_register(db, owner, title, fields)
        for append in (False, True):
            await client_check(url, owner, chat, record, append)
        live = await Workbench(db).read(owner, chat)
        assert live["revision"] == 2
        row, = live["canvas"]["state"]["user"]["records"]
        assert row.pop("id") and row == record
    finally:
        await db.engine.dispose()
