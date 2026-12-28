import base64
import threading
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import terminal_service as term

class TerminalOptionsTests(unittest.TestCase):
    def test_tmux_name_validation(self):
        self.assertIn('exec tmux new-session -A -s ipsync-main',term.tmux_command('main'))
        for value in ('','a;id','a b','$(id)','a/b','x'*33,None,1):
            with self.assertRaises(Exception):term.tmux_command(value)
    def test_session_limits(self):
        for limit in (1,8,12):self.assertEqual(term.terminal_limit(limit),limit)
        for limit in (0,13,True,'8',None):
            with self.assertRaises(Exception):term.terminal_limit(limit)

class TerminalBufferTests(unittest.TestCase):
    def test_replay_and_gap(self):
        service=object.__new__(term.Terminals)
        s={'buffer_lock':threading.Lock(),'buffer':bytearray(b'abcdef'),'end':10,'ended':False}
        r=service.output(s,0)
        self.assertTrue(r['gap'])
        self.assertEqual(r['offset'],10)
        self.assertEqual(base64.b64decode(r['data']),b'abcdef')
        self.assertEqual(service.output(s,0),r)
        self.assertFalse(service.output(s,10)['closed'])
        s['ended']=True
        self.assertTrue(service.output(s,10)['closed'])
    def test_invalid_offset(self):
        service=object.__new__(term.Terminals)
        s={'buffer_lock':threading.Lock(),'buffer':bytearray(),'end':0,'ended':False}
        for offset in (-1,1,True,'0'):
            with self.assertRaises(Exception):service.output(s,offset)
    def test_large_output_chunk(self):
        service=object.__new__(term.Terminals)
        s={'buffer_lock':threading.Lock(),'buffer':bytearray(b'a'*100000),'end':100000,'ended':True}
        r=service.output(s,0)
        self.assertTrue(r['more']);self.assertFalse(r['closed'])
        self.assertEqual(r['offset'],65536)
        self.assertTrue(service.output(s,r['offset'])['closed'])

class WireTests(unittest.TestCase):
    def test_masked_split_frames(self):
        import terminal_wire as wire
        payload=b'hello';mask=b'abcd';packet=b'\x81\x85'+mask+bytes(v^mask[i%4] for i,v in enumerate(payload))
        d=wire.Decoder()
        self.assertEqual(d.feed(packet[:4]),[])
        self.assertEqual(d.feed(packet[4:]),[(1,payload)])
        self.assertEqual(wire.accept_key('dGhlIHNhbXBsZSBub25jZQ=='),'s3pPLMBiTxaQ9kYGzzhZRbK+xOo=')
    def test_reject_unmasked_or_fragmented(self):
        import terminal_wire as wire
        for packet in (b'\x81\x01a',b'\x01\x80abcd',b'\x89\xfe\x00\x7e'):
            with self.assertRaises(wire.ProtocolError):wire.Decoder().feed(packet)
    def test_ticket_owner_and_single_use(self):
        service=object.__new__(term.Terminals)
        service.lock=threading.RLock();service.tickets={};s={'closed':False};service.sessions={'abc':s}
        ticket=service.wire_ticket('owner','abc',s)['ticket']
        with self.assertRaises(Exception):service.consume_ticket('other',ticket)
        self.assertEqual(service.consume_ticket('owner',ticket),('abc',s))
        with self.assertRaises(Exception):service.consume_ticket('owner',ticket)
        service.release_wire(s);self.assertFalse(s['wire'])

class MetricsTests(unittest.TestCase):
    def test_parse_linux_metrics(self):
        from terminal_jobs import parse_metrics
        m=parse_metrics('@@cpu\ncpu 10 0 20 70 0 0 0 0\n@@mem\nMemTotal: 1000 kB\nMemAvailable: 400 kB\n@@load\n0.1 0.2 0.3 1/10 123\n@@uptime\n100.0 20.0\n@@net\neth0: 10 0 0 0 0 0 0 0 20 0 0 0 0 0 0 0\n@@disk\nFilesystem 1024-blocks Used Available Capacity Mounted on\n/dev/x 1000 400 600 40% /mnt/data\n@@system\nLinux test')
        self.assertEqual(m['cpu_total'],100)
        self.assertEqual(m['memory_available'],409600)
        self.assertEqual(m['network']['eth0'],[10,20])
        self.assertEqual(m['disks'][0]['mount'],'/mnt/data')
        processes=parse_metrics('@@processes\n42 12.5 2.0 python\ninvalid\n99 0.1 0.0 sshd')['processes']
        self.assertEqual(processes,[{'pid':42,'cpu':12.5,'memory':2.0,'name':'python'},{'pid':99,'cpu':0.1,'memory':0.0,'name':'sshd'}])

class JobLibraryTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from types import SimpleNamespace
        from terminal_jobs import Jobs
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        console=SimpleNamespace(data=Path(self.tmp.name),stop=threading.Event(),lock=threading.RLock())
        console.stop.set()
        self.jobs=Jobs(console)
    def test_persistent_queue_reopens_only_unstarted_jobs(self):
        import time
        from terminal_jobs import Jobs
        console=self.jobs.console
        principal=['admin-generation-one']
        self.jobs.principal=lambda:principal[0]
        self.jobs.config=lambda ident:{'label':'test','timeout':10,'protocol':'sftp','fingerprint':'p'}
        opts={'hosts':['a'*20],'command':'true','confirm':True,'run_at':time.time()+60,'persistent':True,'persistent_confirm':True}
        queued=self.jobs.enqueue('old',opts,lambda:True)
        running=self.jobs.enqueue('old',opts,lambda:True)
        with self.jobs.db() as db:
            j=__import__('json').loads(db.execute('SELECT payload FROM jobs WHERE id=?',(running['id'],)).fetchone()[0])
            j['state']='running';j['targets'][0]['state']='running';self.jobs.save(db,j)
        self.jobs.revoke('old')
        self.assertFalse(self.jobs.cancel[queued['id']].is_set())
        restarted=Jobs(console,lambda:principal[0])
        self.assertIn(queued['id'],restarted.detached)
        self.assertEqual(restarted.handle('new',{'action':'batch_detail','id':queued['id']},lambda:True)['state'],'queued')
        self.assertEqual(restarted.handle('new',{'action':'batch_detail','id':running['id']},lambda:True)['targets'][0]['state'],'unknown')
        principal[0]='rotated'
        self.assertFalse(restarted.valid[queued['id']]())
        with self.assertRaises(Exception):restarted.handle('new',{'action':'batch_detail','id':queued['id']},lambda:True)
    def test_revision_conflict_and_history(self):
        first=self.jobs.library({'action':'commands_save','revision':'','confirm':True,'commands':[{'name':'a','command':'true','favorite':True}]})
        with self.assertRaises(Exception):self.jobs.library({'action':'commands_save','revision':'','confirm':True,'commands':[]})
        self.jobs.library({'action':'commands_save','revision':first['revision'],'confirm':True,'commands':[]})
        old=self.jobs.library({'action':'commands_version','revision':first['revision']})
        self.assertTrue(old['commands'][0]['favorite'])
    def test_enqueue_owner_and_no_auto_retry(self):
        import time
        self.jobs.config=lambda ident:{'label':'test','timeout':10,'protocol':'sftp','fingerprint':'p'}
        job=self.jobs.enqueue('owner',{'hosts':['a'*20],'command':'true','confirm':True,'run_at':time.time()+60},lambda:True)
        self.assertEqual(job['state'],'queued')
        with self.assertRaises(Exception):self.jobs.handle('other',{'action':'batch_detail','id':job['id']},lambda:True)
        self.jobs.handle('owner',{'action':'batch_cancel','id':job['id']},lambda:True)
        self.assertTrue(self.jobs.cancel[job['id']].is_set())

