import base64
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import netdisk as nd
import netdisk_renewal as renewal
import netdisk_auth
from netdisk_storage import revision
from storage_locks import StorageLocks
from test_netdisk import Response


class RenewalTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.console=SimpleNamespace(data=Path(self.tmp.name),lock=threading.RLock(),file_write_lock=StorageLocks(),stop=threading.Event())
        self.manager=renewal.Manager(self.console)

    def account(self,provider,login=False):
        cfg=nd.validate({'provider':provider,'credential':'__pus=old-cookie; __puus=old-session'}, {},
            login_credentials={'login_username':'fixture-user','login_password':'fixture-password'} if login else None)
        cfg['workspace_revision']='a'*32
        ident=('%020d' % (len(nd.records(self.console))+1))
        rows=nd.records(self.console);rows[ident]=cfg;nd.persist(self.console,rows)
        return ident,cfg

    def test_day_schedule_restart_disable_migration(self):
        with patch.object(renewal.time,'time',return_value=1000):
            state=self.manager.status()
            self.assertEqual(state['hours'],12)
            self.assertEqual(state['next_at'],1000+12*3600)
            self.manager.handle({'action':'renewal_save','enabled':True,'hours':24})
        with patch.object(renewal.time,'time',return_value=2000):
            restarted=renewal.Manager(self.console)
            self.assertEqual(restarted.status()['next_at'],1000+24*3600)
            state=restarted.handle({'action':'renewal_save','enabled':False,'hours':24})
            self.assertIsNone(state['next_at'])
            with patch.object(restarted,'check_one') as check:
                restarted.tick();check.assert_not_called()
            self.assertEqual(nd.migration_export(self.console,False)['renewal'],{'enabled':False,'hours':24})
            self.assertEqual(nd.migration_prepare(self.console,{'entries':{}},False),({},0))
            with self.assertRaises(nd.core.SyncError):restarted.handle({'action':'renewal_save','enabled':True,'hours':0})

    def test_due_cycle_rotates_cookie_and_preserves_binding(self):
        ident,old=self.account('quark')
        with patch.object(renewal.time,'time',return_value=1000):
            self.manager.status()
        def request(client,method,url,**kw):
            return Response({'status':200,'code':0,'data':{'list':[]}},cookies={'__pus':'new-cookie'})
        with patch.object(renewal.time,'time',return_value=1000+12*3600),patch.object(nd.requests.Session,'request',autospec=True,side_effect=request) as req:
            self.manager.tick()
            self.manager.tick()
            self.assertEqual(req.call_count,1)
        cfg=nd.saved(self.console,ident)
        self.assertIn('__pus=new-cookie',cfg['credential'])
        self.assertEqual(revision(cfg),revision(old))
        self.assertEqual(self.manager.status()['entries'][ident]['state'],'renewed')
        self.assertNotIn('new-cookie',json.dumps(self.manager.status()))

    def test_tianyi_relogin_only_expired_and_saved(self):
        ident,cfg=self.account('tianyi',True)
        def check(c):raise nd.AuthExpired('expired')
        with patch.object(nd.Client,'connection_status',autospec=True,side_effect=check),patch.object(renewal,'tianyi_login',return_value={**cfg,'credential':'session=new-cookie'}) as login:
            self.manager.check_one(ident,cfg)
            login.assert_called_once()
        self.assertEqual(nd.saved(self.console,ident)['credential'],'session=new-cookie')
        self.assertEqual(revision(nd.saved(self.console,ident)),revision(cfg))
        current=nd.saved(self.console,ident)
        with patch.object(nd.Client,'connection_status',side_effect=nd.core.SyncError('network')),patch.object(renewal,'tianyi_login') as login:
            self.manager.check_one(ident,current);login.assert_not_called()
        with patch.object(nd.Client,'connection_status',side_effect=nd.AuthExpired('expired')),patch.object(renewal,'tianyi_login',side_effect=netdisk_auth.LoginRejected('challenge')) as login:
            self.manager.check_one(ident,current)
            self.manager.check_one(ident,current)
            self.assertEqual(login.call_count,1)
        self.assertEqual(self.manager.status()['entries'][ident]['state'],'reauth')
        self.assertEqual(nd.saved(self.console,ident),current)
        self.assertNotIn('fixture-password',json.dumps(self.manager.state))
        no_login,c=self.account('tianyi',False)
        with patch.object(nd.Client,'connection_status',side_effect=nd.AuthExpired('expired')),patch.object(renewal,'tianyi_login') as login:
            self.manager.check_one(no_login,c);login.assert_not_called()
        self.assertEqual(self.manager.status()['entries'][no_login]['state'],'reauth')

    def test_token_rotation_saved_even_when_post_refresh_read_fails(self):
        ident='f'*20
        cfg=nd.validate({'provider':'115','refresh_token':'old-refresh'},{})
        cfg.update(credential='old-access',workspace_revision='b'*32)
        nd.persist(self.console,{ident:cfg})
        def failed(c):
            c.cfg.update(credential='new-access',refresh_token='new-refresh')
            raise nd.core.SyncError('read error')
        with patch.object(nd.Client,'connection_status',autospec=True,side_effect=failed):
            self.manager.check_one(ident,cfg)
        self.assertEqual(nd.saved(self.console,ident)['refresh_token'],'new-refresh')
        self.assertEqual(revision(nd.saved(self.console,ident)),revision(cfg))

    def test_provider_session_failure_and_untrusted_cookie(self):
        for provider,body in [('tianyi',{'errorCode':'InvalidSessionKey'}),('quark',{'status':401,'code':1})]:
            _,cfg=self.account(provider)
            with nd.Client(cfg) as client,patch.object(client.session,'request',return_value=Response(body,cookies={'__pus':'rejected'})):
                with self.assertRaises(nd.AuthExpired):client.connection_status()
                self.assertEqual(client.cfg['credential'],cfg['credential'])

    def test_server_side_password_ciphertext_and_verified_cookie(self):
        from cryptography.hazmat.primitives.asymmetric import rsa,padding
        from cryptography.hazmat.primitives import serialization
        key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
        public=base64.b64encode(key.public_key().public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)).decode()
        _,cfg=self.account('tianyi',True)
        def start(f):f.password_key=public;f.state='password'
        def submit(f,obj):
            for field,name in [('username_cipher','login_username'),('password_cipher','login_password')]:
                self.assertEqual(key.decrypt(bytes.fromhex(obj[field]),padding.PKCS1v15()).decode(),cfg[name])
            f.credential='verified-session=fixture';f.state='ready'
        with patch.object(netdisk_auth.Flow,'start_password',autospec=True,side_effect=start),patch.object(netdisk_auth.Flow,'submit_password',autospec=True,side_effect=submit):
            result=renewal.tianyi_login(cfg,lambda:False)
        self.assertEqual(result['credential'],'verified-session=fixture')


if __name__=='__main__':unittest.main()
