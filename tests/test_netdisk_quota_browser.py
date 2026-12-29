"""Real settings page: cache survives a new browser and failed refresh."""
from pathlib import Path
import tempfile
import threading
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from playwright.sync_api import sync_playwright
import yaml
import webui
import netdisk

ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp)
        cfg=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'))
        cfg['tasks']=[];cfg['dns_tasks']=[]
        source=data/'config.yaml';source.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8')
        console=webui.Console(source,data)
        netdisk.manage(console,{'action':'save','config':{'provider':'quark','credential':'__pus=secret-example'}})
        server=ThreadingHTTPServer(('127.0.0.1',0),webui.make_handler(console,'admin','test-password-long'))
        threading.Thread(target=server.serve_forever,daemon=True).start()
        url='http://127.0.0.1:'+str(server.server_port)
        q={'total_bytes':2*1024**4,'used_bytes':512*1024**3,'free_bytes':1536*1024**3,'checked_at':'2026-12-28T11:00:00+00:00'}
        try:
            with patch.object(netdisk.Client,'quota',return_value=q) as quota,patch.object(netdisk.Client,'connection_status',return_value={'ok':True}) as check,sync_playwright() as p:
                browser=p.chromium.launch(args=['--no-sandbox','--disable-dev-shm-usage'])
                def open_settings():
                    ctx=browser.new_context(viewport={'width':1280,'height':850})
                    assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                    page=ctx.new_page();page.goto(url+'/',wait_until='domcontentloaded')
                    if not page.locator('[data-setting="netdisk"]').is_visible():page.locator('#settingsNav').click()
                    page.locator('[data-setting="netdisk"]').click()
                    card=page.locator('.netdiskConnectionCard')
                    card.get_by_text('连接正常',exact=True).wait_for()
                    return ctx,page,card
                ctx,page,card=open_settings()
                card.get_by_text('尚未查询容量，点击刷新读取',exact=True).wait_for()
                assert quota.call_count==0 and check.call_count>=1
                card.get_by_role('button',name='刷新',exact=True).click()
                card.get_by_text('512 GB',exact=True).wait_for()
                assert quota.call_count==1
                original=card.locator('.netdiskCapacityStatus').inner_text()
                ctx.close()
                ctx,page,card=open_settings()
                card.get_by_text('512 GB',exact=True).wait_for()
                assert card.locator('.netdiskCapacityStatus').inner_text()==original
                assert quota.call_count==1
                quota.side_effect=netdisk.core.SyncError('模拟失败')
                card.get_by_role('button',name='刷新',exact=True).click()
                card.locator('.netdiskCapacityStatus').get_by_text('刷新失败',exact=False).wait_for()
                assert card.locator('.netdiskCapacityStatus').inner_text().endswith(original)
                assert quota.call_count==2
                ctx.close()
                browser.close()
        finally:
            server.shutdown();server.server_close()

if __name__=='__main__':main()
