from __future__ import annotations
import hmac
from .session_manager import REQUEST_KINDS
from aiohttp import web


def application(manager, device_token, ingest_token, usb=None, wifi=None, ota=None):
    app = web.Application(client_max_size=0x1f0000)

    def authenticated(request, token):
        return bool(token) and hmac.compare_digest(request.headers.get("Authorization","").encode(),("Bearer "+token).encode())

    async def status(request):
        if not authenticated(request,device_token):
            raise web.HTTPUnauthorized()
        try:
            page = int(request.query.get("page","0"))
            if page<0:
                raise ValueError()
        except ValueError:
            raise web.HTTPBadRequest(text="invalid page")
        return web.json_response(manager.snapshot(page),headers={"Cache-Control":"no-store"})

    async def events(request):
        if not authenticated(request,ingest_token):
            raise web.HTTPUnauthorized()
        # Host-only ingest uses a token distinct from local diagnostics.
        try:
            value = await request.json()
            connection = value["connection"]
            batch = value["events"]
            if not isinstance(connection,str) or len(connection)>128 or not isinstance(batch,list) or len(batch)>32:
                raise ValueError()
            pending=value.get("pending")
            activities=value.get("activities")
            if activities is not None:
                if not isinstance(activities,list) or len(activities)>2048:raise ValueError()
                for item in activities:
                    if not isinstance(item,dict) or set(item)!={"thread","turn","item","phase","age_ms"}:raise ValueError()
                    if any(not isinstance(item[k],str) or not 0<len(item[k])<=128 for k in ("thread","turn","item")):raise ValueError()
                    if item["phase"] not in {"thinking","tools","replying"}:raise ValueError()
                    if type(item["age_ms"]) is not int or not 0<=item["age_ms"]<=86400000:raise ValueError()
            if pending is not None and (not isinstance(pending,list) or len(pending)>2048):
                raise ValueError()
            for event in batch+(pending or []):
                if not isinstance(event,dict) or set(event)-{"method","thread","turn","request","status","request_kind"}:
                    raise ValueError()
                if event.get("method") not in {"request","resolved","turn_started","turn_completed"}:
                    raise ValueError()
                if not isinstance(event.get("thread"),str) or len(event["thread"])>128:
                    raise ValueError()
                if event["method"] in {"request","resolved"} and "request" not in event:
                    raise ValueError()
                if "request_kind" in event and (event["method"]!="request" or not isinstance(event["request_kind"],str) or event["request_kind"] not in REQUEST_KINDS):
                    raise ValueError()
                if any(not isinstance(v,(str,int,type(None))) for v in event.values()):
                    raise ValueError()
                if any(isinstance(v,str) and len(v)>128 for v in event.values()):
                    raise ValueError()
            if pending is not None and any(e["method"]!="request" for e in pending):
                raise ValueError()
            for event in batch:
                manager.observe(connection,event)
            if pending is not None:manager.sync_pending(connection,pending)
            if activities is not None:manager.sync_activities(connection,activities)
        except (ValueError,KeyError,TypeError):
            raise web.HTTPBadRequest(text="invalid event metadata")
        return web.json_response({"ok":True})

    async def device(request):
        if not authenticated(request,device_token):raise web.HTTPUnauthorized()
        if usb is None:raise web.HTTPServiceUnavailable(text="USB module unavailable")
        value=usb.diagnostics()
        if wifi is not None:value['wifi_server']=wifi.diagnostics()
        return web.json_response(value,headers={"Cache-Control":"no-store"})

    async def device_command(request):
        if not authenticated(request,device_token):raise web.HTTPUnauthorized()
        if usb is None:raise web.HTTPServiceUnavailable()
        try:
            value=await request.json()
            allowed={'configure':{'timezone','brightness','rotation','schedule_enabled','quiet_start','quiet_end'},'preview':{'state','duration_ms'},'lcd_test':set(),
                     'ota_configure':{'key'},'wifi_configure':{'ssid','password','url','token','enabled'},'usb_delivery':{'duration_ms'}}
            if not isinstance(value,dict) or value.get('op') not in allowed or set(value)-({'op'}|allowed[value['op']]):raise ValueError()
            result=await usb.command(value)
        except (ValueError,TypeError):raise web.HTTPBadRequest(text="invalid display command")
        except (ConnectionError,TimeoutError):raise web.HTTPServiceUnavailable(text="USB device unavailable")
        return web.json_response(result)

    async def ota_status(request):
        if not authenticated(request,device_token):raise web.HTTPUnauthorized()
        if ota is None:raise web.HTTPServiceUnavailable()
        return web.json_response(ota.status(),headers={'Cache-Control':'no-store'})

    async def ota_publish(request):
        if not authenticated(request,device_token):raise web.HTTPUnauthorized()
        if ota is None:raise web.HTTPServiceUnavailable()
        try:return web.json_response(ota.publish(await request.read()))
        except ValueError as exc:raise web.HTTPBadRequest(text=str(exc))

    app.router.add_get('/api/v1/ota',ota_status)
    app.router.add_post('/api/v1/ota',ota_publish)
    app.router.add_get("/api/v1/status",status)
    app.router.add_post("/internal/events",events)
    app.router.add_get("/api/v1/device",device)
    app.router.add_post("/api/v1/device/command",device_command)
    return app


def wifi_application(manager,config,metrics=None,ota=None):
    """Independent app: no control or ingest routes exist on this listener."""
    import time
    app=web.Application(client_max_size=2048)
    def authorize(request):
        token=config.get('wifi_token','')
        if not token or not hmac.compare_digest(request.headers.get('Authorization','').encode(),('Bearer '+token).encode()):
            raise web.HTTPUnauthorized()
    async def device_state(request):
        authorize(request)
        try:
            page=int(request.query.get('page','0'))
            if page<0:raise ValueError()
        except ValueError:raise web.HTTPBadRequest(text='invalid page')
        if metrics is not None:
            metrics.update(requests=metrics['requests']+1,last_request_unix=time.time(),last_peer=request.remote)
        return web.json_response({'version':1,'snapshot':manager.snapshot(page),'epoch':int(time.time()),
                                  'timezone':config.get('timezone','SGT-8'),**({'ota':ota.offer()} if ota and ota.offer() else {})},headers={'Cache-Control':'no-store'})
    async def firmware(request):
        authorize(request)
        data=ota.download(request.match_info['sequence']) if ota else None
        if data is None:raise web.HTTPNotFound()
        return web.Response(body=data,content_type='application/octet-stream',headers={'Cache-Control':'no-store'})
    async def telemetry(request):
        authorize(request)
        if ota is None:raise web.HTTPNotFound()
        try:ota.receive(await request.json())
        except (ValueError,TypeError):raise web.HTTPBadRequest(text='invalid telemetry')
        return web.json_response({'ok':True})
    app.router.add_get('/api/v1/ota/image/{sequence}',firmware)
    app.router.add_post('/api/v1/telemetry',telemetry)
    app.router.add_get('/api/v1/device-state',device_state)
    return app
