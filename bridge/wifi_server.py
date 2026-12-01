"""Optional address-bound read-only device listener; localhost control stays private."""
import asyncio
import ipaddress
from aiohttp import web
from .status_api import wifi_application


def validate_wifi_config(config):
    address=config.get('wifi_bind')
    if not address:return
    ip=ipaddress.IPv4Address(address)
    if not ip.is_private or ip.is_loopback or ip.is_unspecified or ip.is_multicast:
        raise ValueError('wifi_bind must be a specific private LAN IPv4 address')
    if not 1<=int(config.get('wifi_port',8766))<=65535:raise ValueError('Invalid Wi-Fi port')
    token=config.get('wifi_token','')
    if not isinstance(token,str) or len(token)<32 or token in {config.get('device_token'),config.get('ingest_token')}:
        raise ValueError('Set a separate random Wi-Fi device token')


class WifiServer:
    def __init__(self,manager,config,ota=None):
        self.manager=manager;self.config=config;self.metrics={'requests':0,'last_request_unix':None,'last_peer':None}
        self.ota=ota;self.listening=False;self.error=None

    def diagnostics(self):
        return dict(self.metrics,listening=self.listening,error=self.error,address=self.config.get('wifi_bind'),port=self.config.get('wifi_port',8766))

    async def run(self):
        if not self.config.get('wifi_bind'):return
        validate_wifi_config(self.config)
        while True:
            runner=web.AppRunner(wifi_application(self.manager,self.config,self.metrics,self.ota),access_log=None)
            try:
                await runner.setup()
                await web.TCPSite(runner,self.config['wifi_bind'],self.config.get('wifi_port',8766)).start()
                self.listening=True;self.error=None
                await asyncio.Future()
            except asyncio.CancelledError:raise
            except OSError as exc:self.error=type(exc).__name__
            finally:
                self.listening=False;await runner.cleanup()
            await asyncio.sleep(5)
