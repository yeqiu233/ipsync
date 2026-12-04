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
    def test_current_backend_account_rotation(self):
        path='/api/account'
        self.assertEqual(requests.get(self.url+path,timeout=5).status_code,401)
        self.assertEqual(self.get(path).json(),{'username':'admin','managed':False})
        with requests.Session() as client, requests.Session() as other:
            for session in (client,other):
                r=session.post(self.url+'/api/login',headers=self.headers,json={'username':'admin','password':'test-password-long'},timeout=5)
                self.assertEqual(r.status_code,200,r.text)
            payload={'action':'change','current_password':'test-password-long','username':'new-admin','password':'new-password-long','confirmation':'new-password-long'}
            self.assertEqual(self.post(path,payload).status_code,403)
            self.assertEqual(client.post(self.url+path,json=payload,timeout=5).status_code,403)
            self.assertEqual(client.post(self.url+path,headers=self.headers,json={**payload,'current_password':'wrong'},timeout=5).status_code,403)
            self.assertFalse((self.data/'web-account.json').exists())
            r=client.post(self.url+path,headers=self.headers,json={'action':'verify','current_password':'test-password-long'},timeout=5)
            self.assertEqual(r.json(),{'verified':True,'username':'admin'})
            r=client.post(self.url+path,headers=self.headers,json=payload,timeout=5)
            self.assertEqual(r.status_code,200,r.text)
            self.assertTrue(r.json()['relogin'])
            self.assertEqual(other.get(self.url+path,timeout=5).status_code,401)
            self.assertEqual(self.get(path).status_code,401)
            record=(self.data/'web-account.json').read_text(encoding='utf-8')
            self.assertNotIn('new-password-long',record)
            self.assertNotIn('test-password-long',record)
            self.assertEqual(client.post(self.url+'/api/login',headers=self.headers,json={'username':'new-admin','password':'new-password-long'},timeout=5).status_code,200)
            self.assertEqual(client.get(self.url+path,timeout=5).json(),{'username':'new-admin','managed':True})
            server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(self.console,'admin','test-password-long'))
            thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
            try:
                url='http://127.0.0.1:'+str(server.server_port)
                self.assertEqual(requests.get(url+path,auth=self.auth,timeout=5).status_code,401)
                self.assertEqual(requests.get(url+path,auth=('new-admin','new-password-long'),timeout=5).status_code,200)
            finally:
                server.shutdown();server.server_close();thread.join()
            r=client.post(self.url+path,headers=self.headers,json={'action':'change','current_password':'new-password-long','username':'renamed-admin','password':'','confirmation':''},timeout=5)
            self.assertEqual(r.status_code,200,r.text)
            self.assertEqual(client.post(self.url+'/api/login',headers=self.headers,json={'username':'renamed-admin','password':'new-password-long'},timeout=5).status_code,200)
    def test_custom_page_sizes(self):
        for value in (15,37,1000):
            r=self.post('/api/ui-preferences',{'action':'save','changes':{'pageSize':value,'pageSize.tasks':value,'quality.detailPageSize':value}})
            self.assertEqual(r.status_code,200,r.text)
        for value in (0,1001,1.5,True,'15'):
            self.assertEqual(self.post('/api/ui-preferences',{'action':'save','changes':{'pageSize':value}}).status_code,400)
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

    def test_layout_migration_independent_and_legacy_compatible(self):
        layout = {"spacing.desktop.global.top": 12, "spacing.mobile.tasksView.cardColumns": 2,
                  "spacing.globalPreset.1": {"spacing.desktop.global.top": 4, "spacing.mobile.overviewSync.headingPadY": 0, "name": "手动全局布局"},
                  "spacing.pagePreset.desktop.overview.1": {"top": 8}}
        prefs = {**layout, "theme": "dark", "terminalPrefs": {"fontSize": 18}}
        saved = self.post("/api/ui-preferences", {"action": "save", "changes": prefs})
        self.assertEqual(saved.status_code, 200, saved.text)
        response = self.post("/api/config/migrate", {"action":"export", "sections":["uiPrefs","uiLayout"]})
        self.assertEqual(response.status_code, 200, response.text)
        sections = response.json()["sections"]
        self.assertEqual(sections["uiLayout"], layout)
        self.assertNotIn("spacing.desktop.global.top", sections["uiPrefs"]["display"])
        self.post("/api/ui-preferences", {"action":"save","changes":{"theme":"light","spacing.desktop.global.top":20,"spacing.desktop.global.bottom":10}})
        revision = self.get("/api/config").json()["revision"]
        payload = {"action":"import","sections":["uiLayout"],"data":{"uiLayout":layout},"revision":revision,"confirm":True}
        response = self.post("/api/config/migrate", payload)
        self.assertEqual(response.status_code, 200, response.text)
        actual = self.get("/api/ui-preferences").json()["settings"]
        self.assertEqual(actual["theme"],"light")
        self.assertEqual(actual["terminalPrefs"],{"fontSize":18})
        self.assertNotIn("spacing.desktop.global.bottom", actual)
        self.assertEqual({k:v for k,v in actual.items() if k.startswith("spacing.")},layout)
        payload["sections"]=["uiPrefs"];payload["data"]={"uiPrefs":sections["uiPrefs"]}
        self.assertEqual(self.post("/api/config/migrate",payload).status_code,200)
        self.assertEqual(self.get("/api/ui-preferences").json()["settings"]["spacing.desktop.global.top"],12)
        payload["data"]={"uiPrefs":{"display":{"theme":"light","spacing.desktop.global.top":7}}}
        self.assertEqual(self.post("/api/config/migrate",payload).status_code,200)
        self.assertEqual(self.get("/api/ui-preferences").json()["settings"]["spacing.desktop.global.top"],7)
        payload["sections"]=["uiLayout"];payload["data"]={"uiLayout":{"theme":"dark"}}
        self.assertEqual(self.post("/api/config/migrate",payload).status_code,400)
        self.assertEqual(self.get("/api/ui-preferences").json()["settings"]["theme"],"light")

    def test_new_migration_sections_and_read_only_preview(self):
        plan={"mode":"manual","interval":1800,"times":[]}
        ident="a"*20
        job={"name":"迁移测试","mode":"oneway","a":{"service":"local","profile_id":"local-tables","path":"one.xlsx"},
             "b":{"service":"local","profile_id":"unified-files","path":"two.xlsx"},"directory":False,
             "interval":60,"initial":"safe","mirror":False,"enabled":True,"group":"测试","plan_source":"rule:手动"}
        sections={"taskPlans":{"task_plan":plan,"task_plans":{"手动":plan}},"taskGroups":{"sync":["统计"],"dns":["优选"]},
                  "configFolds":{"monitor":True},"unified":{"jobs":{ident:job},"groups":{"oneway":["测试"]},"parallel_limit":3}}
        response=self.post("/api/config/migrate",{"action":"import","sections":list(sections),"data":sections,"revision":self.get("/api/config").json()["revision"],"confirm":True})
        self.assertEqual(response.status_code,200,response.text)
        self.assertFalse(self.console.unified.jobs[ident]["enabled"])
        self.assertEqual(self.console.unified.jobs[ident]["baseline"],{})
        self.assertEqual(self.console.unified.parallel_limit,3)
        self.assertEqual(self.console.unified.queued,{})
        exported=self.post("/api/config/migrate",{"action":"export","sections":list(sections)})
        self.assertEqual(exported.status_code,200,exported.text)
        result=exported.json()["sections"]
        self.assertEqual(result["taskPlans"],sections["taskPlans"])
        self.assertEqual(result["taskGroups"],sections["taskGroups"])
        self.assertEqual(result["configFolds"],sections["configFolds"])
        self.assertNotIn("baseline",result["unified"]["jobs"][ident])
        self.assertNotIn("archive_history",result["unified"]["jobs"][ident])
        before=self.console.unified.path.read_bytes()
        snapshot=self.get("/api/layout-preview-data?view=unified")
        self.assertEqual(snapshot.status_code,200,snapshot.text)
        self.assertEqual(snapshot.json()["jobs"][0]["name"],"迁移测试")
        self.assertEqual(self.get("/api/layout-preview-data?view=hosts").status_code,200)
        self.assertEqual(self.get("/api/layout-preview-data?view=unknown").status_code,400)
        self.assertEqual(before,self.console.unified.path.read_bytes())
        self.assertEqual(requests.get(self.url+"/api/layout-preview-data?view=hosts",timeout=5).status_code,401)
        # Broken migration must leave the existing config unchanged.
        result["unified"]["jobs"][ident]["baseline"]={"invalid":True}
        bad=self.post("/api/config/migrate",{"action":"import","sections":["unified"],"data":result,"revision":self.get("/api/config").json()["revision"],"confirm":True})
        self.assertEqual(bad.status_code,400,bad.text)
        self.assertEqual(before,self.console.unified.path.read_bytes())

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


