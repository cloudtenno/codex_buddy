"""Transparent CLI transport relay. Only metadata enters the monitoring channel."""
from __future__ import annotations
import asyncio
from collections import deque
import json
import os
from pathlib import Path
import tempfile
import time
import uuid

from aiohttp import ClientSession, ClientTimeout, UnixConnector, WSMsgType, web

REQUESTS = {"item/commandExecution/requestApproval", "item/fileChange/requestApproval",
            "item/permissions/requestApproval", "mcpServer/elicitation/request",
            "item/tool/requestUserInput"}
ITEM_PHASES = {"reasoning":"thinking", "agentMessage":"replying", "plan":"replying",
               "commandExecution":"tools", "fileChange":"tools", "webSearch":"tools",
               "mcpToolCall":"tools", "dynamicToolCall":"tools", "collabAgentToolCall":"tools",
               "imageGeneration":"tools"}
DELTAS = {"item/reasoning/summaryTextDelta":"thinking", "item/reasoning/textDelta":"thinking",
          "item/agentMessage/delta":"replying", "item/plan/delta":"replying"}


def normalize(message):
    """Allowlist extraction: never copy arguments, questions, or command text."""
    p = message.get("params",{})
    if not isinstance(p,dict):
        return None
    method = message.get("method")
    thread = p.get("threadId")
    if method in REQUESTS and "id" in message:
        if method == "item/tool/requestUserInput" and p.get("isBlocking") is False:
            return None
        kind = "question" if method in {"item/tool/requestUserInput","mcpServer/elicitation/request"} else "approval"
        return {"method":"request","thread":thread,"turn":p.get("turnId"),"request":str(message["id"]),"request_kind":kind}
    if method == "serverRequest/resolved":
        return {"method":"resolved","thread":thread,"request":str(p.get("requestId"))}
    if method in {"turn/started","turn/completed"}:
        turn = p.get("turn",{})
        return {"method":"turn_started" if method=="turn/started" else "turn_completed",
                "thread":thread,"turn":turn.get("id"),"status":turn.get("status")}
    if method in {"item/started", "item/completed"}:
        item = p.get("item", {})
        phase = ITEM_PHASES.get(item.get("type"))
        if phase and isinstance(item.get("id"), str) and isinstance(p.get("turnId"), str):
            return {"method":"item_completed" if method == "item/completed" else "item_activity",
                    "thread":thread,"turn":p["turnId"],"item":item["id"],"phase":phase}
    if method in DELTAS and isinstance(p.get("itemId"), str) and isinstance(p.get("turnId"), str):
        return {"method":"item_activity","thread":thread,"turn":p["turnId"],
                "item":p["itemId"],"phase":DELTAS[method]}
    return None


