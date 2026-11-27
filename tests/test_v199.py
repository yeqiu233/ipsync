import requests
from unittest.mock import patch
import test_webui
from test_v198 import dav_server
import storage_manager as sm


def test_scoped_media_link_lifecycle():
    case=test_webui.WebTests();case.setUp()
    try:
        with dav_server({'movie.mp4':b'0123456789','secret.txt':b'private'}) as (cfg,seen),patch.object(sm,'saved',return_value=cfg):
            obj={'action':'create','service':'webdav','path':'movie.mp4'}
            endpoint=case.url+'/api/storage/media-link'
            assert requests.post(endpoint,json=obj,headers=case.headers,timeout=5).status_code==401
            assert case.post('/api/storage/media-link',dict(obj,path='secret.txt')).status_code==400
            assert case.post('/api/storage/media-link',dict(obj,path='../movie.mp4')).status_code==400
            r=case.post('/api/storage/media-link',obj);assert r.ok,r.text
            cap=r.json();url=case.url+cap['path'];assert cap['expires_in']==7200
            head=requests.head(url,timeout=5);assert head.status_code==200 and head.headers['Content-Length']=='10' and not head.content
            part=requests.get(url,headers={'Range':'bytes=2-4'},timeout=5);assert part.status_code==206 and part.content==b'234'
            assert part.headers['X-Accel-Buffering']=='no'
            assert requests.get(url+'?path=secret.txt',timeout=5).status_code==404
            assert requests.get(url+'x',timeout=5).status_code==404
            assert case.post('/api/storage/media-link',{'action':'revoke','token':cap['token']}).ok
            assert requests.get(url,timeout=5).status_code==404
            assert all(p=='movie.mp4' for p,_ in seen)
    finally:case.doCleanups()


def test_media_link_expiry():
    case=test_webui.WebTests();case.setUp()
    try:
        with patch.object(sm,'saved',return_value={}),patch('webui.time.monotonic',return_value=100):
            cap=case.post('/api/storage/media-link',{'action':'create','service':'webdav','path':'movie.mp4'}).json()
        with patch('webui.time.monotonic',return_value=7301):
            assert requests.get(case.url+cap['path'],timeout=5).status_code==404
    finally:case.doCleanups()
