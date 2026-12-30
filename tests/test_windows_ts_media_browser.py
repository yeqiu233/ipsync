"""Exercise the Windows WebView branch in Chromium with real FTP TS media."""
import os,shutil
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright,expect
import test_webui
from test_nas_protocols import call,ftp_server,make_config
from test_windows_ts_media import synthetic
import server_storage as ss
import media_compat

def main():
    case=test_webui.WebTests();case.setUp()
    try:
        root=case.data/'nas';root.mkdir();source=root/'sample.ts'
        binary=shutil.which('ffmpeg') or media_compat.executable(case.data,True)
        synthetic(binary,source)
        with ftp_server(root) as port:
            ident=call(case,'/api/server-connections',{'action':'save','config':make_config('ftp',port)})['id']
            def route(r):
                u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
                if r.request.method=='POST':response=case.post(path,r.request.post_data_json)
                else:
                    import requests
                    headers={k:v for k,v in r.request.headers.items() if k.lower()=='range'}
                    response=requests.get(case.url+path,auth=case.auth,headers=headers,timeout=20)
                r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=os.getenv('IPSYNC_CHROMIUM') or shutil.which('chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
                page=browser.new_page(viewport={'width':1280,'height':800})
                page.add_init_script("Object.defineProperty(window,'ipSyncDesktopNavigation',{value:true});const cp=HTMLMediaElement.prototype.canPlayType;HTMLMediaElement.prototype.canPlayType=function(m){return m==='video/mp2t'?'':cp.call(this,m);};")
                requests_seen=[]
                page.on('request',lambda r:requests_seen.append(r.post_data_json) if r.method=='POST' and r.url.endswith('/api/storage/compatible') else None)
                page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
                page.wait_for_function("()=>typeof cfg!=='undefined'&&cfg")
                page.evaluate("()=>saveSystemPreference('videoDefaultQuality','original')")
                page.evaluate("([id,size])=>fmMediaPreview({name:'sample.ts',path:'sample.ts',size,directory:false},{service:'server',profile_id:id})",[ident,source.stat().st_size])
                dialog=page.locator('dialog.fmMediaDialog[open]')
                page.wait_for_function("()=>document.querySelector('dialog.fmMediaDialog video')?.readyState>=1",timeout=20000)
                expect(dialog.locator('.fmMediaStatus')).to_contain_text('快速转封装')
                assert [r['method'] for r in requests_seen if r.get('action')=='prepare']==['fast'],requests_seen
                expect(dialog.get_by_role('button',name='切换兼容播放',exact=True)).to_be_visible()
                assert dialog.locator('video').evaluate('v=>v.videoWidth')==160
                dialog.evaluate('d=>d.close()')
                browser.close()
            ss.clear_manual_pool(case.console,close=True)
    finally:case.console.stop.set();case.doCleanups()
    print('Windows original TS selects fast remux and plays real FTP TS in Chromium')
if __name__=='__main__':main()
