"""Read-only MS-SRVS share enumeration on the already authenticated SMB2/3 pipe.

Only NetrShareEnum (level 1) is implemented. Bind and decode NDR32 with bounded
response sizes and pages; no anonymous login, SMB1, external RPC port or DFS.
Reference: MS-SRVS §3.1.4.8 and DCE/RPC connection-oriented PDU format.
"""
import struct
import time
import uuid

import main as core

MAX_SHARES=2048
MAX_STUB=1024*1024
FRAGMENT=4280
SRVS=uuid.UUID('4b324fc8-1670-01d3-1278-5a47bf6ee188').bytes_le+struct.pack('<HH',3,0)
NDR=uuid.UUID('8a885d04-1ceb-11c9-9fe8-08002b104860').bytes_le+struct.pack('<I',2)


def error(message='响应无效或不完整，请填写具体共享名称'):
    raise core.SyncError('SMB 共享列表'+message)


def pdu(kind,call,body):
    return struct.pack('<BBBB4sHHI',5,0,kind,3,b'\x10\0\0\0',16+len(body),0,call)+body


def bind_request():
    body=struct.pack('<HHIB3xHBB',FRAGMENT,FRAGMENT,0,1,0,1,0)+SRVS+NDR
    return pdu(11,1,body)


def enum_request(call,host,resume):
    name=('\\\\'+host+'\0').encode('utf-16-le')
    count=len(name)//2
    stub=struct.pack('<IIII',0x20000,count,0,count)+name
    stub+=b'\0'*((-len(stub))%4)
    # Level, discriminant, unique container pointer, EntriesRead, NULL buffer,
    # preferred size, unique resume pointer, resume value.
    stub+=struct.pack('<8I',1,1,0x20004,0,0,65536,0x20008,resume)
    return pdu(0,call,struct.pack('<IHH',len(stub),0,15)+stub)


def checked_bind(body):
    if len(body)<12:error()
    size=struct.unpack_from('<H',body,8)[0]
    offset=(10+size+3)&~3
    if len(body)!=offset+28 or body[offset]!=1:error('绑定未被接受，请填写具体共享名称')
    result,reason=struct.unpack_from('<HH',body,offset+4)
    if result!=0 or body[offset+8:offset+28]!=NDR:error('绑定未被接受，请填写具体共享名称')


class Reader:
    def __init__(self,data):self.data=data;self.pos=0
    def take(self,n):
        if not 0<=n<=len(self.data)-self.pos:error()
        start=self.pos;self.pos+=n
        return self.data[start:self.pos]
    def u32(self):return struct.unpack('<I',self.take(4))[0]
    def text(self):
        maximum,offset,count=struct.unpack('<III',self.take(12))
        if offset or not 1<=count<=maximum<=65536:error()
        raw=self.take(count*2);self.take((-self.pos)%4)
        if raw[-2:]!=b'\0\0':error()
        try:s=raw[:-2].decode('utf-16-le')
        except UnicodeError:error()
        if '\0' in s:error()
        return s


def parse_response(stub):
    r=Reader(stub)
    if (r.u32(),r.u32())!=(1,1):error()
    container=r.u32();rows=[]
    if container:
        count,buffer=r.u32(),r.u32()
        if count>MAX_SHARES or count and not buffer:error('超过安全上限，请填写具体共享名称')
        if buffer:
            if r.u32()!=count:error()
            descriptors=[(r.u32(),r.u32(),r.u32()) for _ in range(count)]
            for name,kind,comment in descriptors:
                if not name:error()
                name=r.text()
                if comment:r.text() # comment isn't displayed or retained
                rows.append((name,kind))
    total=r.u32();resume=r.u32()
    resume=r.u32() if resume else 0
    status=r.u32()
    if r.pos!=len(stub):error()
    if status not in (0,234):error('被服务端拒绝（RPC '+str(status)+'），请填写具体共享名称')
    if total>MAX_SHARES:error('超过安全上限，请填写具体共享名称')
    if status==234 and (not resume or not rows):error()
    return rows,resume,status


class Pipe:
    def __init__(self,pipe,timeout):
        self.fd=pipe.fd;self.conn=self.fd.connection;self.timeout=timeout;self.pending=bytearray()
        self.sid=self.fd.tree_connect.session.session_id;self.tid=self.fd.tree_connect.tree_connect_id
        self.deadline=time.monotonic()+timeout
    def exchange(self,message,cls):
        request=self.conn.send(message,sid=self.sid,tid=self.tid)
        remaining=self.deadline-time.monotonic()
        if remaining<=0:error('读取超时，请填写具体共享名称')
        response=self.conn.receive(request,timeout=max(1,remaining),resolve_symlinks=False)
        body=cls();body.unpack(response['data'].get_value());return body
    def write(self,data):
        from smbprotocol.open import SMB2WriteResponse
        message,_=self.fd.write(data,offset=0,send=False)
        if self.exchange(message,SMB2WriteResponse)['count'].get_value()!=len(data):error()
    def read(self):
        from smbprotocol.open import SMB2ReadResponse
        message,_=self.fd.read(0,min(65536,self.conn.max_read_size),send=False)
        raw=self.exchange(message,SMB2ReadResponse)['buffer'].get_value()
        if not raw:error()
        self.pending.extend(raw)
        if len(self.pending)>MAX_STUB:error()
    def fragment(self,call):
        while len(self.pending)<16:self.read()
        major,minor,kind,flags,rep,size,auth,actual=struct.unpack_from('<BBBB4sHHI',self.pending)
        if (major,minor,rep,auth,actual)!=(5,0,b'\x10\0\0\0',0,call) or not 16<=size<=65535:error()
        while len(self.pending)<size:self.read()
        body=bytes(self.pending[16:size]);del self.pending[:size]
        return kind,flags,body
    def response(self,call):
        result=bytearray();first=True
        for _ in range(MAX_STUB//24):
            kind,flags,body=self.fragment(call)
            if kind!=2 or bool(flags&1)!=first or len(body)<8:error('请求未被接受，请填写具体共享名称')
            allocation,context,cancel,reserved=struct.unpack_from('<IHBB',body)
            if context!=0 or allocation>MAX_STUB:error()
            result.extend(body[8:])
            if len(result)>MAX_STUB:error()
            if flags&2:return bytes(result)
            first=False
        error()


def list_shares(client,host,kw,timeout):
    from smbprotocol.open import CreateOptions
    # One connection/account, only the standard named pipe on this exact host.
    with client.open_file('\\\\'+host+'\\IPC$\\srvsvc',mode='r+b',buffering=0,file_type='pipe',
                          create_options=CreateOptions.FILE_OPEN_REPARSE_POINT,**kw) as pipe:
        if pipe.fd.tree_connect.is_dfs_share:error('禁止 DFS 转发')
        rpc=Pipe(pipe,timeout)
        rpc.write(bind_request())
        kind,flags,body=rpc.fragment(1)
        if kind!=12 or flags&3!=3:error('绑定未被接受，请填写具体共享名称')
        checked_bind(body)
        rows=[];resume=0;seen=set()
        for call in range(2,34):
            rpc.write(enum_request(call,host,resume))
            part,resume,status=parse_response(rpc.response(call))
            rows.extend(part)
            if len(rows)>MAX_SHARES:error('超过安全上限，请填写具体共享名称')
            if status==0:return rows
            if resume in seen:error()
            seen.add(resume)
        error('分页超过安全上限，请填写具体共享名称')
