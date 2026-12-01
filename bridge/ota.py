"""Explicit device-pull OTA. Pending offers deliberately do not survive restart."""
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import struct
import time

BOARD='esp32-2424s012n-i'
MAX_IMAGE=0x1f0000


def atomic_private(path,data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    temporary=path.with_suffix('.tmp')
    fd=os.open(temporary,os.O_WRONLY|os.O_CREAT|os.O_TRUNC,0o600)
    os.fchmod(fd,0o600)
    with os.fdopen(fd,'wb') as f:f.write(data);f.flush();os.fsync(f.fileno())
    temporary.replace(path)


def image_version(data):
    if not 512<=len(data)<=MAX_IMAGE or data[0]!=0xe9 or struct.unpack_from('<H',data,12)[0]!=5 or struct.unpack_from('<I',data,32)[0]!=0xabcd5432:
        raise ValueError('Expected an ESP32-C3 app-only image within the OTA slot size')
    match=re.search(rb'BUDDY_IMAGE\|esp32-2424s012n-i\|([0-9A-Za-z._-]{1,31})\|',data)
    if not match:raise ValueError('Image has no compatible Codex Buddy build marker')
    return match[1].decode()


class OtaManager:
    def __init__(self,config,clock=time.time):
        self.directory=Path(config.get('ota_directory',str(Path(config.get('database','.local/sessions.sqlite')).parent/'ota')))
        self.key=bytes.fromhex(config.get('ota_key',''))
        if self.key and len(self.key)!=32:raise ValueError('OTA key must contain 32 random bytes')
        self.clock=clock;self.pending=None;self.image=None;self.published_at=0;self.telemetry={};self.telemetry_at=0
        self.sequence_path=self.directory/'sequence.json'
        self.sequence=json.loads(self.sequence_path.read_text()) if self.sequence_path.exists() else 0

    def publish(self,data):
        if not self.key:raise ValueError('Run buddy ota setup first')
        version=image_version(data)
        if self.sequence>=0xffffffff:raise ValueError("OTA sequence exhausted; reprovision before further updates")
        self.sequence+=1
        atomic_private(self.sequence_path,json.dumps(self.sequence).encode())
        sha=hashlib.sha256(data).hexdigest()
        payload=f'buddy-ota-v1\n{BOARD}\n{self.sequence}\n{version}\n{len(data)}\n{sha}'
        self.pending={'board':BOARD,'sequence':self.sequence,'version':version,'size':len(data),'sha256':sha,
                      'payload':payload,'mac':hmac.new(self.key,payload.encode(),hashlib.sha256).hexdigest(),
                      'path':f'/api/v1/ota/image/{self.sequence}'}
        self.image=bytes(data);self.published_at=self.clock()
        return self.pending

    def offer(self):
        return self.pending if self.pending and self.clock()-self.published_at<300 else None

    def download(self,sequence):
        offer=self.offer()
        if not offer or str(offer['sequence'])!=sequence:return None
        return self.image

    def receive(self,value):
        # Telemetry is signed too; never use unauthenticated status to infer success.
        if not isinstance(value,dict) or set(value)!={'payload','mac'}:raise ValueError('Invalid telemetry')
        payload=value['payload'];mac=value['mac']
        if not isinstance(payload,str) or len(payload)>1024 or not isinstance(mac,str) or not self.key or not hmac.compare_digest(mac,hmac.new(self.key,payload.encode(),hashlib.sha256).hexdigest()):
            raise ValueError('Invalid telemetry signature')
        data=json.loads(payload)
        allowed={'firmware','slot','ota_state','ota_sequence','ota_bytes','ota_size','ota_error','boot_pending','uptime_ms','wifi_icon','display'}
        if not isinstance(data,dict) or set(data)-allowed or any(type(v) not in (str,int,bool) for k,v in data.items() if k!='display'):raise ValueError('Invalid telemetry fields')
        if any(isinstance(v,str) and len(v)>80 for v in data.values()):raise ValueError('Invalid telemetry value')
        if 'display' in data:
            d=data['display']
            if not isinstance(d,dict) or set(d)!={'awake','reason','time_valid','schedule_enabled','quiet_start','quiet_end'}:raise ValueError('Invalid display fields')
            if any(type(d[k]) is not bool for k in ('awake','time_valid','schedule_enabled')):raise ValueError('Invalid display flags')
            if d['reason'] not in {'daytime','quiet_hours','activity','completion','schedule_disabled','unknown_time'}:raise ValueError('Invalid display reason')
            for k in ('quiet_start','quiet_end'):
                if not isinstance(d[k],str) or not re.fullmatch(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]',d[k]):raise ValueError('Invalid display schedule')
        self.telemetry=data;self.telemetry_at=self.clock()
        if self.pending and data.get('ota_sequence')==self.pending['sequence'] and data.get('ota_state') in {'verified','rolled_back','failed'}:
            self.pending=None;self.image=None

    def status(self):
        return {'enabled':bool(self.key),'pending':self.offer(),'device':self.telemetry,
                'device_age_seconds':max(0,self.clock()-self.telemetry_at) if self.telemetry_at else None}
