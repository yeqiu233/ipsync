"""Small bounded RFC6455 transport for authenticated terminal sessions.
The existing POST API remains the compatibility path. No arbitrary URL or host input.
"""
import base64
import hashlib
import json
import select
import struct
import time
from urllib.parse import urlsplit

MAX_FRAME=32768
class ProtocolError(Exception):pass

def accept_key(value):
    try:decoded=base64.b64decode(value,validate=True)
    except Exception:raise ProtocolError('invalid WebSocket key') from None
    if len(decoded)!=16:raise ProtocolError('invalid WebSocket key')
    return base64.b64encode(hashlib.sha1((value+'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode('ascii')).digest()).decode('ascii')

def frame(opcode,payload=b''):
    size=len(payload)
    head=bytes([0x80|opcode])
    if size<126:head+=bytes([size])
    elif size<=65535:head+=b'\x7e'+struct.pack('!H',size)
    else:head+=b'\x7f'+struct.pack('!Q',size)
    return head+payload

class Decoder:
    def __init__(self):self.data=bytearray()
    def feed(self,chunk):
        self.data.extend(chunk);messages=[]
        while len(self.data)>=2:
            first,second=self.data[:2];opcode=first&15;size=second&127;pos=2
            if first&0xf0!=0x80 or not second&0x80 or opcode not in (1,8,9,10):raise ProtocolError('unsupported WebSocket frame')
            if size==126:
                if len(self.data)<4:break
                size=struct.unpack('!H',self.data[2:4])[0];pos=4
                if size<126:raise ProtocolError('invalid frame length')
            elif size==127:
                if len(self.data)<10:break
                size=struct.unpack('!Q',self.data[2:10])[0];pos=10
                if size<65536:raise ProtocolError('invalid frame length')
            if size>MAX_FRAME or opcode>=8 and size>125 or opcode==8 and size==1:raise ProtocolError('frame too large or invalid')
            if len(self.data)<pos+4+size:break
            mask=self.data[pos:pos+4];pos+=4
            payload=bytes(v^mask[i%4] for i,v in enumerate(self.data[pos:pos+size]))
            del self.data[:pos+size];messages.append((opcode,payload))
        if len(self.data)>MAX_FRAME+14:raise ProtocolError('buffer too large')
        return messages

def serve(handler,terminals,owner,valid):
    # A single-use ticket is acquired only by the same-origin JSON POST API.
    # Origin and cookie are also checked before switching HTTP protocols.
    h=handler.headers
    try:
        origin=urlsplit(h.get('Origin',''))
        if origin.scheme not in ('http','https') or origin.netloc.lower()!=h.get('Host','').lower() or origin.username or origin.password or origin.path or origin.query or origin.fragment:raise ProtocolError('origin mismatch')
        if h.get('Upgrade','').lower()!='websocket' or 'upgrade' not in [x.strip().lower() for x in h.get('Connection','').split(',')] or h.get('Sec-WebSocket-Version')!='13':raise ProtocolError('upgrade required')
        protocol=h.get('Sec-WebSocket-Protocol','')
        if not protocol.startswith('ipsync.') or len(protocol)>100 or ',' in protocol:raise ProtocolError('ticket required')
        accept=accept_key(h.get('Sec-WebSocket-Key',''))
        if not valid():raise ProtocolError('login expired')
        token,s=terminals.consume_ticket(owner,protocol[7:])
        try:terminals.check_config(s)
        except Exception:
            terminals.release_wire(s);raise
    except Exception:
        handler.send(403,{'error':'实时连接不可用，请使用 HTTP 兼容模式'});return
    sock=handler.connection
    try:
        handler.protocol_version='HTTP/1.1';handler.close_connection=True
        handler.send_response(101);handler.send_header('Upgrade','websocket');handler.send_header('Connection','Upgrade');handler.send_header('Sec-WebSocket-Accept',accept);handler.send_header('Sec-WebSocket-Protocol',protocol);handler.end_headers();handler.wfile.flush()
        sock.settimeout(3)
        def send(value):sock.sendall(frame(1,json.dumps(value,ensure_ascii=False,separators=(',',':')).encode()))
        decoder=Decoder();offset=None;pending=None;last=time.monotonic();last_ping=last
        while valid() and not s['closed'] and not terminals.console.stop.is_set():
            now=time.monotonic()
            if now-last>30:break
            if now-last_ping>=10:sock.sendall(frame(9,b'ipsync'));last_ping=now
            readable,_,_=select.select([sock],[],[],.05)
            if readable:
                data=sock.recv(16384)
                if not data:break
                for op,payload in decoder.feed(data):
                    last=time.monotonic()
                    if op==8:sock.sendall(frame(8,payload));return
                    if op==9:sock.sendall(frame(10,payload));continue
                    if op==10:continue
                    obj=json.loads(payload.decode('utf-8'))
                    if not isinstance(obj,dict):raise ProtocolError('invalid message')
                    action=obj.get('action')
                    if action=='subscribe':
                        if offset is not None:raise ProtocolError('already subscribed')
                        offset=obj.get('offset');terminals.output(s,offset)
                    elif action=='ack':
                        if pending is None or type(obj.get('offset')) is not int or obj['offset']!=pending:raise ProtocolError('invalid ack')
                        offset=pending;pending=None
                    elif action in ('input','resize','touch'):
                        seq=obj.get('seq')
                        if type(seq) is not int or not 0<=seq<=2**53-1:raise ProtocolError('invalid sequence')
                        try:
                            terminals.handle(owner,{**obj,'id':token},valid);send({'type':'result','seq':seq,'ok':True})
                        except Exception:
                            send({'type':'result','seq':seq,'ok':False,'error':'终端操作失败，输入结果可能不明确'})
                    elif action=='pause':
                        # Suspend output only, not SSH reads or session heartbeat.
                        offset=None;pending=None
                    else:raise ProtocolError('unknown action')
            if not valid():break
            try:terminals.check_config(s,read_only=True)
            except Exception:
                terminals.close(token);break
            s['last']=time.monotonic()
            if offset is not None and pending is None:
                r=terminals.output(s,offset)
                if r['data'] or r['gap'] or r['closed']:
                    send({'type':'output',**r});pending=r['offset']
                    if r['closed']:break
    except Exception:pass
    finally:
        terminals.release_wire(s)
        handler.close_connection=True
