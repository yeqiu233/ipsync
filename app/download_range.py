"""Single byte-range downloads; no multipart responses or unsafe range guessing."""
import re

def select_range(size,header):
    if header is None:return None
    if not isinstance(header,str) or len(header)>100:raise ValueError('invalid range')
    match=re.fullmatch(r'bytes=(\d*)-(\d*)',header.strip())
    if not match or not size:raise ValueError('invalid range')
    a,b=match.groups()
    if not a:
        if not b or int(b)<=0:raise ValueError('invalid range')
        return max(0,size-int(b)),size-1
    start=int(a);end=min(size-1,int(b)) if b else size-1
    if start>=size or end<start:raise ValueError('invalid range')
    return start,end
