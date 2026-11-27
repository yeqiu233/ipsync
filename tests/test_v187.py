import unittest
import tempfile
from pathlib import Path
from datetime import datetime, timedelta
from unittest.mock import Mock, patch
import yaml
import main as core
import dns_sync as dns
import webui
from test_v180_dns import config, task, record, ZONE, ROOT

class V187(unittest.TestCase):
    def test_filter_union_and_dedup(self):
        rows=[record('1.1.1.1',1),record('8.8.8.8',2)]
        cf=Mock();cf.records.return_value=rows
        f=dns.record_filter({'mode':'selected','keywords':['IP','example','ip'],'names':['ip.example.com.']})
        self.assertEqual(f['keywords'],['ip','example']);self.assertEqual(dns.filtered_records(cf,ZONE,f),rows)
        cf.records.assert_called_once_with(ZONE)
    def test_all_and_empty_safe(self):
        cf=Mock();cf.records.return_value=[]
        dns.filtered_records(cf,ZONE,dns.record_filter({'mode':'all','keywords':['ip']}));cf.records.assert_called_once_with(ZONE)
        cf.reset_mock()
        with self.assertRaises(core.SyncError):dns.filtered_records(cf,ZONE,dns.record_filter({'mode':'selected'}))
        cf.records.assert_not_called()
    def test_validation_and_persistence(self):
        c=config();c['cloudflare']['record_filter']={'mode':'selected','keywords':['ip'],'names':['ip.example.com']}
        dns.validate(c)
        self.assertEqual(webui.public_config(c)['cloudflare']['record_filter'],c['cloudflare']['record_filter'])
        for value in ({'mode':'bad'},{'keywords':['']},{'names':[123]},{'keywords':['a']*51}):
            with self.assertRaises(core.SyncError):dns.record_filter(value)
    def test_endpoint_scope_and_legacy(self):
        c=config();rows=[record('1.1.1.1',1),record('8.8.8.8',2)]
        with tempfile.TemporaryDirectory() as d:
            console=webui.Console(ROOT/'config.yaml',d);console.managed.write_text(yaml.safe_dump(c))
            obj={'settings':webui.public_config(c)['cloudflare']}
            with patch('dns_sync.Cloudflare.zones',return_value=[{'id':ZONE,'name':'example.com','status':'active'}]),patch('dns_sync.Cloudflare.records',return_value=rows) as read:
                r=console.dns_discover({**obj,'record_filter':{'mode':'selected','keywords':['ip'],'names':['ip.example.com']}},True)
                self.assertEqual(r['records'][0]['count'],2);read.assert_called_once_with(ZONE)
                read.reset_mock();console.dns_discover({**obj,'keyword':'ip'},True);read.assert_called_once_with(ZONE)
                read.reset_mock();console.dns_discover(obj,True);read.assert_called_once_with(ZONE)
    def test_deadline_and_delay(self):
        c=config(task(delay_seconds=15));c['tasks'][0]['monitor']={'interval':1200};schedule=core.TaskSchedule();schedule.refresh(c,0);name=c['tasks'][0]['name'];schedule.finish(name,0)
        with tempfile.TemporaryDirectory() as d:
            console=webui.Console(ROOT/'config.yaml',d);t=c['dns_tasks'][0];n=t['name'];wall=datetime(2026,11,26,19,0).astimezone()
            with patch('webui.time.monotonic',return_value=100),patch('webui.datetime') as dt:
                dt.now.return_value=wall
                console.dns_schedule_status([t],schedule,{})
                s=console.dns_status[n];self.assertEqual(s['poll_interval'],1200);self.assertEqual(s['schedule_kind'],'estimated');self.assertEqual(datetime.fromisoformat(s['next_run']),wall+timedelta(seconds=1115))
                console.dns_schedule_status([t],schedule,{n:(110,False,None)})
                self.assertEqual(s['schedule_kind'],'delayed');self.assertEqual(datetime.fromisoformat(s['next_run']),wall+timedelta(seconds=10))
                console.dns_schedule_status([t],schedule,{},running_link=name);self.assertIsNone(s['next_run']);self.assertEqual(s['schedule_kind'],'linked_running')
                console.dns_schedule_status([t],schedule,{},[n]);self.assertEqual(s['schedule_kind'],'queued');self.assertEqual(datetime.fromisoformat(s['next_run']),wall)
                console.dns_schedule_status([{**t,'linked_task':''}],schedule,{});self.assertIsNone(s['next_run']);self.assertEqual(s['schedule_kind'],'manual')