class WireIntegrationTests(unittest.TestCase):
    def test_real_socket_upgrade_and_acknowledged_output(self):
        import socket
        import json
        import terminal_wire as wire
        import terminal_service as service
        from types import SimpleNamespace
        from unittest.mock import Mock
        server,client=socket.socketpair()
        self.addCleanup(server.close);self.addCleanup(client.close);client.settimeout(3)
        manager=object.__new__(service.Terminals);manager.lock=threading.RLock();manager.tickets={}
        manager.console=SimpleNamespace(stop=threading.Event())
        session={'owner':'owner','closed':False,'ended':False,'buffer_lock':threading.Lock(),'buffer':bytearray(b'hello'),'end':5,'last':0}
        manager.sessions={'token':session}
        ticket=manager.wire_ticket('owner','token',session)['ticket']
        handler=Mock();handler.connection=server;handler.headers={'Origin':'https://example.test','Host':'example.test','Upgrade':'websocket','Connection':'Upgrade','Sec-WebSocket-Version':'13','Sec-WebSocket-Key':'dGhlIHNhbXBsZSBub25jZQ==','Sec-WebSocket-Protocol':'ipsync.'+ticket}
        ready=threading.Event();handler.wfile.flush.side_effect=ready.set
        worker=threading.Thread(target=wire.serve,args=(handler,manager,'owner',lambda:True),daemon=True);worker.start()
        self.assertTrue(ready.wait(2));handler.send_response.assert_called_once_with(101)
        def send(obj):
            raw=json.dumps(obj).encode();mask=b'abcd'
            client.sendall(bytes([0x81,0x80|len(raw)])+mask+bytes(x^mask[i%4] for i,x in enumerate(raw)))
        def exact(n):
            data=b''
            while len(data)<n:
                x=client.recv(n-len(data))
                if not x:raise AssertionError('closed')
                data+=x
            return data
        def receive():
            import struct
            a,b=exact(2);size=b&127
            if size==126:size=struct.unpack('!H',exact(2))[0]
            if size==127:size=struct.unpack('!Q',exact(8))[0]
            self.assertEqual(a,0x81)
            return json.loads(exact(size))
        send({'action':'subscribe','offset':0})
        first=receive();self.assertEqual(base64.b64decode(first['data']),b'hello')
        with session['buffer_lock']:session['buffer'].extend(b'!');session['end']=6
        send({'action':'ack','offset':5})
        second=receive();self.assertEqual(base64.b64decode(second['data']),b'!')
        manager.console.stop.set();worker.join(2)
        self.assertFalse(worker.is_alive());self.assertFalse(session['wire'])


