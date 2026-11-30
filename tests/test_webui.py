import base64
import tempfile
import threading
import unittest
from pathlib import Path
from http.server import ThreadingHTTPServer
from unittest.mock import Mock
import requests
import main
from webui import Console, make_handler

ROOT=Path(__file__).resolve().parents[1]

class WebTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.data=Path(self.tmp.name)
        self.console=Console(ROOT/'config.yaml', self.data)
        self.server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(self.console,'admin','test-password-long'))
        self.thread=threading.Thread(target=self.server.serve_forever,daemon=True); self.thread.start()
        self.addCleanup(self.close)
        self.url='http://127.0.0.1:'+str(self.server.server_port)
        self.auth=('admin','test-password-long');self.headers={'X-Sync-Console':'1'}
    def close(self):
        self.server.shutdown();self.server.server_close();self.thread.join()
    def get(self,p): return requests.get(self.url+p,auth=self.auth,timeout=5)
    def post(self,p,obj): return requests.post(self.url+p,auth=self.auth,headers=self.headers,json=obj,timeout=5)
    def test_auth_and_static(self):
        self.assertEqual(requests.get(self.url+'/api/config',timeout=5).status_code,401)
        self.assertEqual(self.get('/').status_code,200)
        self.assertIn('同步管理控制台',self.get('/').text)
        self.assertEqual(self.get('/ui.js').status_code,200)
        self.assertEqual(self.get('/../main.py').status_code,404)
        self.assertEqual(requests.post(self.url+'/api/run',auth=self.auth,json={},timeout=5).status_code,403)
    def test_instance_registry_persistent_and_revision(self):
        self.assertEqual(requests.get(self.url+'/api/instances',timeout=5).status_code,401)
        initial=self.get('/api/instances').json()
        self.assertFalse(initial['initialized'])
        entries=[{'origin':'https://sync.example.com:8443','name':'远程服务器'}]
        r=self.post('/api/instances',{'revision':initial['revision'],'instances':entries})
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.get('/api/instances').json()['instances'],entries)
        self.assertEqual(self.post('/api/instances',{'revision':None,'instances':[]}).status_code,400)
        from webui import instance_registry
        self.assertEqual(instance_registry(Console(ROOT/'config.yaml',self.data))['instances'],entries)
        self.assertEqual(self.post('/api/instances',{'revision':r.json()['revision'],'instances':[{'name':'bad','origin':'https://user:pwd@example.com'}]}).status_code,400)
        self.assertEqual(self.get('/api/instances').json()['instances'],entries)
        self.assertEqual(requests.post(self.url+'/api/instances',auth=self.auth,json={'revision':r.json()['revision'],'instances':[]},timeout=5).status_code,403)
    def test_ui_window_layout_api_persists_in_data_directory(self):
        initial = self.get('/api/ui-layout')
        self.assertEqual(initial.status_code, 200, initial.text)
        self.assertEqual(initial.json(), {'windows': {}})
        value = {'rect': {'x': 30, 'y': 40, 'width': 760, 'height': 580},
                 'maximized': False, 'restoreAuto': False}
        saved = self.post('/api/ui-layout', {
            'action': 'save', 'key': 'contentFit.v4.dialog.kind.test', 'value': value
        })
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(self.get('/api/ui-layout').json()['windows']['contentFit.v4.dialog.kind.test'], value)
        self.assertTrue((self.data / 'ui-window-layouts.json').is_file())
        bad = self.post('/api/ui-layout', {
            'action': 'save', 'key': '../outside', 'value': value
        })
        self.assertEqual(bad.status_code, 400)

    def test_help_settings_shared_across_independent_browser_sessions(self):
        path = "/api/ui-help"
        self.assertEqual(self.get(path).json(), {"settings": None})
        with requests.Session() as browser_a, requests.Session() as browser_b:
            a = browser_a.post(self.url + path, auth=self.auth, headers=self.headers, json={"action": "save", "changes": {"enabled": False, "folds": {"contextHelpNav": False}}}, timeout=5)
            self.assertEqual(a.status_code, 200, a.text)
            b = browser_b.get(self.url + path, auth=self.auth, timeout=5)
            self.assertEqual(b.status_code, 200, b.text)
            self.assertEqual(b.json(), a.json())
            self.assertFalse(b.json()["settings"]["enabled"])
            self.assertFalse(b.json()["settings"]["folds"]["contextHelpNav"])
            self.assertTrue((self.data / "ui-help-settings.json").is_file())
            denied = browser_b.get(self.url + path, timeout=5)
            self.assertEqual(denied.status_code, 401)
            changed = browser_b.post(self.url + path, auth=self.auth, headers=self.headers, json={"action": "save", "changes": {"leftNav": False}}, timeout=5)
            self.assertEqual(changed.status_code, 200, changed.text)
            self.assertFalse(browser_a.get(self.url + path, auth=self.auth, timeout=5).json()["settings"]["leftNav"])

    def test_ui_migration_exports_and_imports_server_preferences(self):
        sections = ["uiPrefs", "terminalPrefs", "terminalFunctions"]
        prefs = {"theme": "dark", "fontSize": 17, "largeWidth": 1040,
                 "pageSize.tasks": 50, "terminalPrefs": {"fontSize": 18},
                 "terminalFunctions": {"ratio": 60, "autoConnect": False}}
        self.assertEqual(self.post("/api/ui-preferences", {"action": "save", "changes": prefs}).status_code, 200)
        geometry = {"rect": [20, 30, 800, 600], "maximized": False}
        self.assertEqual(self.post("/api/ui-layout", {"action": "save", "key": "fm.window.1", "value": geometry}).status_code, 200)
        self.assertEqual(self.post("/api/ui-help", {"action": "save", "changes": {"enabled": False}}).status_code, 200)
        response = self.post("/api/config/migrate", {"action": "export", "sections": sections})
        self.assertEqual(response.status_code, 200, response.text)
        bundle = response.json()["sections"]
        self.assertEqual(bundle["uiPrefs"]["display"]["theme"], "dark")
        self.assertEqual(bundle["uiPrefs"]["windows"]["fm.window.1"], geometry)
        self.assertFalse(bundle["uiPrefs"]["help"]["enabled"])
        self.assertEqual(bundle["terminalPrefs"], {"fontSize": 18})
        self.assertNotIn("terminalPrefs", bundle["uiPrefs"]["display"])
        self.post("/api/ui-preferences", {"action": "save", "changes": {"theme": "light", "terminalPrefs": {"fontSize": 12}}})
        self.post("/api/ui-layout", {"action": "clear"})
        self.post("/api/ui-help", {"action": "reset"})
        payload = {"action": "import", "sections": sections, "data": bundle,
                   "revision": self.get("/api/config").json()["revision"], "confirm": True}
        response = self.post("/api/config/migrate", payload)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.get("/api/ui-preferences").json()["settings"]["theme"], "dark")
        self.assertEqual(self.get("/api/ui-preferences").json()["settings"]["terminalPrefs"], {"fontSize": 18})
        self.assertEqual(self.get("/api/ui-layout").json()["windows"]["fm.window.1"], geometry)
        self.assertTrue(self.get("/api/ui-layout").json()["authoritative"])
        self.assertFalse(self.get("/api/ui-help").json()["settings"]["enabled"])
        bundle["uiPrefs"]["display"]["fontSize"] = 100
        bad = self.post("/api/config/migrate", payload)
        self.assertEqual(bad.status_code, 400, bad.text)
        self.assertEqual(self.get("/api/ui-preferences").json()["settings"]["fontSize"], 17)

    def test_save_revision_and_disabled_tasks(self):
        obj=self.get('/api/config').json(); self.assertFalse(obj['managed'])
        obj['config']['tasks'][0]['output_fields']=[{'column':'AA','suffix':'ms'}]
        r=self.post('/api/config',obj); self.assertEqual(r.status_code,200,r.text)
        self.assertTrue(r.json()['managed']);self.assertEqual(len(r.json()['config']['tasks']),2)
        self.assertEqual(main.load_config(self.console.managed)['tasks'][0]['output_fields'][0]['column'],'AA')
        self.assertEqual(self.post('/api/config',obj).status_code,400)
        reloaded=Console(ROOT/'config.yaml',self.data); self.assertTrue(reloaded.config()['managed'])
    def test_invalid_config_not_written(self):
        obj=self.get('/api/config').json();obj['config']['tasks'][0]['output_fields']=[{'column':'XFE'}]
        self.assertEqual(self.post('/api/config',obj).status_code,400)
        self.assertFalse(self.console.managed.exists())
    def test_trigger_and_preview(self):
        task=self.console.config()['config']['tasks'][0];name=task['name']
        self.assertEqual(self.post('/api/run',{'name':name}).status_code,202)
        self.assertIn(name,self.console.pending)
        self.assertEqual(self.post('/api/run',{'name':'不存在'}).status_code,400)
        p=self.data/'output'/task['target'];p.parent.mkdir();p.write_text('1.1.1.1 #HKG\n')
        self.assertIn('1.1.1.1',self.post('/api/preview',{'name':name}).json()['text'])
    def test_all_disabled(self):
        obj=self.get('/api/config').json()
        for t in obj['config']['tasks']:t['enabled']=False
        self.assertEqual(self.post('/api/config',obj).status_code,200)
        self.assertEqual(main.load_config(self.console.managed,allow_no_tasks=True)['tasks'],[])
        self.assertEqual(self.post('/api/run',{}).status_code,400)
    def test_force_bypasses_unchanged(self):
        cfg=main.load_config(ROOT/'config.yaml');task=dict(cfg['tasks'][0],source='x.csv')
        raw=b'a,b,c,d,e,f,g,h\n1.1.1.1,,,,,2,,HKG\n';dav=Mock();dav.download.return_value=raw;gh=Mock();state=main.State(self.data/'state.json')
        self.assertEqual(main.run_task(task,cfg,dav,gh,state,self.data),'synced')
        self.assertEqual(main.run_task(task,cfg,dav,gh,state,self.data),'unchanged')
        self.assertEqual(main.run_task(task,cfg,dav,gh,state,self.data,force=True),'synced')
        self.assertEqual(gh.write.call_count,2)
