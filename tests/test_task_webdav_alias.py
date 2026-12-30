"""A WebDAV-category NAS alias is one logical task connection."""
import pytest
import main as core
import profiles
import table_sync as tables
import quality_summary as quality
from test_webdav_protocol_switch import case
from test_nas_protocols import call,ftp_server,smb_server,make_config
import server_storage as ss
from openpyxl import load_workbook
from datetime import date

@pytest.mark.parametrize('linked',[True,False])
@pytest.mark.parametrize('protocol',['ftp','smb'])
def test_nas_alias_task_picker_preview_sync_and_switch(case,tmp_path,linked,protocol):
    root=tmp_path/'nas';root.mkdir();(root/'目录').mkdir()
    csv=b'IP,Country\n8.8.8.8,US\n'
    (root/'目录'/'result.csv').write_bytes(csv)
    with (ftp_server if protocol=='ftp' else smb_server)(root) as port:
        config={**make_config(protocol,port),'label':'NAS任务'}
        if linked:config['webdav_profile']='default'
        ident=call(case,'/api/server-connections',{'action':'save','config':config})['id']
        logical='default' if linked else 'p'+ident
        try:
            public=case.get('/api/config').json()
            assert public['webdav_aliases'][0]['id']==ident
            assert 'password' not in public['webdav_aliases'][0]
            cfg=public['config']
            task=cfg['tasks'][0]
            task.update(name='NAS任务',source='/目录/result.csv',target='test.txt',webdav_profile=logical,output_fields=[],ip_column='A')
            saved=call(case,'/api/config',{'revision':public['revision'],'config':cfg,'credentials':{}})
            req=dict(profile_id=logical,role='source',kind='github',manage=True,path='目录')
            listing=call(case,'/api/files/browse',req)
            assert [x['name'] for x in listing['entries']]==['result.csv']
            result=call(case,'/api/task/test-file',dict(task=task,profile_id=logical,webdav={},credentials={}))
            assert result['samples']
            dns_task=dict(source_kind='webdav',source='/目录/result.csv',webdav_profile=logical,country_column='B',start_row=2,sheet=0)
            result=call(case,'/api/dns/columns',dict(task=dns_task,profile_id=logical,webdav={},credentials={}))
            assert result['countries']==['US']
            loaded=core.load_config(case.console.path(),data_dir=case.data)
            settings=profiles.get(loaded,'webdav',logical)
            assert settings['_server_id']==ident
            dav=core.WebDAV(settings,case.data)
            try:
                assert core.read_task_source(task,dav,case.data)==csv
                assert core.read_task_source({**task,'source':'server://'+ident+'/目录/result.csv'},dav,case.data)==csv
                agg={**task,'sync_type':'webdav_table','target':'/目录/summary.xlsx','create_if_missing':True,'table_mode':'all'}
                labels,rows=tables.extract_batch(csv,agg)
                tables.write(dav,agg,labels,rows,date.today())
                assert (root/'目录'/'summary.xlsx').exists()
                assert '8.8.8.8' in tables.target_ips(dav,agg,case.data)
                # Quality/summary follows the same logical profile.
                entry=quality.source_entry(loaded,agg)
                assert quality.read_target(entry,loaded,case.data)==(root/'目录'/'summary.xlsx').read_bytes()
            finally:dav.session.close()
            # Existing server:// values are migrated on switching back, with no
            # saved remote path or HTTP configuration silently lost.
            draft=saved['config']
            draft['tasks'][0]['source']='server://'+ident+'/目录/result.csv'
            saved=call(case,'/api/config',{'revision':saved['revision'],'config':draft,'credentials':{}})
            switched=call(case,'/api/server-connections',{'action':'to_webdav','id':ident,'revision':saved['revision'],'config':dict(label='NAS任务',url='http://127.0.0.1:5005',username='u',password='p',timeout=30,verify_ssl=True,max_download_gb=5)})
            assert switched['profile_id']==logical
            assert case.get('/api/config').json()['config']['tasks'][0]['source']=='/目录/result.csv'
        finally:ss.clear_manual_pool(case.console,close=True)