class OverviewInspectionTests(unittest.TestCase):
    def setUp(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        self.manager=object.__new__(term.Terminals)
        self.manager.lock=threading.RLock()
        self.manager.console=SimpleNamespace(stop=threading.Event())
        self.channel=Mock()
        self.channel.recv_ready.side_effect=[True,False]
        self.channel.recv_stderr_ready.side_effect=[True,False]
        self.channel.recv.return_value=b'actual output'
        self.channel.recv_stderr.return_value=b'warning'
        self.channel.exit_status_ready.return_value=True
        self.channel.recv_exit_status.return_value=0
        self.transport=Mock()
        self.transport.open_session.return_value=self.channel
        ssh=Mock();ssh.get_transport.return_value=self.transport
        self.session={'owner':'owner','closed':False,'ended':False,'inspect_lock':threading.Lock(),'remote':SimpleNamespace(ssh=ssh)}
        self.manager.sessions={'token':self.session}
    def test_direct_current_session_and_real_output(self):
        from terminal_jobs import OVERVIEW_INSPECT
        for kind,command in OVERVIEW_INSPECT.items():
            with self.subTest(kind=kind):
                self.channel.recv_ready.side_effect=[True,False]
                self.channel.recv_stderr_ready.side_effect=[True,False]
                r=self.manager.handle('owner',{'action':'overview_inspect','id':'token','kind':kind,'command':'ignored','host':'ignored'},lambda:True)
                self.channel.exec_command.assert_called_with('LC_ALL=C; export LC_ALL; '+command)
                self.assertEqual(r,{'kind':kind,'exit_code':0,'stdout':'actual output','stderr':'warning','truncated':False})
                self.assertFalse(self.session['inspect_lock'].locked())
    def test_failure_is_not_empty_success(self):
        self.channel.recv_exit_status.return_value=127
        r=self.manager.handle('owner',{'action':'overview_inspect','id':'token','kind':'docker'},lambda:True)
        self.assertEqual(r['exit_code'],127)
        self.assertEqual(r['stderr'],'warning')
    def test_owner_kind_and_ended_checks(self):
        for owner,kind in [('other','docker'),('owner','arbitrary'),('owner',[])]:
            with self.assertRaises(Exception):
                self.manager.handle(owner,{'action':'overview_inspect','id':'token','kind':kind},lambda:True)
        self.session['ended']=True
        with self.assertRaises(Exception):
            self.manager.handle('owner',{'action':'overview_inspect','id':'token','kind':'ports'},lambda:True)
        self.transport.open_session.assert_not_called()
    def test_concurrent_and_exception_release(self):
        self.session['inspect_lock'].acquire()
        with self.assertRaises(Exception):
            self.manager.handle('owner',{'action':'overview_inspect','id':'token','kind':'docker'},lambda:True)
        self.session['inspect_lock'].release()
        self.channel.exec_command.side_effect=RuntimeError('channel rejected')
        with self.assertRaises(RuntimeError):
            self.manager.handle('owner',{'action':'overview_inspect','id':'token','kind':'docker'},lambda:True)
        self.channel.close.assert_called()
        self.assertFalse(self.session['inspect_lock'].locked())


class DeadlineWatchTests(unittest.TestCase):
    def test_ack_wait_watchdog(self):
        import ssh_deadline
        from unittest.mock import Mock
        channel=Mock()
        watch=ssh_deadline.Watch(channel,.01)
        try:
            self.assertTrue(watch.expired.wait(2))
            for _ in range(100):
                if channel.close.called:break
                threading.Event().wait(.01)
            channel.close.assert_called_once()
        finally:watch.finish()


class ConnectionIdentityTests(unittest.TestCase):
    def test_display_changes_do_not_invalidate_connection(self):
        from terminal_jobs import connection_seal
        a={'host':'example','username':'root','label':'a','group':'x'}
        self.assertEqual(connection_seal(a),connection_seal({**a,'label':'b','group':'y'}))
        self.assertNotEqual(connection_seal(a),connection_seal({**a,'host':'other'}))

class ManualSFTPPoolTests(unittest.TestCase):
    def setUp(self):
        import server_storage as ss
        from unittest.mock import patch
        self.ss=ss;self.opened=[]
        opened=self.opened
        class FakeRemote:
            def __init__(self,cfg,data):
                self.cfg=cfg;self.closed=threading.Event();self.root_checks=0;self.error=None
            def __enter__(self):opened.append(self);return self
            def __exit__(self,*_):self.closed.set()
            def reusable(self):return not self.closed.is_set()
            def validate_root(self):
                self.root_checks+=1
                if self.error:raise self.error
        self.patch=patch.object(ss,'Remote',FakeRemote)
        self.patch.start();self.addCleanup(self.patch.stop)
        self.pool=ss.ManualRemotePool(idle_seconds=5,max_idle=2)
        self.addCleanup(self.pool.clear,True)
        self.cfg={'protocol':'sftp','host':'server','root':'/root','fingerprint':'trusted','password':'example'}

    def test_sequential_reuse_exclusive_lease_and_config_key(self):
        with self.pool.borrow(self.cfg,None) as first:pass
        with self.pool.borrow(self.cfg,None) as second:
            self.assertIs(first,second)
            self.assertEqual(first.root_checks,1)
            # A concurrent/nested lease must never share the live SFTP channel.
            with self.pool.borrow(self.cfg,None) as third:self.assertIsNot(first,third)
        self.assertEqual(len(self.opened),2)
        with self.pool.borrow({**self.cfg,'fingerprint':'other'},None) as changed:
            self.assertNotIn(changed,[first,third])
        self.assertEqual(len(self.opened),3)
        self.pool.clear()
        self.assertTrue(all(remote.closed.is_set() for remote in self.opened))

    def test_failed_write_is_not_retried_and_invalid_root_not_reused(self):
        with self.assertRaisesRegex(RuntimeError,'write failed'):
            with self.pool.borrow(self.cfg,None) as remote:
                raise RuntimeError('write failed')
        self.assertEqual(len(self.opened),1)
        self.assertTrue(remote.closed.is_set())
        with self.pool.borrow(self.cfg,None) as stale:pass
        stale.error=OSError('connection dropped')
        with self.pool.borrow(self.cfg,None) as fresh:self.assertIsNot(stale,fresh)
        self.assertTrue(stale.closed.is_set())
        fresh.error=self.ss.core.SyncError('root changed')
        with self.assertRaisesRegex(self.ss.core.SyncError,'root changed'):
            with self.pool.borrow(self.cfg,None):self.fail('root failure must not allow operations')
        self.assertTrue(fresh.closed.is_set())
        self.assertEqual(len(self.opened),3)

    def test_idle_expiration_and_profile_change_during_lease(self):
        self.pool.idle_seconds=.05
        with self.pool.borrow(self.cfg,None) as remote:pass
        self.assertTrue(remote.closed.wait(2))
        with self.pool.borrow(self.cfg,None) as active:
            self.pool.clear()
            self.assertFalse(active.closed.is_set())
        self.assertTrue(active.closed.is_set())
        self.assertFalse(self.pool.idle)
