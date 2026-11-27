import copy
import tempfile
from pathlib import Path
from unittest.mock import patch
import unittest
import yaml
import dns_ip_groups as groups
import dns_sync as dns
import main as core
import threading

A='a'*32; B='b'*32; Z1='1'*32; Z2='2'*32; Z3='3'*32
OLD='192.0.2.10'; NEW='192.0.2.20'

def rec(n,name,content=OLD,**kw):
    return dict({'id':f'{n:032x}','name':name,'type':'A','content':content,'ttl':300,'proxied':False,'comment':'old','tags':['team:test']},**kw)

class Fake:
    def __init__(self,settings): self.account=settings['account_id']
    def __enter__(self): return self
    def __exit__(self,*a): pass
    def zones(self): return copy.deepcopy(self.catalog[self.account])
    def records(self,zid):
        if zid in self.read_fail: raise core.SyncError('read failed')
        return copy.deepcopy(self.rows[zid])
    def batch(self,zid,body):
        self.writes.append((zid,copy.deepcopy(body)))
        if zid in self.fail: raise core.SyncError('write failed')
        for p in body['patches']: next(r for r in self.rows[zid] if r['id']==p['id']).update(p)

class IPGroups(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.data=Path(self.temp.name); self.config=self.data/'config.yaml'
        self.config.write_text(yaml.safe_dump({'cloudflare':{'account_id':A,'token':'abc'},'profiles':{'cloudflare':{'second':{'account_id':B,'token':'def','label':'副账号'},'alias':{'account_id':A,'token':'abc'}}}}))
        self.lock=threading.RLock();self.dns_write_lock=threading.RLock()
        Fake.catalog={A:[{'id':Z1,'name':'example.com','status':'active'},{'id':Z2,'name':'example.net','status':'active'}],B:[{'id':Z3,'name':'example.org','status':'active'}]}
        Fake.rows={Z1:[rec(1,'a.example.com'),rec(2,'a.example.com','192.0.2.99'),rec(3,'*.example.com',proxied=True,ttl=1)],Z2:[rec(4,'b.example.net')],Z3:[rec(5,'c.example.org'),rec(6,'v6.example.org','2001:db8::1',type='AAAA')]}
        Fake.writes=[];Fake.fail=set();Fake.read_fail=set()
        m=patch.object(dns,'Cloudflare',Fake);m.start();self.addCleanup(m.stop)
    def path(self):return self.config
    def call(self,action,**kw):return groups.handle(self,{'action':action,**kw})
    def search(self,**kw):return self.call('search',ip=kw.get('ip',OLD),scopes=kw.get('scopes',[{'profile_id':'default','zone_id':Z1},{'profile_id':'default','zone_id':Z2},{'profile_id':'second','zone_id':Z3}]))
    def create(self):return self.call('create',name='VPS',ip=OLD,rows=self.search()['rows'])
    def args(self,d):return {'group_id':d['group']['id'],'revision':d['group']['revision']}
    def change(self,d,**kw):return self.call('change',**self.args(d),rows=kw.pop('rows',d['rows']),confirm=True,**kw)
    def test_search_create_cross_account_and_replace(self):
        self.assertEqual(len(self.call('list')['profiles']),3)
        self.assertEqual(len(self.call('zones',profile_id='default')['zones']),2)
        d=self.create(); self.assertEqual(len(d['rows']),4);self.assertEqual(len(Fake.writes),0)
        self.assertEqual(len(self.call('list')['groups']),1)
        res=self.change(d,new_ip=NEW,comment='new'); self.assertTrue(all(r['ok'] for r in res['results']));self.assertEqual(res['group']['source_ip'],NEW)
        self.assertEqual(Fake.rows[Z1][1]['content'],'192.0.2.99');self.assertEqual(Fake.rows[Z1][0]['ttl'],300);self.assertTrue(Fake.rows[Z1][2]['proxied']);self.assertEqual(Fake.rows[Z1][0]['tags'],['team:test']);self.assertEqual(Fake.rows[Z3][1]['content'],'2001:db8::1')
        self.assertEqual(len(Fake.writes),3);self.assertNotIn('"abc"',(self.data/'dns-ip-groups.json').read_text());self.assertNotIn('"token"',(self.data/'dns-ip-groups.json').read_text())
    def test_stale_and_duplicate_preflight(self):
        d=self.create();Fake.rows[Z3][0]['comment']='external'
        with self.assertRaises(core.SyncError):self.change(d,new_ip=NEW)
        d=self.call('refresh',group_id=d['group']['id'])
        with self.assertRaises(core.SyncError):self.change(d,new_ip='192.0.2.99')
        self.assertEqual(Fake.writes,[])
    def test_partial_result_and_single_comment(self):
        d=self.create(); Fake.fail.add(Z3);res=self.change(d,new_ip=NEW)
        self.assertEqual(sum(r['ok'] for r in res['results']),3); self.assertEqual(res['group']['source_ip'],OLD)
        Fake.fail.clear();r=next(r for r in res['rows'] if r['zone_id']==Z3)
        final=self.change(res,rows=[r],comment='');self.assertTrue(final['results'][0]['ok']); self.assertEqual(Fake.rows[Z3][0]['comment'],'');self.assertEqual(Fake.rows[Z3][0]['content'],OLD)
    def test_missing_and_unbind(self):
        d=self.create();Fake.rows[Z1].pop(0);r=self.call('refresh',group_id=d['group']['id']);self.assertEqual(sum(bool(x.get('error')) for x in r['rows']),1)
        with self.assertRaises(core.SyncError):self.change(d,new_ip=NEW)
        self.call('unbind',**self.args(r),rows=[x for x in r['rows'] if x.get('error')]);self.assertEqual(self.call('list')['groups'][0]['count'],3);self.assertEqual(Fake.writes,[])
    def test_alias_and_ownership(self):
        r=self.search(scopes=[{'profile_id':'default','zone_id':Z1},{'profile_id':'alias','zone_id':Z1},{'profile_id':'default','zone_id':Z3}]);self.assertEqual(len(r['rows']),2);self.assertEqual(len(r['errors']),1)
        d=self.create();c=yaml.safe_load(self.config.read_text());c['cloudflare']['account_id']=B;self.config.write_text(yaml.safe_dump(c));res=self.call('refresh',group_id=d['group']['id']);self.assertEqual(sum(bool(x.get('error')) for x in res['rows']),3)
    def test_append_rename_delete_and_family(self):
        r=self.search()['rows'];d=self.call('create',name='VPS',ip=OLD,rows=r[:1]);d=self.call('append',**self.args(d),ip=OLD,rows=r[1:]);self.assertEqual(d['group']['count'],4)
        with self.assertRaises(core.SyncError):self.change(d,new_ip='2001:db8::2')
        with self.assertRaises(core.SyncError):self.call('create',name='duplicate',ip=OLD,rows=r[:1])
        n=self.call('rename',**self.args(d),name='renamed');self.call('delete',**self.args(n));self.assertEqual(self.call('list')['groups'],[]);self.assertEqual(Fake.writes,[])
