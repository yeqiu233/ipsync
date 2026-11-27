import copy
from unittest.mock import patch
from test_v1836 import IPGroups, Fake,Z1,Z3,OLD,NEW
import main as core

def fake_post(cf,zid,body):
    if 'posts' not in body:
        for p in body['patches']: next(r for r in Fake.rows[zid] if r['id']==p['id']).update(p)
        Fake.writes.append((zid,copy.deepcopy(body)));return
    Fake.writes.append((zid,copy.deepcopy(body)))
    if zid in Fake.fail: raise core.SyncError('write failed')
    row=dict(body['posts'][0],id='9'*32,proxiable=True)
    Fake.rows[zid].append(row)
    return {'result':{'posts':[copy.deepcopy(row)]}}

class IPGroups40(IPGroups):
    def add(self,d,**kw):
        return self.call('add_record',**self.args(d),**dict({'profile_id':'second','zone_id':Z3,'zone':'example.org','name':'new.example.org','type':'A','content':OLD,'proxied':False,'ttl':300,'comment':'new','confirm':True},**kw))
    def test_create_cross_account_and_bind(self):
        d=self.call('create',name='VPS',ip=OLD,rows=self.search()['rows'][:1]);n=d['group']['count']
        with patch.object(Fake,'batch',fake_post):
            result=self.add(d,proxied=True,content=NEW)
            self.assertEqual(result['group']['count'],n+1);self.assertEqual(result['created']['content'],NEW);self.assertEqual(result['created']['ttl'],1)
            self.assertEqual(result['created']['profile_id'],'second');self.assertEqual(Fake.writes[-1][0],Z3)
            self.assertEqual(self.call('refresh',group_id=d['group']['id'])['group']['count'],n+1)
            with self.assertRaises(core.SyncError):self.add(result,content=NEW)
            with self.assertRaises(core.SyncError):self.add(d,name='stale.example.org')
        self.assertEqual(len(Fake.writes),1)
    def test_validation_no_writes(self):
        d=self.create()
        for kw in [{'confirm':False},{'profile_id':'default'},{'name':'other.example.net'},{'type':'CNAME'},{'content':'2001:db8::1'},{'name':'c.example.org'},{'ttl':2}]:
            with self.subTest(kw=kw), self.assertRaises(core.SyncError):self.add(d,**kw)
        self.assertFalse(Fake.writes)
    def test_unconfirmed_no_binding(self):
        d=self.create()
        with patch.object(Fake,'batch',lambda cf,zid,body: {'result':{'posts':[]}}):
            with self.assertRaisesRegex(core.SyncError,'无法核实'):self.add(d)
        self.assertEqual(self.call('list')['groups'][0]['count'],d['group']['count'])
        Fake.fail.add(Z3)
        with patch.object(Fake,'batch',fake_post):
            with self.assertRaisesRegex(core.SyncError,'未确认'):self.add(d)
        self.assertEqual(self.call('list')['groups'][0]['count'],d['group']['count'])
    def test_single_ip_only(self):
        d=self.create();r=next(r for r in d['rows'] if r['id']==Fake.rows[Z1][0]['id'])
        result=self.change(d,rows=[r],new_ip=NEW,comment='',proxied=True)
        self.assertTrue(result['results'][0]['ok']);self.assertEqual(Fake.rows[Z1][0]['content'],NEW);self.assertEqual(Fake.rows[Z1][0]['comment'],'');self.assertTrue(Fake.rows[Z1][0]['proxied']);self.assertEqual(Fake.rows[Z1][1]['content'],'192.0.2.99');self.assertEqual(Fake.rows[Z3][0]['content'],OLD)
