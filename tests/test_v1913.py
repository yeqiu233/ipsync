import json
from types import SimpleNamespace
from unittest.mock import Mock, patch
import pytest
import requests
import editor_bridge as eb
from main import SyncError
from test_webui import WebTests


def response(status=200,chunks=(b'true',)):
    r=Mock(status_code=status);r.__enter__=Mock(return_value=r);r.__exit__=Mock(return_value=False);r.iter_content.return_value=iter(chunks);return r


def test_current_url_does_not_save(tmp_path):
    b=eb.Bridge(SimpleNamespace(data=tmp_path));b.configure({'office_url':'https://old.example','sync_url':'https://sync.example','secret':'x'*16});b.sessions['keep']={};old=b.settings_path.read_bytes()
    with patch.object(eb.requests,'get',return_value=response(chunks=(b'tr',b'ue\n'))) as get:
        r=b.handle({'action':'test_office','office_url':' https://new.example:4443 '});assert r['ok'] and r['http_status']==200 and r['endpoint']=='https://new.example:4443/healthcheck';get.assert_called_once_with(r['endpoint'],timeout=(5,10),allow_redirects=False,stream=True)
    assert b.settings_path.read_bytes()==old and 'keep' in b.sessions
    with patch.object(eb.requests,'get',return_value=response()) as get:
        assert b.handle({'action':'test_office'})['ok'];assert get.call_args.args[0]=='https://old.example/healthcheck'

@pytest.mark.parametrize('error,word',[(requests.exceptions.SSLError(),'证书'),(requests.exceptions.Timeout(),'超时'),(requests.exceptions.ConnectionError(),'DNS'),(requests.exceptions.RequestException(),'请求失败')])
def test_errors(tmp_path,error,word):
    b=eb.Bridge(SimpleNamespace(data=tmp_path))
    with patch.object(eb.requests,'get',side_effect=error):
        r=b.handle({'action':'test_office','office_url':'https://office.example'});assert not r['ok'] and word in r['message']

@pytest.mark.parametrize('code,chunks,word',[(302,(), '跳转'),(403,(), 'HTTP 403'),(502,(), 'HTTP 502'),(200,(b'<html>',), '未返回 true'),(200,(b'x'*129,), '响应异常')])
def test_http_errors(tmp_path,code,chunks,word):
    b=eb.Bridge(SimpleNamespace(data=tmp_path))
    with patch.object(eb.requests,'get',return_value=response(code,chunks)):
        r=b.handle({'action':'test_office','office_url':'https://office.example'});assert not r['ok'] and word in r['message']

def test_empty_invalid_url(tmp_path):
    b=eb.Bridge(SimpleNamespace(data=tmp_path))
    with patch.object(eb.requests,'get') as get:
        for value in ('','https://office.example/path',None):
            with pytest.raises(SyncError):b.handle({'action':'test_office','office_url':value})
        get.assert_not_called()

def test_http_api():
    case=WebTests();case.setUp()
    try:
        with patch.object(eb,'requests',SimpleNamespace(get=Mock(return_value=response()),exceptions=requests.exceptions)):
            r=case.post('/api/editors',{'action':'test_office','office_url':'https://office.example:4443'});assert r.ok and r.json()['ok'],r.text
            assert not case.post('/api/editors',{'action':'settings'}).json()['office_enabled']
    finally:case.doCleanups()
