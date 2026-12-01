"""Bounded, acknowledged native USB serial transport (one owner per device)."""
import json
import secrets
import time
import serial
from serial.tools import list_ports

MAX_LINE=4095


def find_port(config, ports=None):
    if config.get('usb_port'):
        return config['usb_port']
    ports=list(list_ports.comports() if ports is None else ports)
    matches=[p for p in ports if p.vid==0x303a and p.pid==0x1001 and
             (not config.get('usb_serial') or p.serial_number==config['usb_serial'])]
    if len(matches)!=1:
        raise ConnectionError('Configured Buddy is absent' if not matches else 'Multiple ESP devices: configure usb_serial')
    return matches[0].device


class SerialLink:
    def __init__(self, port, factory=serial.Serial, timeout=2.5):
        self.port=port;self.factory=factory;self.timeout=timeout
        self.counter=secrets.randbelow(2**30);self.channel=None
        self.buffer=bytearray();self.discard=False

    def open(self):
        channel=self.factory()
        channel.port=self.port;channel.baudrate=115200;channel.timeout=.05
        channel.write_timeout=1;channel.exclusive=True
        # Set before open to avoid the USB-Serial/JTAG reset pulse sequence.
        channel.dtr=True;channel.rts=False
        try:
            channel.open();channel.reset_input_buffer()
            # End any partial command left by a disconnect before the handshake.
            channel.write(b'\n');channel.flush()
        except BaseException:
            channel.close();raise
        self.channel=channel
        self.buffer.clear();self.discard=False
        return self

    def close(self):
        if self.channel:self.channel.close();self.channel=None

    def request(self, request):
        self.counter=(self.counter+1)%2**32
        rid=self.counter
        payload=dict(request,protocol=2,request_id=rid)
        data=(json.dumps(payload,separators=(',',':'))+'\n').encode()
        if len(data)>MAX_LINE+1:raise ValueError('USB command exceeds 4095 bytes')
        if not self.channel:raise ConnectionError('USB is closed')
        self.channel.write(data);self.channel.flush()
        deadline=time.monotonic()+self.timeout
        while time.monotonic()<deadline:
            chunk=self.channel.read(max(1,min(self.channel.in_waiting,4096)))
            for byte in chunk:
                if byte==10:
                    line=bytes(self.buffer);self.buffer.clear()
                    if self.discard:self.discard=False;continue
                    try:reply=json.loads(line)
                    except (ValueError,UnicodeError):continue
                    if isinstance(reply,dict) and reply.get('protocol')==2 and reply.get('request_id')==rid and isinstance(reply.get('ok'),bool):
                        return reply
                elif not self.discard:
                    if len(self.buffer)<MAX_LINE:self.buffer.append(byte)
                    else:self.discard=True;self.buffer.clear()
        raise TimeoutError('Buddy acknowledgement timed out; flash USB protocol v2 firmware')


def exchange(port,request,timeout=2.5):
    """For explicit maintenance with the service stopped; normal tools use its API."""
    link=SerialLink(port,timeout=timeout).open()
    try:return link.request(request)
    finally:link.close()
