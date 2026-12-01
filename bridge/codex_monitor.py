"""Codex 0.171 protocol: read-only runtime queries, no thread/resume calls.

Source: https://learn.chatgpt.com/docs/app-server
"""
from __future__ import annotations
import asyncio
import json
from pathlib import Path
import time

from aiohttp import ClientSession, ClientTimeout, UnixConnector, WSMsgType
from .session_manager import Record


class RpcError(RuntimeError):
    def __init__(self, error):
        self.code=error.get("code")
        super().__init__(str(error.get("message","RPC failure")))


class Rpc:
    def __init__(self, socket_path, notification=None):
        self.path = str(socket_path)
        self.counter = 0
        self.pending = {}
        self.notification = notification

    async def __aenter__(self):
        self.client = ClientSession(connector=UnixConnector(path=self.path), timeout=ClientTimeout(total=6))
        try:
            self.ws = await self.client.ws_connect("http://localhost/", heartbeat=15, max_msg_size=16*1024*1024)
            self.reader = asyncio.create_task(self._read())
            await self.call("initialize", {"clientInfo": {"name":"codex_buddy", "version":"0.6.0"}})
            await self.ws.send_json({"method":"initialized", "params":{}})
            return self
        except BaseException:
            await self.client.close()
            raise

    async def _read(self):
        try:
            async for msg in self.ws:
                if msg.type != WSMsgType.TEXT:
                    continue
                data = json.loads(msg.data)
                if "id" not in data and self.notification:
                    self.notification(data)
                future = self.pending.get(data.get("id"))
                if future and not future.done() and ("result" in data or "error" in data):
                    if "error" in data:
                        future.set_exception(RpcError(data["error"]))
                    else:
                        future.set_result(data.get("result", {}))
        finally:
            for future in self.pending.values():
                if not future.done():
                    future.set_exception(ConnectionError("Codex connection closed"))

    async def call(self, method, params):
        # This observer is intentionally unable to control Codex execution.
        if method not in {"initialize", "thread/loaded/list", "thread/read", "thread/turns/list", "account/rateLimits/read"}:
            raise ValueError("not a read-only monitoring method")
        self.counter += 1
        rid = self.counter
        future = asyncio.get_running_loop().create_future()
        self.pending[rid] = future
        try:
            await self.ws.send_json({"id":rid,"method":method,"params":params})
            return await asyncio.wait_for(future,6)
        finally:
            self.pending.pop(rid,None)

    async def __aexit__(self,*args):
        await self.ws.close()
        self.reader.cancel()
        await asyncio.gather(self.reader,return_exceptions=True)
        await self.client.close()


def parent_id(thread):
    source = thread.get("source")
    if isinstance(source,dict) and "subAgent" in source:
        parent = thread.get("parentThreadId")
        if not parent:
            parent = source.get("subAgent",{}).get("thread_spawn",{}).get("parent_thread_id")
        return parent
    return None  # A manually forked conversation remains a separate chat.


async def collect(rpc):
    ids, cursor = [], None
    while True:
        result = await rpc.call("thread/loaded/list", {"limit":100,"cursor":cursor})
        ids.extend(result["data"])
        cursor = result.get("nextCursor")
        if not cursor:
            break
    semaphore = asyncio.Semaphore(8)
    async def read(thread_id):
        async with semaphore:
            thread = (await rpc.call("thread/read", {"threadId":thread_id,"includeTurns":False}))["thread"]
            runtime = thread.get("status",{})
            state,turn_id,activity = "unknown",None,thread.get("updatedAt")
            attention = frozenset()
            if runtime.get("type") == "active":
                flags = runtime.get("activeFlags",[])
                attention = frozenset(kind for flag,kind in (("waitingOnUserInput","question"),("waitingOnApproval","approval")) if flag in flags)
                state = "waiting_input" if any(f in flags for f in ("waitingOnApproval","waitingOnUserInput")) else "working"
            elif runtime.get("type") == "idle":
                try:
                    turns = (await rpc.call("thread/turns/list", {"threadId":thread_id,"limit":1,"sortDirection":"desc","itemsView":"notLoaded"})).get("data",[])
                except RpcError as exc:
                    # Some existing stores reject paged reads despite exposing the
                    # method. Recorded successful completion is usable evidence;
                    # history is never used to infer that a turn is running.
                    if "not materialized" in str(exc):
                        turns=[]
                    else:
                        try:
                            historical = (await rpc.call("thread/read", {"threadId":thread_id,"includeTurns":True}))["thread"]
                            turns = list(reversed(historical.get("turns",[])))[:1]
                        except RpcError:
                            turns=[]
                if turns:
                    latest = turns[0]
                    turn_id = latest.get("id")
                    if latest.get("status") == "completed":
                        state = "completed"
                    activity = latest.get("completedAt") or latest.get("startedAt") or activity
            return Record(thread_id,state,parent_id(thread),turn_id,activity,attention=attention)
    async def safely_read(thread_id):
        try:
            return await read(thread_id)
        except RpcError:
            return Record(thread_id,reliable=False)
    return await asyncio.gather(*(safely_read(t) for t in ids))


async def monitor(manager, socket_path, interval=2):
    delay = 1
    while True:
        try:
            async with Rpc(socket_path) as rpc:
                delay = 1
                while True:
                    begin = time.monotonic()
                    event_revision = manager.event_revision
                    records = await collect(rpc)
                    manager.update_runtime(records,event_revision)
                    await asyncio.sleep(max(.1,interval-(time.monotonic()-begin)))
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            manager.disconnected(type(exc).__name__)
            await asyncio.sleep(delay)
            delay = min(30,delay*2)