class Reporter:
    def __init__(self,url,token,clock=time.monotonic):
        self.url=url
        self.token=token
        self.connection=uuid.uuid4().hex
        self.queue=deque(maxlen=256)
        self.pending={}
        self.gap=False
        self.wake=asyncio.Event()
        self.clock=clock
        self.items={}
        self.activity_dirty=False

    def inventory(self):
        now=self.clock()
        return [dict(item,age_ms=min(86400000,max(0,int((now-seen)*1000)))) for item,seen in self.items.values()]

    def drop_activities(self):
        self.items.clear();self.activity_dirty=True;self.wake.set()

    def observe(self,message):
        event=normalize(message)
        if not event or not event.get("thread"):
            return
        method=event["method"]
        if method in {"item_activity","item_completed"}:
            key=(event["thread"],event["turn"],event["item"])
            if method=="item_completed":self.items.pop(key,None)
            else:
                self.items[key]=({k:v for k,v in event.items() if k!="method"},self.clock())
            self.activity_dirty=True
            # Streaming tokens update metadata in place, never queue per token.
            return
        if method in {"turn_started","turn_completed"}:
            self.items={k:v for k,v in self.items.items() if not
                        (k[0]==event["thread"] and (method=="turn_started" or k[1]==event.get("turn")))}
            self.activity_dirty=True
        if event["method"]=="request":
            self.pending[event["request"]]=event
        elif event["method"]=="resolved":
            self.pending.pop(event["request"],None)
        elif event["method"]=="turn_completed":
            self.pending={k:v for k,v in self.pending.items() if not (v["thread"]==event["thread"] and v.get("turn")==event.get("turn"))}
        if len(self.queue)==self.queue.maxlen:
            self.gap=True
        self.queue.append(event)
        self.wake.set()

    async def run(self):
        next_activity=0
        async with ClientSession(timeout=ClientTimeout(total=.5)) as client:
            while True:
                batch=list(self.queue)[:8]
                # Replaying pending metadata is idempotent and repairs bridge restarts.
                if not batch:
                    batch=list(self.pending.values())[:8]
                send_activity=self.clock()>=next_activity and (self.items or self.activity_dirty)
                if batch or send_activity:
                    try:
                        payload={"connection":self.connection,"events":batch,"pending":list(self.pending.values())}
                        if send_activity:
                            payload["activities"]=self.inventory()
                            self.activity_dirty=False;next_activity=self.clock()+1
                        async with client.post(self.url+"/internal/events",json=payload,
                                               headers={"Authorization":"Bearer "+self.token}) as result:
                            if result.status==200:
                                for event in batch:
                                    if self.queue and self.queue[0] is event:self.queue.popleft()
                    except Exception:
                        if send_activity:self.activity_dirty=True
                if self.queue:
                    await asyncio.sleep(.1)
                else:
                    self.wake.clear()
                    try:await asyncio.wait_for(self.wake.wait(),1)
                    except TimeoutError:pass


async def run_codex(config,args):
    reporter=Reporter(f"http://127.0.0.1:{config['port']}",config["ingest_token"])
    report_task=asyncio.create_task(reporter.run())
    async def relay(request):
        downstream=web.WebSocketResponse(max_msg_size=16*1024*1024,heartbeat=20)
        await downstream.prepare(request)
        connector=UnixConnector(path=str(Path(config["codex_socket"]).expanduser()))
        async with ClientSession(connector=connector) as client:
            async with client.ws_connect("http://localhost/",max_msg_size=16*1024*1024,heartbeat=20) as upstream:
                async def forward(source,target,observe=False):
                    async for message in source:
                        if message.type==WSMsgType.TEXT:
                            await target.send_str(message.data)
                            if observe:
                                try:reporter.observe(json.loads(message.data))
                                except (ValueError,TypeError,AttributeError):pass
                        elif message.type==WSMsgType.BINARY:
                            await target.send_bytes(message.data)
                    await target.close()
                tasks=[asyncio.create_task(forward(downstream,upstream)),asyncio.create_task(forward(upstream,downstream,True))]
                try:
                    await asyncio.wait(tasks,return_when=asyncio.FIRST_COMPLETED)
                finally:
                    for task in tasks:task.cancel()
                    await asyncio.gather(*tasks,return_exceptions=True)
                    reporter.drop_activities()
        return downstream
    with tempfile.TemporaryDirectory(prefix="codex-buddy-") as tmp:
        os.chmod(tmp,0o700)
        socket=str(Path(tmp)/"relay.sock")
        app=web.Application();app.router.add_get("/",relay)
        runner=web.AppRunner(app);await runner.setup();await web.UnixSite(runner,socket).start()
        try:
            proc=await asyncio.create_subprocess_exec("codex","--remote","unix://"+socket,*args)
            return await proc.wait()
        finally:
            # Give resolutions already observed at exit a bounded chance to reach
            # the bridge. This never delays an in-flight Codex command or approval.
            deadline=asyncio.get_running_loop().time()+.6
            reporter.wake.set()
            while (reporter.queue or reporter.activity_dirty) and asyncio.get_running_loop().time()<deadline:
                await asyncio.sleep(.02)
            report_task.cancel();await asyncio.gather(report_task,return_exceptions=True)
            await runner.cleanup()
