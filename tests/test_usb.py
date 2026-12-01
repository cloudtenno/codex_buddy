import asyncio
import json
import os
import threading
import time
from types import SimpleNamespace
import pytest
from bridge.device import SerialLink,find_port,MAX_LINE
from bridge.session_manager import SessionManager,Record
from bridge.usb_transport import UsbTransport,blocking


def test_serial_discovery_follows_identity_not_tty_number():
    ports=[SimpleNamespace(vid=0x303a,pid=0x1001,serial_number='buddy',device='/dev/ttyACM9')]
    assert find_port({'usb_serial':'buddy'},ports)=='/dev/ttyACM9'
    with pytest.raises(ConnectionError):find_port({'usb_serial':'other'},ports)
    with pytest.raises(ConnectionError):find_port({},ports+ports)


def test_real_serial_framing_ack_ids_fragments_and_oversized_lines():
    master,slave=os.openpty();path=os.ttyname(slave)
    failures=[]
    def emulate():
        try:
            data=bytearray()
            while True:
                data.extend(os.read(master,1024))
                lines=data.split(b'\n')
                content=next((line for line in lines[:-1] if line),None)
                if content is not None:break
            req=json.loads(content);rid=req['request_id']
            os.write(master,b'{"boot":"hello"}\nnot-json\n'+b'x'*5000+b'\n')
            os.write(master,(json.dumps({'ok':True,'protocol':2,'request_id':rid-1})+'\n').encode())
            ack=(json.dumps({'ok':True,'protocol':2,'request_id':rid,'answer':42})+'\n').encode()
            for part in (ack[:10],ack[10:]):os.write(master,part);time.sleep(.03)
        except Exception as exc:failures.append(exc)
    link=SerialLink(path,timeout=2).open();thread=threading.Thread(target=emulate);thread.start()
    try:
        assert link.request({'op':'status'})['answer']==42
        with pytest.raises(ValueError):link.request({'op':'status','padding':'x'*(MAX_LINE+1)})
    finally:
        link.close();thread.join(timeout=3);os.close(master);os.close(slave)
    assert not failures


def test_real_serial_timeout_and_exclusive_owner():
    master,slave=os.openpty();path=os.ttyname(slave)
    link=SerialLink(path,timeout=.1).open()
    try:
        with pytest.raises(Exception):SerialLink(path).open()
        with pytest.raises(TimeoutError):link.request({'op':'status'})
    finally:link.close();os.close(master);os.close(slave)


async def wait_until(condition,seconds=4):
    deadline=time.monotonic()+seconds
    while not condition():
        if time.monotonic()>=deadline:raise AssertionError('condition timed out')
        await asyncio.sleep(.02)


async def test_usb_worker_sync_reconnect_clock_and_reuses_one_owner():
    m=SessionManager();m.update_runtime([Record('chat','working')])
    links=[];present=[True]
    class Link:
        def __init__(self,port):self.calls=[];self.closed=False;links.append(self)
        def open(self):return self
        def close(self):self.closed=True
        def request(self,r):
            if not present[0]:raise OSError('unplugged')
            self.calls.append(r)
            if r['op']=='hello':return {'ok':True,'capabilities':['snapshot','time_sync','status','migrate_usb'],'legacy_wifi_keys_present':True}
            if r['op']=='status':return {'ok':True,'timezone':'SGT-8','transport':'usb','monitor_connected':True,'state':'working','fps':12}
            return {'ok':True}
    def discover(config):
        if not present[0]:raise ConnectionError('absent')
        return '/dev/renumbered'
    now=[100.0]
    u=UsbTransport(m,{},discover,Link,clock=lambda:now[0]);task=asyncio.create_task(u.run())
    try:
        await wait_until(lambda:u.device_status)
        assert len(links)==1
        ops=[r['op'] for r in links[0].calls]
        assert ops[:5]==['hello','status','time_sync','snapshot','migrate_usb']
        assert (await u.command({'op':'configure','brightness':128}))['ok']
        assert len(links)==1
        now[0]+=61
        await wait_until(lambda:sum(r['op']=='time_sync' for r in links[0].calls)==2)
        present[0]=False
        now[0]+=3
        await wait_until(lambda:not u.connected)
        assert u.diagnostics()['status']['state']=='unknown'
        present[0]=True
        await wait_until(lambda:u.connected)
        assert len(links)==2 and links[0].closed
        assert any(r['op']=='time_sync' for r in links[1].calls)
    finally:
        task.cancel();await asyncio.gather(task,return_exceptions=True);m.close()
    assert links[-1].closed


async def test_cancelled_io_finishes_before_handle_close():
    done=[]
    def request():time.sleep(.1);done.append(True)
    task=asyncio.create_task(blocking(request));await asyncio.sleep(.02);task.cancel()
    with pytest.raises(asyncio.CancelledError):await task
    assert done==[True]
