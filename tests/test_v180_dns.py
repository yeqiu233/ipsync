import io
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch, Mock
import openpyxl
import yaml
import main as core
import dns_sync as dns
import webui

ROOT=Path(__file__).resolve().parents[1]
ZONE='a'*32
ACCOUNT='b'*32
TODAY=date(2026,11,26)

def task(**kw):
    return dict({'name':'DNS sample','enabled':True,'zone_id':ZONE,'record_name':'ip.example.com','record_type':'A','filter_mode':'whitelist','countries':'美国，德国','count':3,'days':2,'source_kind':'local','source':'summary.xlsx','date_column':'A','ip_column':'B','country_column':'J','upload_mode':'conservative','sheet':0,'start_row':2,'linked_task':'IP测速结果'},**kw)

def wb():
    w=openpyxl.Workbook();s=w.active;s.append(['日期','IP']+['']*7+['国家'])
    for day,ip,country in [('2026/11/24','1.1.1.1','美国'),('2026/11/25','8.8.8.8','德国'),(datetime(2026,11,26),'9.9.9.9','美国'),('2026-11-26','8.8.8.8','美国'),('2026/11/23','4.4.4.4','德国'),('2026/11/27','5.5.5.5','德国'),('2026/11/26','6.6.6.6','新加坡'),('2026/11/26','2001:db8::1','美国'),('wrong','7.7.7.7','美国')]:
        s.append([day,ip]+[None]*7+[country])
    b=io.BytesIO();w.save(b);w.close();return b.getvalue()

def record(ip,i=1,proxied=False,kind='A'):
    return {'id':f'{i:032x}','name':'ip.example.com','type':kind,'content':ip,'proxied':proxied,'ttl':1}

def config(t=None):
    c=core.load_config(ROOT/'config.yaml',allow_no_tasks=True)
    c['cloudflare']={'account_id':ACCOUNT,'token':'test_token','zones':[{'id':ZONE,'name':'example.com'}]}
    c['dns_tasks']=[t or task()];return c

