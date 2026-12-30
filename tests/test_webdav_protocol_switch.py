"""Existing storage groups can switch between HTTP DAV and NAS protocols."""
import copy
import pytest
import yaml
import test_webui
from test_nas_protocols import call, ftp_server, make_config
import server_storage as ss

@pytest.fixture
def case():
    c=test_webui.WebTests();c.setUp()
    try:yield c
    finally:
        ss.clear_manual_pool(c.console,close=True)
        c.doCleanups()

def test_linked_http_switch_to_smb_ftp_and_back(case,tmp_path):
    cfg=case.get('/api/config').json()
    original=copy.deepcopy(cfg['config']['webdav'])
    root=tmp_path/'nas';root.mkdir();(root/'sample.txt').write_bytes(b'hello')
    # No need to delete or re-create the existing HTTP profile.
    data={**make_config('smb',445),'label':'旧连接组','webdav_profile':'default'}
    saved=call(case,'/api/server-connections',{'action':'save','config':data})
    ident=saved['id']
    assert case.get('/api/config').json()['config']['webdav']==original
    listed=call(case,'/api/storage/files',{'action':'connections'})
    assert not any(x['id']=='default' for x in listed['webdav'])
    assert sum(x['id']==ident for x in listed['server'])==1
    assert case.post('/api/server-connections',{'action':'save','config':data}).status_code==400
    with ftp_server(root) as port:
        result=call(case,'/api/server-connections',{'action':'save','id':ident,'config':{'protocol':'ftp','port':port}})
        assert result['id']==ident
        entry=ss.saved(case.data,ident)
        assert entry['protocol']=='ftp' and entry['share']=='' and entry['webdav_profile']=='default'
        assert call(case,'/api/server-connections',{'action':'test','id':ident})['count']==1
        ep={'service':'server','profile_id':ident}
        assert call(case,'/api/storage/files',{'action':'list',**ep,'path':''})['entries'][0]['name']=='sample.txt'
        ss.clear_manual_pool(case.console,close=True)
    # The existing HTTP credentials must not be silently lost on switch.
    config=dict(label='旧连接组',url='http://127.0.0.1:5005',username='test-user',password='test-secret',timeout=30,verify_ssl=True,max_download_gb=0)
    r=call(case,'/api/server-connections',{'action':'to_webdav','id':ident,'revision':cfg['revision'],'config':config})
    assert r['profile_id']=='default'
    assert ident not in ss.profiles(case.data)
    assert case.get('/api/config').json()['config']['webdav']['url']==config['url']
    listed=call(case,'/api/storage/files',{'action':'connections'})
    assert any(x['id']=='default' and x['label']=='旧连接组' for x in listed['webdav'])

def test_standalone_ftp_to_http_and_back(case):
    ident=call(case,'/api/server-connections',{'action':'save','config':make_config('ftp',21)})['id']
    cfg=case.get('/api/config').json()
    c=dict(label='NAS FTP',url='http://127.0.0.1:5005',username='test-user',password='test-secret',timeout=30,verify_ssl=False,max_download_gb=5)
    r=call(case,'/api/server-connections',{'action':'to_webdav','id':ident,'revision':cfg['revision'],'config':c})
    profile=r['profile_id'];assert profile=='p'+ident
    cfg=case.get('/api/config').json()
    assert cfg['config']['profiles']['webdav'][profile]['url']==c['url']
    other=call(case,'/api/server-connections',{'action':'save','config':{**make_config('smb',445),'webdav_profile':profile}})
    assert other['id']==ident
    assert any(x['id']==ident for x in call(case,'/api/storage/files',{'action':'connections'})['server'])
