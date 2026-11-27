import tempfile
import unittest
from unittest.mock import Mock, patch
import yaml
import main as core
import dns_sync as dns
import webui
from test_v180_dns import ROOT, ZONE, record, config

class DnsCommentTests(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(record('1.1.1.1',1),comment='韩国节点',tags=['owner:team']),dict(record('8.8.8.8',2,True),comment='日本节点')]
        self.group={'zone_id':ZONE,**dns.display_groups(self.rows)[0]}
        self.cf=Mock();self.cf.records.return_value=[]

    def draft(self):
        return {'zone_id':ZONE,'name':self.group['name'],'type':'A','records':[{k:r[k] for k in ('id','content','ttl','proxied','comment')} for r in self.rows]}

    def test_group_summary(self):
        self.assertEqual(self.group['comments'],sorted(['韩国节点','日本节点']))
        self.assertEqual(self.group['proxy_count'],1)
        self.assertEqual(self.group['ttl_values'],[1]);self.assertEqual(self.group['values'],['1.1.1.1','8.8.8.8'])
        self.assertTrue(self.group['proxiable'])
        self.assertFalse(dns.display_groups([dict(self.rows[0],proxiable=False)])[0]['proxiable'])
        self.assertIn('',dns.display_groups([self.rows[0],record('9.9.9.9',3)])[0]['comments'])

    def test_manual_comment_create_add_clear_and_validate(self):
        rid=self.rows[0]['id']
        for action,rows in [('create_group',[]),('add_record',self.rows)]:
            self.assertEqual(dns.manual_plan(self.group,rows,action,content='9.9.9.9',proxied=False,comment='新增')['posts'][0]['comment'],'新增')
        self.assertEqual(dns.manual_plan(self.group,self.rows,'edit_comment',record_id=rid,comment=''),{'patches':[{'id':rid,'comment':''}]})
        self.assertEqual(dns.manual_plan(self.group,self.rows,'edit_comment',record_id=rid,comment='韩国节点'),{})
        for value in (None,42,'x'*501):
            with self.assertRaises(core.SyncError):dns.manual_plan(self.group,self.rows,'edit_comment',record_id=rid,comment=value)
        with self.assertRaises(core.SyncError):dns.manual_plan(dict(self.group,snapshot='stale'),self.rows,'edit_comment',record_id=rid,comment='x')

    def test_group_only_comment_and_proxy_patch(self):
        draft=self.draft();self.assertEqual(dns.edit_group_plan(self.cf,ZONE,'example.com',self.group,self.rows,draft),{})
        draft['records'][0].update(comment='改注释',proxied=True,ttl=300);draft['records'][1]['comment']=''
        self.assertEqual(dns.edit_group_plan(self.cf,ZONE,'example.com',self.group,self.rows,draft),{'patches':[{'id':self.rows[0]['id'],'proxied':True,'comment':'改注释'},{'id':self.rows[1]['id'],'comment':''}]})

    def test_group_recreate_preserves_explicit_comment_and_metadata(self):
        draft=self.draft();draft['type']='AAAA';draft['records'][0].update(content='2001:db8::1',comment='');draft['records'][1]['content']='2001:db8::2'
        out=dns.edit_group_plan(self.cf,ZONE,'example.com',self.group,self.rows,draft)
        self.assertEqual(out['posts'][0]['comment'],'');self.assertEqual(out['posts'][0]['tags'],['owner:team']);self.assertEqual(out['posts'][1]['comment'],'日本节点')

    def test_console_details_and_write(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=config();console=webui.Console(ROOT/'config.yaml',tmp);console.managed.write_text(yaml.safe_dump(c))
            obj={'settings':webui.public_config(c)['cloudflare'],'group':self.group,'groups':[self.group],'action':'edit_comment','record_id':self.rows[0]['id'],'comment':'更新','confirm':True}
            with patch('dns_sync.Cloudflare.zones',return_value=[{'id':ZONE,'name':'example.com','status':'active'}]),patch('dns_sync.Cloudflare.records',return_value=self.rows),patch('dns_sync.Cloudflare.batch') as batch:
                self.assertEqual(console.dns_record_details(obj)['records'][0]['comment'],'韩国节点')
                result=console.dns_record_change(obj);self.assertTrue(result['results'][0]['ok']);batch.assert_called_once_with(ZONE,{'patches':[{'id':self.rows[0]['id'],'comment':'更新'}]})
