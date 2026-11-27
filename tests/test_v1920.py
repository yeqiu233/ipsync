import io
import zipfile
import time
from unittest.mock import patch
import pytest
import requests
import share_links as shares
import storage_manager as sm
import main as core
import test_webui


def test_duration():
    assert shares.duration({})==7200
    assert shares.duration({'minutes':17})==1020
    for invalid in [0,True,1.5,43201,'30']:
        with pytest.raises(core.SyncError):shares.duration({'minutes':invalid})


def test_share_http_scope_download_expiration():
    case=test_webui.WebTests();case.setUp()
    data={'folder/inside.txt':b'<script>bad</script>','folder/sub/one.txt':b'one','secret.txt':b'secret'}
    dirs={'folder','folder/sub'}
    def entry(p):
        if p not in data and p not in dirs:return None
        return {'path':p,'name':p.rsplit('/',1)[-1],'directory':p in dirs,'size':len(data.get(p,b''))}
    def children(_,p):return [entry(q) for q in sorted(set(data)|dirs) if q.rpartition('/')[0]==p]
    try:
        with patch.object(sm,'saved',return_value={}),patch.object(sm,'ManagedStorage') as storage,patch.object(sm,'find_entry',side_effect=lambda _,p:entry(p)),patch.object(sm,'children',side_effect=children):
            storage.return_value.__enter__.return_value.read.side_effect=lambda p:(data[p],'version')
            endpoint='/api/storage/share'; obj={'action':'create','service':'webdav','path':'folder','directory':True,'minutes':5}
            assert requests.post(case.url+endpoint,json=obj,headers=case.headers,timeout=5).status_code==401
            r=case.post(endpoint,obj);assert r.ok,r.text
            cap=r.json();url=case.url+cap['url'];assert 295<cap['expires']-time.time()<=300
            assert 'inside.txt' in requests.get(url,timeout=5).text
            r=requests.get(url,params={'path':'inside.txt'},timeout=5);assert '&lt;script&gt;bad' in r.text and '<script>bad' not in r.text
            r=requests.get(url,params={'path':'inside.txt','download':'1'},timeout=5);assert r.content==data['folder/inside.txt'] and 'attachment' in r.headers['Content-Disposition']
            for path in ['../secret.txt','sub/../../secret.txt','/secret.txt']:
                assert requests.get(url,params={'path':path,'download':'1'},timeout=5).status_code==400
            r=requests.get(url,params={'download':'1'},timeout=5);assert r.ok,r.text
            with zipfile.ZipFile(io.BytesIO(r.content)) as z:assert z.read('folder/sub/one.txt')==b'one' and 'secret.txt' not in z.namelist()
            assert case.post(endpoint,{'action':'list'}).json()['entries'][0]['token']==cap['token']
            assert case.post(endpoint,{'action':'revoke','token':cap['token']}).ok
            assert requests.get(url,timeout=5).status_code==404
            r=case.post(endpoint,dict(obj,path='secret.txt',directory=False,minutes=1));assert r.ok,r.text
            url=case.url+r.json()['url']
            assert requests.get(url,params={'path':'folder/inside.txt'},timeout=5).status_code==400
            with patch('share_links.time.time',return_value=time.time()+61):assert requests.get(url,timeout=5).status_code==404
    finally:case.doCleanups()


def test_custom_media_duration():
    case=test_webui.WebTests();case.setUp()
    try:
        with patch.object(sm,'saved',return_value={}):
            obj={'action':'create','service':'webdav','path':'movie.mp4','minutes':45}
            assert case.post('/api/storage/media-link',obj).json()['expires_in']==2700
            assert case.post('/api/storage/media-link',dict(obj,minutes=-1)).status_code==400
    finally:case.doCleanups()
