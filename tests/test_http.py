import pytest
from aiohttp.test_utils import TestClient,TestServer
from bridge.session_manager import SessionManager,Record
from bridge.status_api import application


async def test_authentication_and_privacy():
    manager=SessionManager();manager.update_runtime([Record("private-thread-id","working")])
    async with TestClient(TestServer(application(manager,"device-token","ingest-token"))) as client:
        assert (await client.get('/api/v1/status')).status==401
        headers={"Authorization":"Bearer device-token"}
        r=await client.get('/api/v1/status',headers=headers)
        assert r.status==200
        data=await r.json();assert data["state"]=="working"
        assert "private-thread-id" not in str(data)
        assert (await client.get('/api/v1/status?page=-1',headers=headers)).status==400
        assert (await client.post('/internal/events',json={},headers=headers)).status==401
        ingest={"Authorization":"Bearer ingest-token"}
        bad={"connection":"x","events":[{"method":"request","thread":"x","command":"secret"}]}
        assert (await client.post('/internal/events',json=bad,headers=ingest)).status==400
        valid={"connection":"x","events":[{"method":"request","thread":"private-thread-id","turn":"t","request":"r"}]}
        assert (await client.post('/internal/events',json=valid,headers=ingest)).status==200
        assert (await (await client.get('/api/v1/status',headers=headers)).json())["state"]=="waiting_input"
    manager.close()


async def test_device_api_uses_owner_and_rejects_unrelated_commands():
    class Usb:
        calls=[]
        def diagnostics(self):return {'connected':True,'status':{'state':'working','clock':'12:34'}}
        async def command(self,value):
            if value['op'] not in {'configure','preview','lcd_test'}:raise ValueError()
            self.calls.append(value);return {'ok':True}
    m=SessionManager();usb=Usb()
    async with TestClient(TestServer(application(m,'local','ingest',usb))) as client:
        h={'Authorization':'Bearer local'}
        assert (await client.get('/api/v1/device')).status==401
        data=await (await client.get('/api/v1/device',headers=h)).json()
        assert data['status']['clock']=='12:34'
        assert (await client.post('/api/v1/device/command',headers=h,json={'op':'configure','brightness':128})).status==200
        assert usb.calls==[{'op':'configure','brightness':128}]
        assert (await client.post('/api/v1/device/command',headers=h,json={'op':'snapshot'})).status==400
        assert (await client.post('/api/v1/device/command',headers=h,json={'op':'configure','password':'secret'})).status==400
    m.close()


async def test_display_command_retries_service_startup():
    from aiohttp import web
    from bridge.main import device_api
    calls=[]
    async def ready(request):
        calls.append(True)
        if len(calls)<2:raise web.HTTPServiceUnavailable()
        return web.json_response({'ok':True})
    app=web.Application();app.router.add_post('/api/v1/device/command',ready)
    async with TestServer(app) as server:
        result=await device_api({'port':server.port,'device_token':'local'},{'op':'configure','brightness':180})
        assert result['ok'] and len(calls)==2
