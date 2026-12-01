"""Exercise real Unix-WebSocket forwarding in both directions, not a mock relay."""
import asyncio
from pathlib import Path
from aiohttp import ClientSession,UnixConnector,web
from aiohttp.test_utils import TestServer
from bridge.relay import run_codex


async def test_cli_relay_preserves_approvals_and_survives_missing_monitor(tmp_path,monkeypatch):
    received=[];observed=[];monitor_available=[True]
    async def upstream(request):
        ws=web.WebSocketResponse();await ws.prepare(request)
        init=await ws.receive_json();received.append(init)
        await ws.send_json({"id":init["id"],"result":{"userAgent":"test"}})
        for rid in (100,101):
            await ws.send_json({"id":rid,"method":"item/commandExecution/requestApproval",
                               "params":{"threadId":"chat","turnId":"turn","command":"PRIVATE COMMAND"}})
        for _ in range(2):received.append(await ws.receive_json())
        await ws.send_json({"method":"serverRequest/resolved","params":{"threadId":"chat","requestId":100}})
        await ws.send_json({"method":"serverRequest/resolved","params":{"threadId":"chat","requestId":101}})
        await ws.close();return ws
    upstream_app=web.Application();upstream_app.router.add_get('/',upstream)
    runner=web.AppRunner(upstream_app);await runner.setup()
    socket=str(tmp_path/'up.sock');await web.UnixSite(runner,socket).start()
    async def ingest(request):
        if not monitor_available[0]:raise web.HTTPServiceUnavailable()
        observed.extend((await request.json())["events"])
        return web.json_response({"ok":True})
    ingest_app=web.Application();ingest_app.router.add_post('/internal/events',ingest)
    async with TestServer(ingest_app) as server:
        class FakeProcess:
            def __init__(self,socket):self.socket=socket
            async def wait(self):
                async with ClientSession(connector=UnixConnector(path=self.socket)) as client:
                    async with client.ws_connect('http://localhost/') as ws:
                        original={"id":700,"method":"initialize","params":{"clientInfo":{"name":"unchanged-client","version":"1"},"capabilities":{"experimentalApi":True}}}
                        await ws.send_json(original)
                        assert (await ws.receive_json())["id"]==700
                        assert (await ws.receive_json())["id"]==100
                        assert (await ws.receive_json())["id"]==101
                        await asyncio.sleep(.3)
                        monitor_available[0]=False
                        await ws.send_json({"id":100,"result":{"decision":"decline"}})
                        await ws.send_json({"id":101,"result":{"decision":"accept"}})
                        assert (await ws.receive_json())["params"]["requestId"]==100
                        assert (await ws.receive_json())["params"]["requestId"]==101
                return 0
        async def launch(*args):
            assert args[0]=='codex'
            return FakeProcess(args[args.index('--remote')+1].removeprefix('unix://'))
        monkeypatch.setattr(asyncio,'create_subprocess_exec',launch)
        try:
            result=await run_codex({"port":server.port,"ingest_token":"token","codex_socket":socket},[])
            assert result==0
            assert received[0]["params"]["clientInfo"]["name"]=='unchanged-client'
            assert received[1:]==[{"id":100,"result":{"decision":"decline"}},{"id":101,"result":{"decision":"accept"}}]
            assert len(observed)==2
            assert 'PRIVATE COMMAND' not in str(observed)
        finally:await runner.cleanup()


async def test_relay_activity_inventory_reaches_real_status_api(tmp_path,monkeypatch):
    """Real WebSocket -> sanitizer -> authenticated HTTP -> session snapshot."""
    from bridge.session_manager import SessionManager,Record
    from bridge.status_api import application
    manager=SessionManager();manager.update_runtime([Record('chat','working')])
    phases=[];forwarded=[]
    async def upstream(request):
        ws=web.WebSocketResponse();await ws.prepare(request)
        await ws.receive_json()
        for kind in ('reasoning','commandExecution','agentMessage'):
            event={'method':'item/started','params':{'threadId':'chat','turnId':'turn','item':{'id':kind,'type':kind,'text':'PRIVATE CONTENT','command':'PRIVATE COMMAND'}}}
            await ws.send_json(event);await asyncio.sleep(1.2)
            await ws.send_json(dict(event,method='item/completed'))
        await asyncio.sleep(1.2);await ws.close();return ws
    app=web.Application();app.router.add_get('/',upstream)
    runner=web.AppRunner(app);await runner.setup()
    socket=str(tmp_path/'phase.sock');await web.UnixSite(runner,socket).start()
    async with TestServer(application(manager,'device','ingest')) as server:
        class Process:
            def __init__(self,socket):self.socket=socket
            async def wait(self):
                async with ClientSession(connector=UnixConnector(path=self.socket)) as client:
                    async with client.ws_connect('http://localhost/') as ws:
                        await ws.send_json({'id':1,'method':'initialize','params':{}})
                        async for event in ws:
                            if event.type.value==1:forwarded.append(event.json())
                return 0
        async def launch(*args):return Process(args[args.index('--remote')+1].removeprefix('unix://'))
        monkeypatch.setattr(asyncio,'create_subprocess_exec',launch)
        async def sample():
            while True:
                phases.append(manager.snapshot()['activity']);await asyncio.sleep(.05)
        sampler=asyncio.create_task(sample())
        try:
            assert await run_codex({'port':server.port,'ingest_token':'ingest','codex_socket':socket},[])==0
            assert {'thinking','tools','replying'}<=set(phases)
            assert any('PRIVATE CONTENT' in str(e) for e in forwarded)  # Client content stays intact.
            assert 'PRIVATE' not in str(manager.activities) and 'PRIVATE' not in str(manager.snapshot())
            assert manager.snapshot()['activity']=='busy'
        finally:
            sampler.cancel();await asyncio.gather(sampler,return_exceptions=True)
            await runner.cleanup();manager.close()
