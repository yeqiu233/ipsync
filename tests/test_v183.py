import unittest, tempfile, json, os
from pathlib import Path
from unittest.mock import patch, Mock
import yaml
import main as core
import dns_sync as dns
import profiles
import webui

ZONE='a'*32
RID='b'*32

class V183(unittest.TestCase):
    def base(self):
        return {'webdav':{'url':'https://default.invalid'},'github':{'owner':'a','repo':'b','branch':'main'},'tasks':[], 'profiles':{'webdav':{'d2':{'url':'https://other.invalid'}},'github':{'g2':{'owner':'c','repo':'d','branch':'main'}},'cloudflare':{'c2':{'zones':[{'id':ZONE,'name':'example.com'}]}}}}
    def test_profile_routing_and_key(self):
        cfg=self.base();task={'name':'test','source':'ip.csv','target':'ip.txt'}
        self.assertEqual(core.task_key(task,cfg),core.task_key(dict(task,webdav_profile='default',github_profile='default'),cfg))
        custom=dict(task,webdav_profile='d2',github_profile='g2')
        self.assertEqual(profiles.scoped(cfg,custom)['github']['repo'],'d')
        self.assertNotEqual(core.task_key(task,cfg),core.task_key(custom,cfg))
        with self.assertRaises(core.SyncError): profiles.scoped(cfg,dict(task,webdav_profile='missing'))
    def test_profile_credentials(self):
        cfg=self.base();cfg['profiles']['github']['g2']['token']='other-token'
        self.assertNotIn('token',webui.public_config(cfg)['profiles']['github']['g2'])
        merged=webui.with_credentials(webui.public_config(cfg),cfg,{'webdav:d2':{'username':'other','password':'pass'}})
        self.assertEqual(merged['profiles']['github']['g2']['token'],'other-token')
        self.assertEqual(merged['profiles']['webdav']['d2']['password'],'pass')
        self.assertNotIn('password',webui.public_config(merged)['profiles']['webdav']['d2'])
    def test_profile_distinct_destinations(self):
        cfg=self.base();cfg['tasks']=[{'name':'one','source':'ip.csv','target':'ip.txt'},{'name':'two','source':'ip.csv','target':'ip.txt','github_profile':'g2'}]
        with tempfile.NamedTemporaryFile(suffix='.yaml') as f:
            f.write(yaml.safe_dump(cfg).encode());f.flush();self.assertEqual(len(core.load_config(f.name)['tasks']),2)
        cfg['tasks'][1]['github_profile']='default'
        with tempfile.NamedTemporaryFile(suffix='.yaml') as f:
            f.write(yaml.safe_dump(cfg).encode());f.flush()
            with self.assertRaises(core.SyncError): core.load_config(f.name)
    def test_manual_create_and_add_proxy(self):
        g={'name':'a.example.com','type':'A'}
        self.assertEqual(dns.manual_plan(g,[],'create_group',content='1.1.1.1',proxied=True)['posts'][0]['ttl'],1)
        rows=[{'id':RID,'name':g['name'],'type':'A','content':'1.1.1.1','proxied':False}];g['snapshot']=dns.record_snapshot(rows)
        self.assertEqual(dns.manual_plan(g,rows,'add_record',content='2.2.2.2',proxied=False)['posts'][0]['content'],'2.2.2.2')
        self.assertEqual(dns.manual_plan(g,rows,'record_proxy',record_id=RID,proxied=True)['patches'][0]['proxied'],True)
        with self.assertRaises(core.SyncError): dns.manual_plan(g,rows,'add_record',content='1.1.1.1',proxied=False)
        with self.assertRaises(core.SyncError): dns.manual_plan(g,rows,'create_group',content='2.2.2.2',proxied=False)
        with self.assertRaises(core.SyncError): dns.manual_plan(dict(g,snapshot='bad'),rows,'record_proxy',record_id=RID,proxied=True)
    def test_columns_and_country_all(self):
        raw='日期,IP,国家\n2026/11/26,1.1.1.1,美国\n2026/11/26,2.2.2.2,日本\n'.encode()
        t={'source':'data.csv','country_column':'C','ip_column':'B','date_column':'A','filter_mode':'whitelist','countries':'日本','all_countries':True,'record_type':'A','days':0,'count':5}
        result=dns.inspect_columns(raw,t);self.assertEqual(result['headers'],['日期','IP','国家']);self.assertEqual(set(result['countries']),{'美国','日本'})
        from datetime import date
        self.assertEqual(dns.select_ips(raw,t,date(2026,11,26))['ips'],['1.1.1.1','2.2.2.2'])
    def test_dns_profile_validation(self):
        cfg=self.base();task={'name':'test','enabled':True,'cloudflare_profile':'c2','zone_id':ZONE,'record_name':'a.example.com','record_type':'A','filter_mode':'whitelist','all_countries':True,'count':5,'days':2,'source_kind':'local','source':'a.xlsx','country_column':'J','ip_column':'B','date_column':'A','upload_mode':'conservative','delay_seconds':30}
        cfg['dns_tasks']=[task];dns.validate(cfg)
        task['delay_seconds']=-1
        with self.assertRaises(core.SyncError):dns.validate(cfg)
    def test_profile_saved_credentials_api(self):
        cfg=self.base();cfg['profiles']['cloudflare']['c2'].update(account_id='a'*32,token='other-token')
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'config.yaml';p.write_text(yaml.safe_dump(cfg));c=webui.Console(p,d)
            s=c.dns_settings({'profile_id':'c2','settings':webui.public_config(cfg)['profiles']['cloudflare']['c2']})
            self.assertEqual(s['token'],'other-token')
            self.assertEqual(c.credentials({'revision':c.config()['revision']})['credentials']['cloudflare:c2']['token'],'other-token')

    def test_delay_worker(self):
        from test_v180_dns import config,task
        c=config(task(delay_seconds=3)); ticks=[0.0]; executed=[]; delays=[]
        with tempfile.TemporaryDirectory() as d:
            console=webui.Console(Path(__file__).resolve().parents[1]/'config.yaml',d)
            def wait(seconds):
                delays.append(seconds);ticks[0]+=seconds
                if len(delays)>=2:console.stop.set()
            def dns_run(t,cfg,force=False):executed.append(ticks[0])
            with patch('main.load_config',return_value=c),patch('main.WebDAV',return_value=Mock()),patch('main.GitHub',return_value=Mock()),patch('main.run_task',return_value='synced'),patch.object(console,'task_stats',return_value={}),patch.object(console,'execute_dns',side_effect=dns_run),patch.object(console.wake,'wait',side_effect=wait),patch('webui.time.monotonic',side_effect=lambda:ticks[0]):
                console.worker()
            self.assertEqual(executed,[3.0]);self.assertEqual(delays[0],3.0)

if __name__=='__main__':unittest.main()