class DnsTests(unittest.TestCase):
    def test_window_and_order(self):
        result=dns.select_ips(wb(),task(),TODAY)
        self.assertEqual(result['ips'],['9.9.9.9','8.8.8.8','1.1.1.1']);self.assertEqual(result['from'],'2026-11-24');self.assertEqual(result['bad_dates'],1)
    def test_blacklist(self):
        self.assertEqual(dns.select_ips(wb(),task(filter_mode='blacklist',countries='德国,美国'),TODAY)['ips'],['6.6.6.6'])
    def test_ipv6(self):
        self.assertEqual(dns.select_ips(wb(),task(record_type='AAAA'),TODAY)['ips'],['2001:db8::1'])
    def test_zero_days_and_cap(self):
        self.assertEqual(dns.select_ips(wb(),task(days=0,count=1),TODAY)['ips'],['9.9.9.9'])
    def test_conservative(self):
        old=[record('9.9.9.9',1),record('5.5.5.5',2),record('9.9.9.9',3)]
        plan=dns.plan(task(),old,['9.9.9.9','8.8.8.8'])
        self.assertEqual(plan['deletes'],[{'id':old[1]['id']},{'id':old[2]['id']}]);self.assertEqual([r['content'] for r in plan['posts']],['8.8.8.8']);self.assertNotIn('patches',plan)
    def test_full(self):
        old=[record('9.9.9.9',1,True)]
        plan=dns.plan(task(upload_mode='full'),old,['9.9.9.9','8.8.8.8'])
        self.assertEqual(len(plan['deletes']),1);self.assertEqual(len(plan['posts']),2);self.assertTrue(all(r['proxied'] for r in plan['posts']))
    def test_empty_protection(self):
        with self.assertRaises(core.SyncError):dns.plan(task(),[record('9.9.9.9')],[])
    def test_mixed_proxy(self):
        old=[record('9.9.9.9',1,True),record('8.8.8.8',2)]
        with self.assertRaises(core.SyncError):dns.plan(task(),old,['9.9.9.9'])
        self.assertEqual(dns.plan(task(proxy_mode='off'),old,['9.9.9.9'])['patches'][0]['proxied'],False)
    def test_group(self):
        out=dns.group_records([record('9.9.9.9',1,True),record('8.8.8.8',2),record('2001:db8::1',3,False,'AAAA')]);self.assertEqual(out[0]['count'],2);self.assertEqual(out[0]['proxy_count'],1);self.assertNotIn('content',out[0]);self.assertEqual(len(out),2)
    def test_invalid_configuration(self):
        dns.validate(config())
        for t in [task(record_name='other.org'),task(count=0),task(source='../bad.xlsx'),task(filter_mode='whitelist',countries=''),task(linked_task='missing'),task(ip_column='A')]:
            with self.subTest(t=t):
                with self.assertRaises(core.SyncError):dns.validate(config(t))
    def test_duplicate_target(self):
        c=config();c['dns_tasks'].append(task(name='other'))
        with self.assertRaises(core.SyncError):dns.validate(c)
    def test_account_check(self):
        with dns.Cloudflare(config()['cloudflare']) as cf:
            cf.request=Mock(return_value={'result':{'account':{'id':'c'*32},'name':'example.com','status':'active'}})
            with self.assertRaises(core.SyncError):cf.check_zone(ZONE,'example.com')
    def test_batch_cap(self):
        with dns.Cloudflare(config()['cloudflare']) as cf:
            cf.request=Mock()
            with self.assertRaises(core.SyncError):cf.batch(ZONE,{'deletes':[{}]*201})
            cf.request.assert_not_called()
    def test_preview_and_write(self):
        c=config(task(count=1));t=c['dns_tasks'][0]
        selected={'ips':['9.9.9.9'],'read_rows':1,'eligible':1,'bad_dates':0,'from':'2026-11-24','to':'2026-11-26'}
        with tempfile.TemporaryDirectory() as d,patch('dns_sync.select_ips',return_value=selected),patch('dns_sync.Cloudflare') as constructor:
            p=Path(d)/'local-tables';p.mkdir();(p/'summary.xlsx').write_bytes(wb());cf=constructor.return_value.__enter__.return_value
            cf.records.return_value=[record('8.8.8.8')]
            r=dns.execute(t,c,d,preview=True);self.assertEqual(r['added'],1);cf.batch.assert_not_called()
            cf.records.side_effect=[[record('8.8.8.8')],[record('9.9.9.9')]]
            r=dns.execute(t,c,d);self.assertEqual(r['total'],1);cf.batch.assert_called_once()
    def test_empty_reads_cf_without_writing(self):
        with patch('dns_sync.read_source',return_value=wb()),patch('dns_sync.Cloudflare') as factory:
            cf=factory.return_value.__enter__.return_value
            cf.records.return_value=[record('9.9.9.9')]
            t=task(countries='NO COUNTRY')
            r=dns.execute(t,config(t),'.')
            self.assertEqual(r['state'],'no_records')
            self.assertEqual((r['old_count'],r['total'],r['added'],r['removed']),(1,1,0,0))
            cf.records.assert_called_once_with(ZONE,t['record_name'],'A')
            cf.batch.assert_not_called()
    def test_credentials_redaction_and_import(self):
        with tempfile.TemporaryDirectory() as d:
            console=webui.Console(ROOT/'config.yaml',d);before=console.config();draft=before['config'];draft['cloudflare']['zones']=[{'id':ZONE,'name':'example.com'}];draft['dns_tasks']=[task()]
            after=console.save({'config':draft,'revision':before['revision'],'credentials':{'cloudflare':{'account_id':ACCOUNT,'token':'cf-token'}}})
            self.assertNotIn('cf-token',str(after));self.assertNotIn(ACCOUNT,str(after))
            self.assertEqual(console.credentials({'revision':after['revision']})['credentials']['cloudflare']['token'],'cf-token')
            self.assertNotIn('cf-token',str(console.import_config({'config':after['config']})))
    def test_preview_disabled_and_manual_requires_enabled(self):
        with tempfile.TemporaryDirectory() as d:
            console=webui.Console(ROOT/'config.yaml',d);c=config(task(enabled=False));console.managed.write_text(yaml.safe_dump(c))
            with patch('dns_sync.execute',return_value={'ips':[]}) as run:
                console.dns_preview({'name':'DNS sample'});self.assertTrue(run.call_args.kwargs['preview'])
            with self.assertRaises(core.SyncError):console.trigger_dns({'name':'DNS sample','confirm':True})
    def test_status_failure_isolated(self):
        with tempfile.TemporaryDirectory() as d:
            console=webui.Console(ROOT/'config.yaml',d)
            with patch('dns_sync.execute',side_effect=core.SyncError('模拟 DNS 故障')):
                console.execute_dns(task(),config())
            self.assertEqual(console.snapshot()['dns_tasks']['DNS sample']['state'],'error');self.assertTrue(console.dns_state_path.exists())
            self.assertIsNone(console.snapshot()['error'])

    def test_linked_worker_and_failure_isolation(self):
        with tempfile.TemporaryDirectory() as d:
            c=config(task(upload_mode='full'));console=webui.Console(ROOT/'config.yaml',d)
            with patch('main.load_config',return_value=c),patch('main.WebDAV',return_value=Mock()),patch('main.GitHub',return_value=Mock()),patch('main.run_task',return_value='synced'),patch.object(console,'task_stats',return_value={}),patch('dns_sync.execute',side_effect=core.SyncError('CF 不可达')) as run,patch.object(console.wake,'wait',side_effect=lambda _:console.stop.set()):
                console.worker()
            self.assertTrue(run.call_args.kwargs['force']);self.assertEqual(console.snapshot()['tasks']['IP测速结果']['state'],'synced');self.assertEqual(console.snapshot()['dns_tasks']['DNS sample']['state'],'error')

if __name__=='__main__':unittest.main()
