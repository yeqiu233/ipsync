"""HTTP 423 recovery: use only a lock granted to this write attempt."""
import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from openpyxl import Workbook, load_workbook
import main
import table_sync as tables
import webui
from test_v173 import CSV, DAY, pack, fake_response

ROOT=Path(__file__).resolve().parents[1]
TOKEN='<opaquelocktoken:01ab-22cd>'

def locked_response(status=200,token=TOKEN):
    r=fake_response(status)
    if token is not None: r.headers['Lock-Token']=token
    return r

class LockTests(unittest.TestCase):
    def setUp(self):
        self.cfg=main.load_config(ROOT/'config.yaml')
        self.task=dict(self.cfg['tasks'][0],name='汇总',source='/测速.csv',target='/汇总.xlsx',sync_type='webdav_table',table_mode='all',target_sheet=0,create_if_missing=True)
        self.labels,self.rows=tables.extract_batch(CSV,self.task)
        self.dav=Mock(); self.dav.cfg=self.cfg['webdav']; self.dav.download.return_value=CSV
        wb=Workbook();wb.active.append(self.labels);wb.active.append([DAY,'8.8.8.8']);self.raw=pack(wb)
    def write(self,task=None):
        return tables.write(self.dav,task or self.task,self.labels,self.rows,DAY)
    def set_recovery(self,latest=None,final_status=204,unlock_status=204):
        latest=self.raw if latest is None else latest
        def get(*a,**kw):
            if self.dav.session.put.call_count==0: return fake_response(200,self.raw,'"old"')
            if self.dav.session.put.call_count==1: return fake_response(200,latest,'"new"')
            return fake_response(200,self.dav.session.put.call_args.kwargs['data'],'"saved"')
        self.dav.session.get.side_effect=get
        self.dav.session.put.side_effect=[fake_response(423),fake_response(final_status)]
        self.dav.session.request.side_effect=[locked_response(),fake_response(unlock_status)]
    def assert_unlocked(self):
        lock,unlock=self.dav.session.request.call_args_list
        self.assertEqual(lock.args[0],'LOCK'); self.assertEqual(lock.kwargs['headers']['Depth'],'0')
        self.assertEqual(lock.kwargs['headers']['If-Match'],'*')
        self.assertEqual(unlock.args[0],'UNLOCK'); self.assertEqual(unlock.kwargs['headers']['Lock-Token'],TOKEN)
    def test_recover_from_423_and_use_latest_target(self):
        wb=load_workbook(io.BytesIO(self.raw));wb.active.append([DAY,'9.9.9.9']); latest=pack(wb)
        self.set_recovery(latest)
        stats=self.write()
        self.assertEqual(stats,{'new_ips':2,'total_ips':4,'extracted':3,'deduplicated':1})
        hdr=self.dav.session.put.call_args.kwargs['headers']
        self.assertEqual(hdr['If'],f'({TOKEN})');self.assertEqual(hdr['If-Match'],'"new"')
        self.assert_unlocked()
        wb=load_workbook(io.BytesIO(self.dav.session.put.call_args.kwargs['data']));self.assertIn('9.9.9.9',[c.value for c in wb.active['B']]);wb.close()
    def test_foreign_lock_not_removed_even_compat(self):
        self.dav.session.get.return_value=fake_response(200,self.raw)
        self.dav.session.put.return_value=fake_response(423)
        self.dav.session.request.return_value=locked_response(423)
        with self.assertRaises(tables.TargetLocked):self.write(dict(self.task,allow_unsafe_put=True))
        self.dav.session.put.assert_called_once();self.dav.session.request.assert_called_once()
        self.assertEqual(self.dav.session.request.call_args.args[0],'LOCK')
    def test_unsupported_lock(self):
        self.dav.session.get.return_value=fake_response(200,self.raw)
        self.dav.session.put.return_value=fake_response(423)
        self.dav.session.request.return_value=fake_response(405)
        with self.assertRaisesRegex(tables.TargetLocked,'LOCK HTTP 405'):self.write()
        self.dav.session.put.assert_called_once()
    def test_missing_target_does_not_try_lock_creation(self):
        self.dav.session.get.return_value=fake_response(404)
        self.dav.session.put.return_value=fake_response(423)
        with self.assertRaisesRegex(tables.TargetLocked,'父目录'):self.write()
        self.dav.session.request.assert_not_called()
    def test_invalid_lock_token_not_echoed(self):
        self.dav.session.get.return_value=fake_response(200,self.raw)
        self.dav.session.put.return_value=fake_response(423)
        self.dav.session.request.return_value=locked_response(token='<urn:x>\r\nIf: bad')
        with self.assertRaisesRegex(tables.TargetLocked,'令牌'):self.write()
        self.dav.session.put.assert_called_once();self.dav.session.request.assert_called_once()
    def test_423_under_own_lock_releases_and_keeps_state(self):
        self.set_recovery(final_status=423)
        with tempfile.TemporaryDirectory() as tmp:
            state=main.State(Path(tmp)/'state.json')
            with self.assertRaises(tables.TargetLocked):main.run_task(self.task,self.cfg,self.dav,None,state,Path(tmp))
            self.assertFalse(state.path.exists())
        self.assert_unlocked()
    def test_lock_release_failure_does_not_retry_verified_write(self):
        self.set_recovery(unlock_status=500)
        with self.assertLogs(main.LOG,level='WARNING') as logs:
            self.assertEqual(self.write()['total_ips'],3)
        self.assertIn('写锁释放失败',' '.join(logs.output));self.assert_unlocked()
    def test_verification_failure_releases_lock_and_keeps_state(self):
        self.set_recovery()
        self.dav.session.get.side_effect=[fake_response(200,self.raw),fake_response(200,self.raw),fake_response(200,b'wrong')]
        with tempfile.TemporaryDirectory() as tmp:
            state=main.State(Path(tmp)/'state.json')
            with self.assertRaisesRegex(main.SyncError,'核验失败'):main.run_task(self.task,self.cfg,self.dav,None,state,Path(tmp))
            self.assertFalse(state.path.exists())
        self.assert_unlocked()
    def test_read_423_does_not_write(self):
        self.dav.session.get.return_value=fake_response(423)
        with self.assertRaisesRegex(tables.TargetLocked,'无法读取'):self.write()
        self.dav.session.put.assert_not_called();self.dav.session.request.assert_not_called()
    def test_compat_412_under_lock_never_removes_token(self):
        self.set_recovery()
        self.dav.session.put.side_effect=[fake_response(423),fake_response(412),fake_response(204)]
        def get(*a,**kw):
            if self.dav.session.put.call_count<3:return fake_response(200,self.raw)
            return fake_response(200,self.dav.session.put.call_args.kwargs['data'])
        self.dav.session.get.side_effect=get
        self.assertEqual(self.write(dict(self.task,allow_unsafe_put=True))['total_ips'],3)
        hdr=self.dav.session.put.call_args.kwargs['headers'];self.assertEqual(hdr['If'],f'({TOKEN})');self.assertNotIn('If-Match',hdr)
        self.assert_unlocked()
    def test_compat_verification_read_423_does_not_start_another_write(self):
        self.dav.session.get.side_effect=[fake_response(200,self.raw,None),fake_response(200,self.raw,None),fake_response(423)]
        self.dav.session.put.return_value=fake_response(204)
        with self.assertRaises(tables.TargetLocked):self.write(dict(self.task,allow_unsafe_put=True))
        self.dav.session.request.assert_not_called();self.dav.session.put.assert_called_once()
    def test_manual_locked_sync_is_requeued_without_immediate_wake(self):
        with tempfile.TemporaryDirectory() as tmp:
            c=webui.Console(ROOT/'config.yaml',Path(tmp)); name=self.task['name']
            self.cfg['tasks']=[self.task];self.cfg['monitor']['retry_count']=1
            c.pending.add(name)
            tick=[0]; seen=[]
            def run(*a,**kw):
                seen.append((tick[0],kw['force']));raise tables.TargetLocked('423')
            def wait(delay):
                if len(seen)==1: tick[0]+=delay
                else: c.stop.set()
            with patch('main.load_config',return_value=self.cfg),patch('main.WebDAV',return_value=self.dav),patch('main.run_task',side_effect=run),patch('webui.time.monotonic',side_effect=lambda:tick[0]),patch.object(c.wake,'wait',side_effect=wait):
                c.worker()
            self.assertEqual(seen,[(0,True),(self.cfg['monitor']['interval'],True)])
            self.assertEqual(c.history.page(name)['records'][0]['result'],'error')
    def test_lock_201_never_overwrite(self):
        self.dav.session.get.return_value=fake_response(200,self.raw)
        self.dav.session.put.return_value=fake_response(423)
        self.dav.session.request.side_effect=[locked_response(201),fake_response(204)]
        with self.assertRaises(tables.TargetLocked):self.write()
        self.dav.session.put.assert_called_once();self.assert_unlocked()

if __name__=='__main__':unittest.main()
