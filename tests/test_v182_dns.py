import tempfile
import unittest
from unittest.mock import Mock, patch
import yaml
import main as core
import dns_sync as dns
import webui
from test_v180_dns import config, ROOT, ZONE, record

class DnsManagementTests(unittest.TestCase):
    def setUp(self):
        self.rows=[record('1.1.1.1',1),record('8.8.8.8',2)]
        self.group={'zone_id':ZONE,**dns.display_groups(self.rows)[0]}

    def test_filter_uses_unfiltered_inventory_and_locally_checked(self):
        with dns.Cloudflare(config()['cloudflare']) as cf:
            cf.pages=Mock(return_value=self.rows+[dict(record('9.9.9.9',3),name='other.example.com')])
            self.assertEqual(cf.records(ZONE,keyword='IP.'),self.rows)
            cf.pages.assert_called_once_with('/zones/'+ZONE+'/dns_records',{})

    def test_snapshot_order_and_stale_protection(self):
        self.assertEqual(dns.record_snapshot(self.rows),dns.record_snapshot(self.rows[::-1]))
        with self.assertRaises(core.SyncError):dns.manual_plan(self.group,self.rows[:1],'delete_groups')

    def test_edit_validates_ip_type_and_duplicate(self):
        self.assertEqual(dns.manual_plan(self.group,self.rows,'edit_ip',self.rows[0]['id'],'9.9.9.9'),{'patches':[{'id':self.rows[0]['id'],'content':'9.9.9.9'}]})
        for value in ('bad','2001:db8::1','8.8.8.8'):
            with self.assertRaises(core.SyncError):dns.manual_plan(self.group,self.rows,'edit_ip',self.rows[0]['id'],value)

    def test_delete_and_proxy_are_group_scoped(self):
        self.assertEqual(dns.manual_plan(self.group,self.rows,'delete_groups'),{'deletes':[{'id':r['id']} for r in self.rows]})
        self.assertEqual(dns.manual_plan(self.group,self.rows,'delete_record',self.rows[0]['id']),{'deletes':[{'id':self.rows[0]['id']}]})
        self.assertEqual(len(dns.manual_plan(self.group,self.rows,'proxy_on')['patches']),2)

    def test_console_details_and_confirmed_change(self):
        with tempfile.TemporaryDirectory() as d:
            console=webui.Console(ROOT/'config.yaml',d);c=config();console.managed.write_text(yaml.safe_dump(c))
            obj={'settings':webui.public_config(c)['cloudflare'],'groups':[self.group],'group':self.group,'action':'delete_groups'}
            with patch('dns_sync.Cloudflare.zones',return_value=[{'id':ZONE,'name':'example.com','status':'active'}]),patch('dns_sync.Cloudflare.records',return_value=self.rows),patch('dns_sync.Cloudflare.batch') as batch:
                self.assertEqual(len(console.dns_record_details(obj)['records']),2)
                with self.assertRaises(core.SyncError):console.dns_record_change(obj)
                batch.assert_not_called()
                result=console.dns_record_change({**obj,'confirm':True})
                batch.assert_called_once_with(ZONE,{'deletes':[{'id':r['id']} for r in self.rows]})
                self.assertTrue(result['results'][0]['ok'])

    def test_no_write_on_stale_or_other_zone(self):
        with tempfile.TemporaryDirectory() as d:
            console=webui.Console(ROOT/'config.yaml',d);c=config();console.managed.write_text(yaml.safe_dump(c))
            obj={'settings':webui.public_config(c)['cloudflare'],'action':'delete_groups','confirm':True}
            with patch('dns_sync.Cloudflare.zones',return_value=[{'id':ZONE,'name':'example.com','status':'active'}]),patch('dns_sync.Cloudflare.records',return_value=self.rows),patch('dns_sync.Cloudflare.batch') as batch:
                for group in (dict(self.group,snapshot='bad'),dict(self.group,name='other.invalid')):
                    with self.assertRaises(core.SyncError):console.dns_record_change({**obj,'groups':[group]})
                batch.assert_not_called()
