"""Generate multi-resolution Windows and PNG brand assets with Python stdlib."""
import struct, zlib, math
from pathlib import Path

ROOT=Path(__file__).resolve().parent
SIZES=(16,24,32,48,64,128,256)
def png(n):
    # Supersampled vector-style cloud, sync arrows and server on rounded blue tile.
    def segment(x,y,a,b):
        dx,dy=b[0]-a[0],b[1]-a[1]
        t=max(0,min(1,((x-a[0])*dx+(y-a[1])*dy)/(dx*dx+dy*dy)))
        return math.hypot(x-a[0]-t*dx,y-a[1]-t*dy)
    cloud=[(18,40),(13,40),(9,37),(8,31),(10,26),(15,23),(20,23),(22,17),(27,13),(34,12),(40,15),(44,21),(49,22),(54,26),(56,32),(54,37),(50,40),(46,40)]
    arrows=[[(23,28),(27,24),(33,23),(39,26)],[(35,21),(40,26),(34,29)],[(41,33),(37,37),(31,38),(25,35)],[(29,40),(24,35),(30,32)]]
    server=[(20,44),(44,44),(44,52),(20,52),(20,44)]
    def color(x,y):
        if math.hypot(max(0,abs(x-32)-18),max(0,abs(y-32)-18))>13:return (0,0,0,0)
        if any(segment(x,y,a,b)<1.9 for a,b in zip(cloud,cloud[1:])):return (255,255,255,255)
        for i,pts in enumerate(arrows):
            if any(segment(x,y,a,b)<1.8 for a,b in zip(pts,pts[1:])):return (177,245,128,255) if i<2 else (216,249,255,255)
        if any(segment(x,y,a,b)<1.5 for a,b in zip(server,server[1:])):return (255,255,255,255)
        if 24<x<30 and 47<y<49:return (255,255,255,255)
        if math.hypot(x-39,y-48)<1.7:return (177,245,128,255)
        t=(x+y)/128
        return (int(24-14*t),int(135-61*t),int(221-57*t),255)
    rows=[]
    for j in range(n):
        row=bytearray([0])
        for i in range(n):
            samples=[color((i+(a+.5)/2)*64/n,(j+(b+.5)/2)*64/n) for a in range(2) for b in range(2)]
            alpha=sum(c[3] for c in samples)
            row.extend([round(sum(c[k]*c[3] for c in samples)/alpha) if alpha else 0 for k in range(3)]+[round(alpha/4)])
        rows.append(bytes(row))
    def chunk(tag,data):
        return struct.pack('>I',len(data))+tag+data+struct.pack('>I',zlib.crc32(tag+data)&0xffffffff)
    return b'\x89PNG\r\n\x1a\n'+chunk(b'IHDR',struct.pack('>IIBBBBB',n,n,8,6,0,0,0))+chunk(b'IDAT',zlib.compress(b''.join(rows),9))+chunk(b'IEND',b'')
def main():
    assets=ROOT/'icons'
    assets.mkdir(exist_ok=True)
    images=[png(n) for n in SIZES]
    for n,data in zip(SIZES,images):(assets/f'ipsync-{n}.png').write_bytes(data)
    offset=6+16*len(images)
    entries=[]
    for n,data in zip(SIZES,images):
        entries.append(struct.pack('<BBBBHHII',n%256,n%256,0,0,1,32,len(data),offset))
        offset+=len(data)
    (ROOT/'IPSync.ico').write_bytes(struct.pack('<HHH',0,1,len(images))+b''.join(entries)+b''.join(images))
if __name__=='__main__':main()
