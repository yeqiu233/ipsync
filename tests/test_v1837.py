import test_v1836 as base
from test_v1836 import Fake,A,B,Z1,Z2,Z3,OLD,NEW,rec
import main as core

class IPGroups37(base.IPGroups):
    def test_auto_search_all_accounts(self):
        result=self.call('search',ip=OLD,profile_ids=['default','second','alias'])
        self.assertEqual(len(result['rows']),4)
        self.assertEqual(result['zone_count'],5)
        self.assertFalse(result['errors'])
        d=self.call('create',name='first',ip=OLD,rows=result['rows'][:1])
        result=self.call('search',ip=OLD,profile_ids=['default','second'])
        self.assertEqual(len(result['rows']),3);self.assertEqual(result['skipped'],1)
        Fake.read_fail.add(Z3)
        self.assertEqual(len(self.call('search',ip=OLD,profile_ids=['default','second'])['errors']),1)
        with self.assertRaises(core.SyncError):self.call('search',ip=OLD,profile_ids=['bad'])
        self.assertFalse(Fake.writes)
    def test_order_persistence_and_stale(self):
        r=self.search()['rows'];a=self.call('create',name='B',ip=OLD,rows=r[:1]);b=self.call('create',name='A',ip=OLD,rows=r[1:])
        ids=[a['group']['id'],b['group']['id']]
        result=self.call('reorder',previous=ids,order=ids[::-1]);self.assertEqual([g['id'] for g in result['groups']],ids[::-1]);self.assertEqual([g['id'] for g in self.call('list')['groups']],ids[::-1]);self.assertEqual(result['groups'][0]['revision'],b['group']['revision'])
        with self.assertRaises(core.SyncError):self.call('reorder',previous=ids,order=ids)
        with self.assertRaises(core.SyncError):self.call('reorder',previous=ids[::-1],order=[ids[0],ids[0]])
        self.assertFalse(Fake.writes)
    def test_proxy_only_and_clear(self):
        d=self.create();r=next(r for r in d['rows'] if r['id']==Fake.rows[Z1][0]['id']);res=self.change(d,rows=[r],proxied=True)
        self.assertTrue(res['results'][0]['ok']);self.assertEqual(Fake.rows[Z1][0]['ttl'],1);self.assertTrue(Fake.rows[Z1][0]['proxied']);self.assertEqual(Fake.rows[Z1][0]['comment'],'old');self.assertEqual(Fake.rows[Z1][0]['content'],OLD);self.assertFalse(Fake.rows[Z1][1]['proxied']);self.assertEqual(Fake.rows[Z1][0]['tags'],['team:test'])
        r=next(x for x in res['rows'] if x['id']==r['id']);res=self.change(res,rows=[r],proxied=False,comment='');self.assertTrue(res['results'][0]['ok']);self.assertFalse(Fake.rows[Z1][0]['proxied']);self.assertEqual(Fake.rows[Z1][0]['comment'],'');self.assertEqual(Fake.rows[Z1][0]['ttl'],1)
        with self.assertRaises(core.SyncError):self.change(res,proxied='false')
    def test_proxy_not_supported_preflight(self):
        Fake.rows[Z3][0]['proxiable']=False;d=self.create()
        with self.assertRaises(core.SyncError):self.change(d,proxied=True)
        self.assertFalse(Fake.writes)
