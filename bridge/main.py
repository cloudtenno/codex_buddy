from __future__ import annotations
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import signal
import subprocess
import time

import yaml
from aiohttp import ClientSession, ClientError, ClientResponseError, ClientTimeout, web
from .session_manager import SessionManager
from .codex_monitor import monitor
from .weekly_usage import monitor_usage
from .status_api import application
from .ota import OtaManager
from .usb_transport import UsbTransport
from .wifi_server import WifiServer,validate_wifi_config

ROOT=Path(__file__).resolve().parent.parent
DEFAULT_CONFIG=ROOT/".local/config.yaml"


def private_write(path,text):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    os.fchmod(fd,0o600)
    with os.fdopen(fd,"w") as stream:stream.write(text)


def load_config(path):
    path=Path(path)
    config=yaml.safe_load(path.read_text())
    for key in ("device_token","ingest_token"):
        if len(config.get(key,""))<32:
            raise ValueError("Set random tokens with buddy init")
    config["codex_socket"]=str(Path(config["codex_socket"]).expanduser())
    config["database"]=str(Path(config["database"]).expanduser().resolve())
    config["bind"]="127.0.0.1"
    config.setdefault("timezone","SGT-8")
    validate_wifi_config(config)
    return config


async def serve(config):
    Path(config["database"]).parent.mkdir(parents=True,exist_ok=True)
    manager=SessionManager(config["database"])
    usb=UsbTransport(manager,config)
    ota=OtaManager(config)
    wifi=WifiServer(manager,config,ota)
    app=application(manager,config["device_token"],config["ingest_token"],usb,wifi,ota)
    runner=web.AppRunner(app,access_log=None);await runner.setup()
    await web.TCPSite(runner,"127.0.0.1",config["port"]).start()
    tasks=[asyncio.create_task(monitor(manager,config["codex_socket"])),
           asyncio.create_task(monitor_usage(manager,config["codex_socket"])),asyncio.create_task(usb.run()),asyncio.create_task(wifi.run())]
    stop=asyncio.Event()
    for sig in (signal.SIGTERM,signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(sig,stop.set)
    print(f"Codex Buddy USB service; local diagnostics on 127.0.0.1:{config['port']}",flush=True)
    try:await stop.wait()
    finally:
        for task in tasks:task.cancel()
        await asyncio.gather(*tasks,return_exceptions=True)
        await runner.cleanup()
        manager.close()


async def health(config):
    async with ClientSession() as client:
        async with client.get(f"http://127.0.0.1:{config['port']}/api/v1/status",
                              headers={"Authorization":"Bearer "+config["device_token"]}) as result:
            result.raise_for_status();data=await result.json()
            data.pop("sessions",None)
            print(json.dumps(data,indent=2))


async def device_api(config, command=None):
    endpoint="/api/v1/device"+("/command" if command else "")
    deadline=time.monotonic()+4 if command else 0
    async with ClientSession(timeout=ClientTimeout(total=8 if command else 3)) as client:
        while True:
            try:
                async with client.request("POST" if command else "GET",f"http://127.0.0.1:{config['port']}"+endpoint,
                                          json=command,headers={"Authorization":"Bearer "+config["device_token"]}) as response:
                    response.raise_for_status();return await response.json()
            except ClientError as exc:
                if isinstance(exc,ClientResponseError) and exc.status!=503:raise
                if time.monotonic()>=deadline:raise
                await asyncio.sleep(.25)


def install_service(config_path):
    directory=Path.home()/".config/systemd/user";directory.mkdir(parents=True,exist_ok=True)
    # Quoted systemd arguments support spaces in the workspace path.
    executable=ROOT/".venv/bin/python"
    body=("[Unit]\nDescription=Codex Buddy session monitor\n\n"
          "[Service]\nType=simple\n"
          f'WorkingDirectory={str(ROOT).replace("%","%%")}\nExecStart="{str(executable).replace("%","%%")}" -m bridge.main --config "{str(Path(config_path).resolve()).replace("%","%%")}" serve\n'
          "Restart=on-failure\nRestartSec=3\nUMask=0077\n\n[Install]\nWantedBy=default.target\n")
    private_write(directory/"codex-buddy.service",body)
    subprocess.run(["systemctl","--user","daemon-reload"],check=True)
    subprocess.run(["systemctl","--user","enable","--now","codex-buddy.service"],check=True)
    subprocess.run(["systemctl","--user","is-active","--quiet","codex-buddy.service"],check=True)
    print("User service installed and started")


def _main():
    parser=argparse.ArgumentParser(description="Codex Buddy local monitor and USB setup")
    parser.add_argument("--config",type=Path,default=DEFAULT_CONFIG)
    commands=parser.add_subparsers(dest="command",required=True)
    init=commands.add_parser("init");init.add_argument("--usb-serial");init.add_argument("--port",type=int,default=8765)
    commands.add_parser("serve");commands.add_parser("health");commands.add_parser("install-service")
    provision=commands.add_parser("provision");provision.add_argument("--timezone");provision.add_argument("--brightness",type=int);provision.add_argument("--rotation",type=int)
    provision.add_argument('--schedule-enabled',action=argparse.BooleanOptionalAction,default=None)
    provision.add_argument('--quiet-start');provision.add_argument('--quiet-end')
    commands.add_parser("device-status")
    commands.add_parser("usb-monitor",help="Show the status of automatic USB delivery")
    setup=commands.add_parser("wifi-init");setup.add_argument("settings",type=Path);setup.add_argument("--bind",required=True);setup.add_argument("--port",type=int,default=8766)
    wifi=commands.add_parser("wifi-provision");wifi.add_argument("settings",type=Path,help="Private YAML file with ssid/password/url/token")
    ota=commands.add_parser('ota');ota_commands=ota.add_subparsers(dest='ota_command',required=True)
    ota_commands.add_parser('setup');ota_commands.add_parser('status')
    upload=ota_commands.add_parser('upload');upload.add_argument('image',type=Path)
    codex=commands.add_parser("codex");codex.add_argument("args",nargs=argparse.REMAINDER)
    options=parser.parse_args()
    if options.command=="init":
        if options.config.exists():raise SystemExit("Configuration already exists; edit it rather than rotating tokens accidentally")
        config={"bind":"127.0.0.1","port":options.port,"usb_serial":options.usb_serial,"timezone":"SGT-8","codex_socket":str(Path.home()/".codex/app-server-control/app-server-control.sock"),
                "device_token":secrets.token_urlsafe(32),"ingest_token":secrets.token_urlsafe(32),"database":str(ROOT/".local/sessions.sqlite")}
        private_write(options.config,yaml.safe_dump(config));print("Private configuration created")
        return
    config=load_config(options.config)
    if options.command=="serve":asyncio.run(serve(config))
    elif options.command=="health":asyncio.run(health(config))
    elif options.command=="install-service":install_service(options.config)
    elif options.command in {"device-status","usb-monitor"}:print(json.dumps(asyncio.run(device_api(config)),indent=2))
    elif options.command=="provision":
        settings={"op":"configure"}
        for key in ("timezone","brightness","rotation","schedule_enabled","quiet_start","quiet_end"):
            if getattr(options,key) is not None:settings[key]=getattr(options,key)
        result=asyncio.run(device_api(config,settings))
        if result.get("ok") and options.timezone:
            config["timezone"]=options.timezone
            private_write(options.config,yaml.safe_dump(config))
        print(json.dumps(result))
    elif options.command=="wifi-init":
        value=yaml.safe_load(options.settings.read_text())
        if not isinstance(value,dict) or not {'ssid','password'}<=set(value) or set(value)-{'ssid','password','url','token'}:raise ValueError('Settings require ssid/password')
        candidate=dict(config,wifi_bind=options.bind,wifi_port=options.port)
        if not candidate.get('wifi_token'):candidate['wifi_token']=secrets.token_urlsafe(32)
        validate_wifi_config(candidate)
        value.update(url=f'http://{options.bind}:{options.port}/api/v1/device-state',token=candidate['wifi_token'])
        private_write(options.config,yaml.safe_dump(candidate));private_write(options.settings,yaml.safe_dump(value))
        print('Private Wi-Fi settings prepared. Restart codex-buddy.service, then run wifi-provision with this file.')
    elif options.command=="wifi-provision":
        value=yaml.safe_load(options.settings.read_text())
        if not isinstance(value,dict) or set(value)!={'ssid','password','url','token'}:raise ValueError('Wi-Fi settings require ssid/password/url/token')
        print(json.dumps(asyncio.run(device_api(config,dict(value,op='wifi_configure')))))
    elif options.command=='ota':
        if options.ota_command=='setup':
            if not config.get('ota_key'):
                config['ota_key']=secrets.token_hex(32);private_write(options.config,yaml.safe_dump(config))
            result=asyncio.run(device_api(config,{'op':'ota_configure','key':config['ota_key']}))
            if not result.get('ok'):raise ValueError('OTA key provisioning failed')
            print('OTA key provisioned; board rebooting. Restart codex-buddy.service to load the host key.')
        else:
            async def call():
                async with ClientSession() as client:
                    async with client.request('POST' if options.ota_command=='upload' else 'GET',
                        f"http://127.0.0.1:{config['port']}/api/v1/ota",
                        data=options.image.read_bytes() if options.ota_command=='upload' else None,
                        headers={'Authorization':'Bearer '+config['device_token']}) as response:
                        if response.status!=200:raise ValueError(await response.text())
                        return await response.json()
            print(json.dumps(asyncio.run(call()),indent=2))
    elif options.command=="codex":
        from .relay import run_codex
        args=options.args
        if args[:1]==["--"]:args=args[1:]
        raise SystemExit(asyncio.run(run_codex(config,args)))

def main():
    try:_main()
    except (ClientError,ConnectionError,TimeoutError,ValueError) as exc:
        raise SystemExit("Buddy could not complete the request: "+str(exc)+". Check the service and USB connection.")

if __name__=="__main__":main()