class WorkbookAlignmentTests(unittest.TestCase):
    """Real XLSX round trips exercise the shared local/WebDAV merge engine."""
    def setUp(self):
        import io
        from datetime import date
        from openpyxl import Workbook, load_workbook
        from openpyxl.worksheet.table import Table
        from openpyxl.styles import Font
        import table_sync
        self.tables = table_sync
        self.day = date(2026, 12, 4)
        self.load = lambda raw: load_workbook(io.BytesIO(raw))
        self.task = dict(name='汇总列对齐', sync_type='local_table', table_mode='all',
                         target='history.xlsx', target_sheet=0, create_if_missing=True)
        wb = Workbook()
        ws = wb.active
        ws.append(['日期','IP 地址','国家','速度','旧备注'])
        ws.append(['2026/12/03','1.1.1.1','美国',12.5,'保留'])
        ws.append(['2026/12/03','8.8.8.8','旧地区',1.5,'旧数据'])
        ws['E2'].font = Font(bold=True)
        ws['D2'].number_format = '0.000'
        ws.add_table(Table(displayName='History',ref='A1:E3'))
        wb.create_sheet('其他')['A1'] = '保留'
        out = io.BytesIO()
        wb.save(out)
        wb.close()
        self.raw = out.getvalue()

    def merge(self, labels, rows, task=None, raw=None):
        payload, stats = self.tables.merge_workbook(
            self.raw if raw is None else raw, task or self.task, labels, rows, self.day)
        return self.load(payload), stats

    def test_changed_column_is_appended_and_old_columns_retained(self):
        labels = ['日期','IP 地址','国家','速度','新备注']
        wb, stats = self.merge(labels, [['9.9.9.9','新加坡',88.5,'新数据']])
        try:
            ws = wb.active
            self.assertEqual([c.value for c in ws[1]], ['日期','IP 地址','国家','速度','旧备注','新备注'])
            self.assertEqual([c.value for c in ws[2]][1:], ['1.1.1.1','美国',12.5,'保留',None])
            self.assertEqual([c.value for c in ws[4]][1:], ['9.9.9.9','新加坡',88.5,None,'新数据'])
            self.assertTrue(ws['E2'].font.bold)
            self.assertEqual(ws['D2'].number_format, '0.000')
            self.assertEqual(ws.tables['History'].ref,'A1:F4')
            self.assertEqual([c.name for c in ws.tables['History'].tableColumns], [c.value for c in ws[1]])
            self.assertEqual(ws.auto_filter.ref,'A1:F4')
            self.assertEqual(wb['其他']['A1'].value,'保留')
            self.assertEqual(stats,dict(new_ips=1,total_ips=3,extracted=1,deduplicated=0))
        finally:
            wb.close()

    def test_reordered_columns_multiple_new_columns_and_latest_ip_wins(self):
        labels = ['日期','IP 地址','速度','新增A','国家','新增B']
        task = dict(self.task, table_mode='custom',
                    output_fields=[{'column':'B','decimals':2},{'column':'C'},
                                   {'column':'D'},{'column':'E','decimals':1}])
        wb, stats = self.merge(labels, [['8.8.8.8',42.25,'A','中国香港',9.5]],task)
        try:
            ws = wb.active
            self.assertEqual([c.value for c in ws[1]], ['日期','IP 地址','国家','速度','旧备注','新增A','新增B'])
            self.assertEqual([c.value for c in ws[3]][1:], ['8.8.8.8','中国香港',42.25,None,'A',9.5])
            self.assertEqual(ws['D3'].number_format,'0.00')
            self.assertEqual(ws['G3'].number_format,'0.0')
            self.assertEqual(ws['C3'].number_format,'General')
            self.assertEqual(stats,dict(new_ips=0,total_ips=2,extracted=1,deduplicated=1))
            self.assertEqual(ws.tables['History'].ref,'A1:G3')
        finally:
            wb.close()

    def test_repeated_batches_do_not_create_duplicate_columns(self):
        import io
        labels = ['日期','IP 地址','速度','国家','新备注']
        wb, _ = self.merge(labels, [['9.9.9.9',20,'新加坡','第一次']])
        out = io.BytesIO()
        wb.save(out)
        wb.close()
        wb, stats = self.merge(labels, [['9.9.9.9',30,'新加坡','第二次']],raw=out.getvalue())
        try:
            ws = wb.active
            self.assertEqual([c.value for c in ws[1]], ['日期','IP 地址','国家','速度','旧备注','新备注'])
            self.assertEqual([c.value for c in ws[4]][1:], ['9.9.9.9','新加坡',30,None,'第二次'])
            self.assertEqual(stats['deduplicated'],1)
        finally:
            wb.close()

    def test_ambiguous_or_key_header_mismatch_rejected(self):
        for labels in (['日期','其他列','国家'], ['日期','IP 地址','国家','国家']):
            with self.subTest(labels=labels):
                with self.assertRaisesRegex(main.SyncError,'表头'):
                    self.merge(labels, [['9.9.9.9'] + [1]*(len(labels)-2)])

    def test_local_write_preserves_original_column_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            path = root/'local-tables'/'history.xlsx'
            path.parent.mkdir()
            path.write_bytes(self.raw)
            dav = Mock()
            dav.cfg = {'max_download_gb':1}
            labels = ['日期','IP 地址','速度','国家','延迟']
            stats = self.tables.write_local(dav,self.task,labels,[['9.9.9.9',18,'日本',60]],self.day,root)
            wb = self.load(path.read_bytes())
            try:
                self.assertEqual([c.value for c in wb.active[1]], ['日期','IP 地址','国家','速度','旧备注','延迟'])
                self.assertEqual([c.value for c in wb.active[4]][1:], ['9.9.9.9','日本',18,None,60])
                self.assertEqual(stats['new_ips'],1)
            finally:
                wb.close()

class HistoryRetentionSettingsTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.patch = patch
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.data = Path(self.tmp.name)
        self.c = Console(ROOT/'config.yaml', self.data)
        self.task = self.c.config()['config']['tasks'][0]
        self.dns_task = {'name':'dns-test','target':'example.com','sync_type':'dns'}
        self.unified_task = {'name':'stable-id','target':'同步任务','sync_type':'oneway'}

    def save_policy(self, **changes):
        obj = self.c.config()
        obj['config'].setdefault('history', {}).update(changes)
        self.c.save(obj)

    def test_defaults_and_config_validation(self):
        from run_history import history_settings
        self.assertEqual(history_settings({}), {'sync_days':30,'dns_days':30,'unified_days':30})
        for value in (0, -1, 3651, True, 1.5, '30', None):
            with self.subTest(value=value):
                with self.assertRaises(main.SyncError):
                    self.save_policy(sync_days=value)
        self.assertFalse(self.c.managed.exists())

    def test_independent_live_retention_and_restart(self):
        day = 86400
        with self.patch('run_history.time.time',return_value=100*day):
            self.c.history.record(self.task,'synced',{'total_ips':3})
            self.c.dns_history.record(self.dns_task,'unchanged',{},ip_details={'old_ips':['1.1.1.1']})
            self.c.unified_history.record(self.unified_task,'success',{'changed':1},error='完成')
        self.save_policy(sync_days=7,dns_days=15,unified_days=60)
        with self.patch('run_history.time.time',return_value=110*day):
            sync=self.c.history.page(self.task['name'])
            dns=self.c.dns_history.page('dns-test')
            unified=self.c.unified_history.page('stable-id')
            self.assertEqual((sync['retention_days'],sync['total']),(7,0))
            self.assertEqual((dns['retention_days'],dns['total']),(15,1))
            self.assertEqual(dns['records'][0]['ip_details']['old_ips'],['1.1.1.1'])
            self.assertEqual((unified['retention_days'],unified['total']),(60,1))
            reopened=Console(ROOT/'config.yaml',self.data)
            self.assertEqual(reopened.unified_history.page('stable-id')['retention_days'],60)
        with self.patch('run_history.time.time',return_value=116*day):
            self.c.dns_history.prune()
            self.assertEqual(self.c.dns_history.page('dns-test')['total'],0)
            self.assertEqual(self.c.unified_history.page('stable-id')['total'],1)

    def test_unified_execution_only_and_no_change_rules(self):
        h=self.c.unified_history
        h.record(self.unified_task,'unchanged',{'changed':0})
        h.record(self.unified_task,'unchanged',{'changed':0},True)
        h.record(self.unified_task,'error',{},error='连接失败')
        rows=h.page('stable-id')['records']
        self.assertEqual([r['result'] for r in rows],['error','unchanged'])
        self.assertEqual(rows[0]['error'],'连接失败')
        self.assertEqual(rows[1]['trigger'],'manual')
        self.assertTrue((self.data/'unified-history.sqlite3').exists())
        backup=self.data/'existing-backup.zip'
        backup.write_bytes(b'backup')
        self.save_policy(unified_days=1)
        self.c.unified_history.prune()
        self.assertEqual(backup.read_bytes(),b'backup')
