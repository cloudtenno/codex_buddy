"""OTA safety boundaries: explicit publication, auth, immutable images and replay order."""
import hashlib
import hmac
import struct
import pytest
from aiohttp.test_utils import TestClient, TestServer
from bridge import status_api
from bridge.session_manager import SessionManager


def image(version='0.7.0'):
    data=bytearray(1024);data[0]=0xe9;struct.pack_into('<H',data,12,5)
    struct.pack_into('<I',data,32,0xabcd5432)
    marker=f'BUDDY_IMAGE|esp32-2424s012n-i|{version}|'.encode()
    data[400:400+len(marker)]=marker
    return bytes(data)


def test_publish_validates_image_and_persists_replay_counter(tmp_path):
    from bridge.ota import OtaManager
    key='ab'*32;c={'ota_key':key,'ota_directory':str(tmp_path)}
    ota=OtaManager(c);assert ota.offer() is None
    data=image();m=ota.publish(data)
    assert m['size']==1024 and m['sha256']==hashlib.sha256(data).hexdigest()
    assert m['version']=='0.7.0' and m['board']=='esp32-2424s012n-i'
    assert hmac.compare_digest(m['mac'],hmac.new(bytes.fromhex(key),m['payload'].encode(),hashlib.sha256).hexdigest())
    first=m['sequence'];assert OtaManager(c).offer() is None
    assert OtaManager(c).publish(data)['sequence']>first
    for invalid in (b'bad',b'\xff'*0x200000,image().replace(b'BUDDY_IMAGE',b'WRONG_IMAGE'),data[:12]+b'\x00\x00'+data[14:]):
        with pytest.raises(ValueError):ota.publish(invalid)


async def test_ota_routes_enforce_local_control_and_download_auth(tmp_path):
    from bridge.ota import OtaManager
    ota=OtaManager({'ota_key':'ab'*32,'ota_directory':str(tmp_path)})
    manager=SessionManager()
    try:
        async with TestClient(TestServer(status_api.application(manager,'local','ingest',ota=ota))) as local, TestClient(TestServer(status_api.wifi_application(manager,{'wifi_token':'wifi'},ota=ota))) as lan:
            assert (await local.post('/api/v1/ota',data=image())).status==401
            assert (await lan.post('/api/v1/ota',data=image(),headers={'Authorization':'Bearer wifi'})).status==404
            r=await local.post('/api/v1/ota',data=image(),headers={'Authorization':'Bearer local'});assert r.status==200
            manifest=await r.json()
            assert (await lan.get(manifest['path'])).status==401
            r=await lan.get(manifest['path'],headers={'Authorization':'Bearer wifi'});assert await r.read()==image()
            offer=(await (await lan.get('/api/v1/device-state',headers={'Authorization':'Bearer wifi'})).json())['ota']
            assert offer['sha256']==manifest['sha256']
            assert (await local.post('/api/v1/ota',data=b'bad',headers={'Authorization':'Bearer local'})).status==400
    finally:manager.close()


def test_offer_expires_and_device_reports_require_valid_signature(tmp_path):
    from bridge.ota import OtaManager
    now=[100.];key=bytes.fromhex('ab'*32)
    ota=OtaManager({'ota_key':key.hex(),'ota_directory':str(tmp_path)},clock=lambda:now[0])
    m=ota.publish(image());assert ota.download(str(m['sequence']))==image()
    now[0]+=301;assert ota.offer() is None and ota.download(str(m['sequence'])) is None
    import json
    def report(data):
        p=json.dumps(data);return {'payload':p,'mac':hmac.new(key,p.encode(),hashlib.sha256).hexdigest()}
    m=ota.publish(image());r=report({'firmware':'codex-buddy-0.7.0','ota_sequence':m['sequence'],'ota_state':'verified'})
    with pytest.raises(ValueError):ota.receive(dict(r,mac='0'*64))
    assert ota.offer() is not None
    ota.receive(r);assert ota.offer() is None and ota.status()['device']['ota_state']=='verified'
    assert ota.status()['device_age_seconds']==0
    with pytest.raises(ValueError):ota.receive(report({'conversation':'private'}))


async def test_telemetry_route_auth_and_strict_body(tmp_path):
    from bridge.ota import OtaManager
    ota=OtaManager({'ota_key':'ab'*32,'ota_directory':str(tmp_path)});manager=SessionManager()
    try:
        async with TestClient(TestServer(status_api.wifi_application(manager,{'wifi_token':'wifi'},ota=ota))) as client:
            assert (await client.post('/api/v1/telemetry',json={})).status==401
            assert (await client.post('/api/v1/telemetry',json={},headers={'Authorization':'Bearer wifi'})).status==400
    finally:manager.close()


def test_restarting_bridge_cannot_republish_unrequested_update(tmp_path):
    from bridge.ota import OtaManager
    c={'ota_key':'ab'*32,'ota_directory':str(tmp_path)}
    a=OtaManager(c);first=a.publish(image())['sequence']
    b=OtaManager(c);assert b.offer() is None and b.download(str(first)) is None
    second=b.publish(image('0.7.1'))['sequence'];assert second>first

async def test_ota_key_setup_reaches_exclusive_usb_command_queue():
    import asyncio
    from bridge.usb_transport import UsbTransport
    manager=SessionManager();usb=UsbTransport(manager,{})
    usb.connected=True
    try:
        task=asyncio.create_task(usb.command({'op':'ota_configure','key':'ab'*32}))
        await asyncio.sleep(0)
        if task.done():await task
        value,future=usb.commands.get_nowait()
        assert value['op']=='ota_configure' and value['key']=='ab'*32
        future.set_result({'ok':True});assert await task=={'ok':True}
        assert 'key' not in str(usb.diagnostics())
    finally:manager.close()

async def test_upload_accepts_exact_slot_capacity_but_rejects_one_byte_more(tmp_path):
    from bridge.ota import OtaManager
    manager=SessionManager();ota=OtaManager({'ota_key':'ab'*32,'ota_directory':str(tmp_path)})
    data=image()+b'\0'*(0x1f0000-1024)
    try:
        async with TestClient(TestServer(status_api.application(manager,'local','ingest',ota=ota))) as client:
            headers={'Authorization':'Bearer local'}
            assert (await client.post('/api/v1/ota',data=data,headers=headers)).status==200
            assert (await client.post('/api/v1/ota',data=data+b'\0',headers=headers)).status in {400,413}
    finally:manager.close()


def test_signed_display_telemetry_is_bounded_and_typed(tmp_path):
    import json
    from bridge.ota import OtaManager
    key=bytes.fromhex('ab'*32);ota=OtaManager({'ota_key':key.hex(),'ota_directory':str(tmp_path)})
    def envelope(display):
        p=json.dumps({'firmware':'codex-buddy-0.8.0','display':display})
        return {'payload':p,'mac':hmac.new(key,p.encode(),hashlib.sha256).hexdigest()}
    display={'awake':False,'time_valid':True,'reason':'quiet_hours','schedule_enabled':True,'quiet_start':'18:15','quiet_end':'09:00'}
    ota.receive(envelope(display));assert ota.status()['device']['display']==display
    for bad in (dict(display,awake='yes'),dict(display,quiet_end='25:99'),dict(display,private='content'),dict(display,reason='x'*100)):
        with pytest.raises(ValueError):ota.receive(envelope(bad))
