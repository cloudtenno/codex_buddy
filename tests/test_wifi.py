import pytest
from aiohttp.test_utils import TestClient,TestServer
from bridge import status_api
from bridge.session_manager import SessionManager,Record

async def test_wifi_endpoint_is_authenticated_read_only_and_has_clock():
    m=SessionManager();m.update_runtime([Record('a','working')]);config={'wifi_token':'wireless-secret','timezone':'SGT-8'}
    factory=getattr(status_api,'wifi_application',lambda m,c:status_api.application(m,'local','ingest'))
    try:
        async with TestClient(TestServer(factory(m,config))) as client:
            path='/api/v1/device-state'
            assert (await client.get(path)).status==401
            for token in ('local','ingest','wrong'):
                assert (await client.get(path,headers={'Authorization':'Bearer '+token})).status==401
            h={'Authorization':'Bearer wireless-secret'}
            r=await client.get(path,headers=h);assert r.status==200
            value=await r.json();assert value['version']==1 and value['snapshot']['state']=='working'
            assert value['timezone']=='SGT-8' and value['epoch']>1577836800
            assert (await client.get(path+'?page=-1',headers=h)).status==400
            for private in ('/internal/events','/api/v1/device','/api/v1/device/command'):
                assert (await client.post(private,headers=h,json={})).status==404
            assert (await client.post(path,headers=h,json={})).status==405
    finally:m.close()

@pytest.mark.parametrize('address',['0.0.0.0','127.0.0.1','8.8.8.8','224.0.0.1'])
def test_wifi_listener_requires_specific_lan_address(address):
    from bridge.wifi_server import validate_wifi_config
    with pytest.raises(ValueError):validate_wifi_config({'wifi_bind':address,'wifi_token':'a'*40})


def test_wifi_token_cannot_reuse_local_control_token():
    from bridge.wifi_server import validate_wifi_config
    with pytest.raises(ValueError):validate_wifi_config({'wifi_bind':'192.0.2.10','wifi_token':'a'*40,'device_token':'a'*40})

async def test_wifi_listener_retries_missing_interface_without_affecting_monitor():
    import asyncio
    from bridge.wifi_server import WifiServer
    m=SessionManager();m.update_runtime([Record('a','completed')])
    s=WifiServer(m,{'wifi_bind':'192.0.2.20','wifi_port':8766,'wifi_token':'a'*40})
    task=asyncio.create_task(s.run())
    try:
        for _ in range(50):
            if s.error:break
            await asyncio.sleep(.01)
        assert not s.listening and s.error=='OSError'
        assert m.snapshot()['state']=='completed'
    finally:task.cancel();await asyncio.gather(task,return_exceptions=True);m.close()

async def test_usb_snapshot_pause_does_not_pause_clock_or_status():
    import asyncio
    from bridge.usb_transport import UsbTransport
    m=SessionManager();m.update_runtime([Record('a','working')]);calls=[]
    class Link:
        def __init__(self,p):pass
        def open(self):pass
        def close(self):pass
        def request(self,r):
            calls.append(r['op'])
            if r['op']=='hello':return {'ok':True,'capabilities':['snapshot','time_sync','status','migrate_usb']}
            if r['op']=='status':return {'ok':True,'timezone':'SGT-8'}
            return {'ok':True}
    now=[100.];u=UsbTransport(m,{},discover=lambda c:'fake',link_factory=Link,clock=lambda:now[0])
    task=asyncio.create_task(u.run())
    try:
        for _ in range(50):
            if u.device_status:break
            await asyncio.sleep(.02)
        assert u.connected
        await u.command({'op':'usb_delivery','duration_ms':60000});count=calls.count('snapshot')
        now[0]+=30;await asyncio.sleep(.3)
        assert calls.count('snapshot')==count and calls.count('status')>=2
        now[0]+=31;await asyncio.sleep(.3)
        assert calls.count('snapshot')>count and calls.count('time_sync')>=2
    finally:task.cancel();await asyncio.gather(task,return_exceptions=True);m.close()


def test_wifi_init_keeps_credentials_private_and_prepares_canonical_url(tmp_path):
    import os,subprocess,sys,yaml
    config=tmp_path/'config.yaml';settings=tmp_path/'wifi.yaml'
    config.write_text(yaml.safe_dump({'device_token':'a'*40,'ingest_token':'b'*40,'codex_socket':'/unused','database':str(tmp_path/'db')}))
    settings.write_text(yaml.safe_dump({'ssid':'example','password':"has'an-apostrophe"}))
    p=subprocess.run([sys.executable,'-m','bridge.main','--config',str(config),'wifi-init',str(settings),'--bind','192.0.2.10'],check=True,capture_output=True,text=True)
    c=yaml.safe_load(config.read_text());w=yaml.safe_load(settings.read_text())
    assert c['wifi_bind']=='192.0.2.10' and c['wifi_port']==8766
    assert len(w['token'])>=32 and w['token']==c['wifi_token'] and w['token'] not in {c['device_token'],c['ingest_token']}
    assert w['url']=='http://192.0.2.10:8766/api/v1/device-state'
    assert w['password']=="has'an-apostrophe"
    assert not os.stat(config).st_mode&0o077 and not os.stat(settings).st_mode&0o077
    assert w['password'] not in p.stdout+p.stderr and w['token'] not in p.stdout+p.stderr
