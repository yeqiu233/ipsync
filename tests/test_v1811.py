import tempfile
import unittest
from unittest.mock import Mock, patch
import yaml
import main as core
import dns_sync as dns
import webui
from test_v180_dns import ROOT, ZONE, config, record


class GroupEditorTests(unittest.TestCase):
    def setUp(self):
        self.rows = [dict(record('1.1.1.1', 1), comment='keep me', tags=['owner:team']), record('8.8.8.8', 2)]
        self.group = {'zone_id': ZONE, **dns.display_groups(self.rows)[0]}
        self.cf = Mock()
        self.cf.records.return_value = []

    def draft(self, **kw):
        return dict({'zone_id': ZONE, 'name': self.group['name'], 'type': 'A', 'records': [dict(id=r['id'], content=r['content'], ttl=r['ttl'], proxied=r['proxied']) for r in self.rows]}, **kw)

    def plan(self, draft, group=None):
        return dns.edit_group_plan(self.cf, ZONE, 'example.com', group or self.group, self.rows, draft)

    def test_unchanged_has_no_writes(self):
        self.assertEqual(self.plan(self.draft()), {})

    def test_edit_add_remove_and_ttl(self):
        d = self.draft(); d['records'][0].update(content='9.9.9.9', ttl=300); d['records'].pop(); d['records'].append(dict(id=None,content='2.2.2.2',ttl=300,proxied=True))
        p = self.plan(d)
        self.assertEqual(p['deletes'],[{'id': self.rows[1]['id']}])
        self.assertEqual(p['patches'],[{'id': self.rows[0]['id'],'content':'9.9.9.9','ttl':300}])
        self.assertEqual(p['posts'][0]['ttl'],1)
        self.assertTrue(p['posts'][0]['proxied'])

    def test_rename_preserves_record_ids(self):
        p=self.plan(self.draft(name='new.example.com'))
        self.assertEqual(p,{'patches':[{'id':r['id'],'name':'new.example.com'} for r in self.rows]})
        self.cf.records.assert_called_once_with(ZONE,'new.example.com','A')

    def test_type_change_recreates_with_metadata(self):
        d=self.draft(type='AAAA');d['records'][0]['content']='2001:db8::1';d['records'][1]['content']='2001:db8::2'
        p=self.plan(d)
        self.assertEqual(len(p['deletes']),2);self.assertEqual(len(p['posts']),2)
        self.assertEqual(p['posts'][0]['comment'],'keep me');self.assertEqual(p['posts'][0]['tags'],['owner:team'])
        self.assertEqual(p['posts'][0]['type'],'AAAA')

    def test_swap_avoids_transient_duplicates(self):
        d=self.draft();d['records'][0]['content'],d['records'][1]['content']=d['records'][1]['content'],d['records'][0]['content']
        p=self.plan(d);self.assertEqual(len(p['deletes']),2);self.assertEqual(len(p['posts']),2)

    def test_invalid_edits(self):
        drafts=[self.draft(zone_id='b'*32),self.draft(name='foreign.invalid'),self.draft(records=[]),self.draft(type='CNAME')]
        for field,value in [('id','f'*32),('content','8.8.8.8'),('content','invalid'),('ttl',2),('proxied','true')]:
            d=self.draft();d['records'][0][field]=value;drafts.append(d)
        for d in drafts:
            with self.subTest(d=d),self.assertRaises(core.SyncError):self.plan(d)
        with self.assertRaises(core.SyncError):self.plan(self.draft(),dict(self.group,snapshot='stale'))
        self.cf.records.return_value=self.rows
        with self.assertRaises(core.SyncError):self.plan(self.draft(name='new.example.com'))

    def test_console_actual_endpoint_plan_and_snapshot(self):
        with tempfile.TemporaryDirectory() as d:
            c=config();console=webui.Console(ROOT/'config.yaml',d);console.managed.write_text(yaml.safe_dump(c))
            obj={'settings':webui.public_config(c)['cloudflare'],'groups':[self.group],'action':'edit_group','confirm':True,'draft':self.draft()}
            obj['draft']['records'][0]['content']='9.9.9.9'
            with patch('dns_sync.Cloudflare.zones',return_value=[{'id':ZONE,'name':'example.com','status':'active'}]),patch('dns_sync.Cloudflare.records',return_value=self.rows),patch('dns_sync.Cloudflare.batch') as batch:
                with self.assertRaises(core.SyncError):console.dns_record_change({**obj,'confirm':False})
                with self.assertRaises(core.SyncError):console.dns_record_change({**obj,'groups':[dict(self.group,snapshot='bad')]})
                batch.assert_not_called()
                r=console.dns_record_change(obj)
                self.assertTrue(r['results'][0]['ok']);batch.assert_called_once_with(ZONE,{'patches':[{'id':self.rows[0]['id'],'content':'9.9.9.9'}]})
