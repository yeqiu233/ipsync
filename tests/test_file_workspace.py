import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import file_workspace as ws

class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.console=SimpleNamespace(data=Path(self.tmp.name),stop=threading.Event(),file_write_lock=threading.RLock())
        self.manager=ws.Workspace(self.console)
        self.console.stop.set();self.manager.worker.join(3)
        self.ep={'service':'local','profile_id':'unified-files'}
        self.storage=ws.adapter(self.console,self.ep)
    def test_chunk_upload(self):
        import base64
        job=self.manager.new({**self.ep,'path':'x','size':3,'confirm':True},'upload')
        with self.assertRaises(Exception):self.manager.append({'id':job['id'],'offset':1,'content':base64.b64encode(b'abc').decode()})
        self.manager.append({'id':job['id'],'offset':0,'content':base64.b64encode(b'abc').decode()})
        job=self.manager.command({'id':job['id'],'action':'workspace_upload_finish'})
        self.assertEqual(job['state'],'queued')
        self.console.stop.clear()
        with self.manager.db() as db:internal=self.manager.get(job['id'],db)
        self.manager.run(internal)
        self.assertEqual(self.storage.locate('x').read_bytes(),b'abc')
        self.console.stop.set()
    def test_plan_changed_and_restore(self):
        self.storage.locate('x').write_bytes(b'x')
        items=[{'path':'x','directory':False}]
        plan=self.manager.recycle_action({'action':'workspace_delete_plan','items':items},self.ep,self.storage)
        self.storage.locate('x').write_bytes(b'changed')
        with self.assertRaises(Exception):self.manager.recycle_action({'action':'workspace_recycle','items':items,'token':plan['token'],'confirm':True},self.ep,self.storage)
        plan=self.manager.recycle_action({'action':'workspace_delete_plan','items':items},self.ep,self.storage)
        self.manager.recycle_action({'action':'workspace_recycle','items':items,'token':plan['token'],'confirm':True},self.ep,self.storage)
        self.assertFalse(self.storage.locate('x').exists())
        record=self.manager.handle({'action':'workspace_recycle_list'})['items'][0]
        self.manager.recycle_action({'action':'workspace_restore','id':record['id'],'confirm':True},self.ep,self.storage)
        self.assertEqual(self.storage.locate('x').read_bytes(),b'changed')
    def test_directory_copy_and_search(self):
        self.storage.mkdir('src')
        self.storage.locate('src/a.txt').write_text('hello')
        self.storage.locate('src/b.txt').write_text('hello')
        job=self.manager.new({**self.ep,'path':'dst','source':{**self.ep,'path':'src'},'directory':True,'confirm':True},'copy')
        self.console.stop.clear()
        with self.manager.db() as db:internal=self.manager.get(job['id'],db)
        self.manager.run(internal)
        self.assertEqual(self.storage.locate('dst/a.txt').read_text(),'hello')
        result=self.manager.search({'path':'src','mode':'duplicates'},self.ep,self.storage)
        self.assertEqual(len(result['entries']),2)
        result=self.manager.search({'path':'src','mode':'content','term':'hello'},self.ep,self.storage)
        self.assertEqual(len(result['entries']),2)
        result=self.manager.search({'path':'src','mode':'name','term':'a','cached':True},self.ep,self.storage)
        self.assertTrue(result['cached']);self.assertEqual(len(result['entries']),1)
        self.console.stop.set()

    def test_reject_internal_and_portable_names(self):
        with self.assertRaises(Exception):ws.path(ws.PREFIX+'trash-a')
        with self.assertRaises(Exception):ws.verify_namespace(self.storage,'CON.txt')
        self.storage.locate('File.txt').write_bytes(b'x')
        with self.assertRaises(Exception):ws.verify_namespace(self.storage,'file.txt')

if __name__=='__main__':unittest.main()
