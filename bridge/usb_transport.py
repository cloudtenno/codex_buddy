"""Persistent USB delivery, reconnects and PC clock sync behind one interface."""
import asyncio
import json
import time
from .device import SerialLink,find_port


async def blocking(call,*args):
    """Do not close a serial handle while a cancelled worker thread still uses it."""
    task=asyncio.create_task(asyncio.to_thread(call,*args))
    try:return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.gather(task,return_exceptions=True)
        raise


class UsbTransport:
    def __init__(self, manager, config, discover=find_port, link_factory=SerialLink, clock=time.monotonic, wall_clock=time.time):
        self.manager=manager;self.config=config;self.discover=discover;self.link_factory=link_factory
        self.clock=clock;self.wall_clock=wall_clock
        self.pause_until=0
        self.connected=False;self.port=None;self.last_error=None;self.device_status={};self.status_at=None
        self.commands=asyncio.Queue(maxsize=16);self.link=None

    def diagnostics(self):
        age=None if self.status_at is None else round((self.clock()-self.status_at)*1000)
        status=self.device_status.copy()
        stale=not self.connected or age is None or age>5000
        if stale and status:status.update(monitor_connected=False,state='unknown')
        return {'connected':self.connected,'port':self.port,'last_error':self.last_error,
                'status_age_ms':age,'status_stale':stale,'status':status}

    async def command(self,value):
        if value.get('op')=='usb_delivery':
            duration=value.get('duration_ms',0)
            if type(duration) is not int or not 0<=duration<=60000:raise ValueError('Invalid pause duration')
            self.pause_until=self.clock()+duration/1000
            return {'ok':True,'paused_ms':duration}
        if value.get('op') not in {'configure','preview','lcd_test','wifi_configure','ota_configure'}:
            raise ValueError('Only display settings and preview commands are available')
        if not self.connected:raise ConnectionError('Buddy USB is disconnected')
        future=asyncio.get_running_loop().create_future()
        try:self.commands.put_nowait((value,future))
        except asyncio.QueueFull:raise ConnectionError('Device command queue is full')
        return await asyncio.wait_for(future,6)

    async def _request(self, request, require_ok=True):
        result=await blocking(self.link.request,request)
        if require_ok and not result['ok']:raise RuntimeError('Device rejected '+request['op'])
        return result

    def _fail_commands(self):
        while not self.commands.empty():
            _,future=self.commands.get_nowait()
            if not future.done():future.set_exception(ConnectionError('Buddy USB disconnected'))

    async def run(self):
        try:
            while True:
                try:
                    self.port=self.discover(self.config)
                    self.link=self.link_factory(self.port)
                    await blocking(self.link.open)
                    hello=await self._request({'op':'hello'})
                    if not {'snapshot','time_sync','status','migrate_usb'}<=set(hello.get('capabilities',[])):
                        raise RuntimeError('USB firmware capabilities missing')
                    # Synchronize before normal rendering; configure timezone only
                    # if needed, avoiding unnecessary NVS writes on reconnect.
                    status=await self._request({'op':'status'})
                    tz=self.config.get('timezone','SGT-8')
                    if status.get('timezone')!=tz:await self._request({'op':'configure','timezone':tz})
                    await self._request({'op':'time_sync','epoch':int(self.wall_clock())})
                    await self._request({'op':'snapshot','snapshot':self.manager.snapshot(0)})
                    if hello.get('legacy_wifi_keys_present'):await self._request({'op':'migrate_usb'})
                    self.connected=True;self.last_error=None
                    page=0;normal_page=0;alert_turn=False;next_page=self.clock()+5
                    next_clock=self.clock()+60;next_send=0;next_status=0;last_key=None
                    while True:
                        now=self.clock()
                        snapshot=self.manager.snapshot(page)
                        if now>=next_page:
                            if snapshot['has_attention'] and alert_turn:page=snapshot['next_attention_page']
                            else:normal_page=(normal_page+1)%snapshot['page_count'];page=normal_page
                            alert_turn=not alert_turn;next_page=now+5
                            snapshot=self.manager.snapshot(page)
                        stable={k:v for k,v in snapshot.items() if k not in {'snapshot_id','verified_age_ms'}}
                        stable['weekly_usage']={k:v for k,v in stable.get('weekly_usage',{}).items() if k not in {'verified_age_ms','valid_for_ms'}}
                        key=json.dumps(stable,sort_keys=True)
                        if now>=self.pause_until and (now>=next_send or key!=last_key):
                            await self._request({'op':'snapshot','snapshot':snapshot})
                            last_key=key;next_send=now+2
                        if now>=next_clock:
                            await self._request({'op':'time_sync','epoch':int(self.wall_clock())});next_clock=now+60
                        if now>=next_status:
                            self.device_status=await self._request({'op':'status'})
                            self.status_at=self.clock();next_status=now+2
                        if not self.commands.empty():
                            value,future=self.commands.get_nowait()
                            if not future.cancelled():
                                try:
                                    result=await self._request(value,require_ok=False)
                                    if result['ok'] and 'timezone' in value:self.config['timezone']=value['timezone']
                                    if not future.done():future.set_result(result)
                                except Exception as exc:
                                    if not future.done():future.set_exception(ConnectionError(type(exc).__name__))
                                    raise
                        await asyncio.sleep(.1)
                except asyncio.CancelledError:raise
                except Exception as exc:
                    self.connected=False;self.last_error=type(exc).__name__+': '+str(exc)
                    self._fail_commands()
                finally:
                    self.connected=False
                    if self.link:
                        # The synchronous request has bounded reads/writes. Close
                        # only after that thread completes on normal failures.
                        await asyncio.to_thread(self.link.close);self.link=None
                await asyncio.sleep(1)
        finally:self._fail_commands()
