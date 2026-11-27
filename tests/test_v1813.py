import unittest, tempfile, yaml
from unittest.mock import Mock, patch
import main as core
import dns_sync as dns
import webui
from test_v180_dns import config, record, ZONE, ROOT

class V1813(unittest.TestCase):
    def groups(self):
        return {'mode':'selected','groups':[
            {'label':'电信','enabled':True,'keywords':['ZDX'],'names':['ip.example.com']},
            {'label':'联通','enabled':False,'keywords':['zlt'],'names':['lt.example.com']},
            {'label':'共用','enabled':True,'keywords':['zdx','test'],'names':['IP.example.com.']}]}
    def test_union_enabled_and_dedup(self):
        f=dns.record_filter(self.groups());self.assertEqual(f,{'mode':'selected','keywords':['zdx','test'],'names':['ip.example.com']})
        cf=Mock();rows=[record('1.1.1.1',1)];cf.records.return_value=rows
        self.assertEqual(dns.filtered_records(cf,ZONE,f),rows);cf.records.assert_called_once_with(ZONE)
    def test_all_ignores_groups_and_none_does_not_expand(self):
        f=self.groups();f['mode']='all';cf=Mock();cf.records.return_value=[]
        dns.filtered_records(cf,ZONE,dns.record_filter(f));cf.records.assert_called_once_with(ZONE)
        cf.reset_mock();f['mode']='selected';[g.update(enabled=False) for g in f['groups']]
        with self.assertRaises(core.SyncError):dns.filtered_records(cf,ZONE,dns.record_filter(f))
        cf.records.assert_not_called()
    def test_invalid_groups(self):
        for groups in ([{'label':'x','enabled':'false'}],[{'label':'x'},{'label':' X '}],[{'label':''}],[{'label':'x','names':['bad name']}],[{'label':str(i)} for i in range(21)]):
            with self.subTest(groups=groups),self.assertRaises(core.SyncError):dns.record_filter({'mode':'selected','groups':groups})
    def test_persistence_and_per_profile(self):
        c=config();c['cloudflare']['record_filter']=self.groups();c['profiles']={'cloudflare':{'second':{'label':'备用','zones':[],'record_filter':{'mode':'selected','groups':[{'label':'second','enabled':True,'names':['other.example.com']}]}}}}
        dns.validate(c);self.assertEqual(webui.public_config(c)['cloudflare']['record_filter'],self.groups())
        import profiles
        profiles.validate(c);self.assertEqual(dns.record_filter(c['profiles']['cloudflare']['second']['record_filter'])['names'],['other.example.com'])
    def test_endpoint(self):
        c=config();c['cloudflare']['record_filter']=self.groups()
        with tempfile.TemporaryDirectory() as d:
            console=webui.Console(ROOT/'config.yaml',d);console.managed.write_text(yaml.safe_dump(c))
            with patch('dns_sync.Cloudflare.zones',return_value=[{'id':ZONE,'name':'example.com','status':'active'}]),patch('dns_sync.Cloudflare.records',return_value=[record('1.1.1.1',1)]) as read:
                r=console.dns_discover({'settings':webui.public_config(c)['cloudflare'],'record_filter':self.groups()},True)
                self.assertEqual(r['records'][0]['count'],1);read.assert_called_once_with(ZONE)
                self.assertFalse(any('zlt' in str(call) for call in read.call_args_list))
