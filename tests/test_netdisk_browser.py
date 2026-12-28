"""Exercise the real netdisk settings page and direct-drive file dialog."""
from pathlib import Path
from contextlib import contextmanager
from types import SimpleNamespace
import subprocess
import struct
import media_compat
import imageio_ffmpeg
import media_preview
import tempfile
import threading
from http.server import ThreadingHTTPServer
from unittest.mock import patch
from playwright.sync_api import sync_playwright
import webui
import netdisk
import netdisk_auth
import storage_manager
import re
import yaml

ROOT=Path(__file__).resolve().parents[1]

def main():
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp)
        cfg=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'))
        cfg['tasks']=[];cfg['dns_tasks']=[]
        source=data/'config.yaml';source.write_text(yaml.safe_dump(cfg,allow_unicode=True),encoding='utf-8')
        console=webui.Console(source,data)
        server=ThreadingHTTPServer(('127.0.0.1',0),webui.make_handler(console,'admin','test-password-long'))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        url='http://127.0.0.1:'+str(server.server_port)
        files=[{'name':'原文件.txt','path':'原文件.txt','id':'101','directory':False,'size':3,'modified':None}]
        def list_files(client,path):
            return [x for x in files if x['path'].rpartition('/')[0]==path]
        def mkdir(client,path):
            files.append({'name':path.rsplit('/',1)[-1],'path':path,'id':'102','directory':True,'size':None,'modified':None})
        def mutate(client,action,p,item_id,target=None):
            for i,row in enumerate(files):
                if row['id']==item_id and row['path']==p:
                    if action=='delete':files.pop(i)
                    else:files[i]={**row,'path':target,'name':target.rsplit('/',1)[-1]}
                    return {'submitted':True}
            raise AssertionError('unexpected mutation')
        def download(client,path,item_id=None):
            assert any(x['path']==path and x['id']==item_id and not x['directory'] for x in files)
            payload=storage_manager.DownloadPayload();payload.file.write(b'abc')
            return payload.finish(),path.rsplit('/',1)[-1]
        def stream_download(client,row,write,limit=float('inf'),*,stop=lambda:False):
            assert any(x['path']==row['path'] and x['id']==row['id'] and not x['directory'] for x in files)
            assert limit>=3 and not stop()
            write(b'abc');return 3
        def login_start(flow):
            assert flow.provider=='quark'
            flow.state='waiting';flow.qr_content='https://su.quark.cn/4_eMHBJ?token=mock-challenge'
        def login_poll(flow):
            if flow.state=='waiting':flow.state='scanned';return
            flow.credential='__pus=test-secret-token';flow.state='ready';flow.image=None
        def password_start(flow):
            flow.state='password'
            flow.password_key='MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQCw++XkVzCAwt2B52M0Bya1hGJmnrYnANVstPEqaHeqKx3Oq7aRuunWjpHzRJCvHW5eQUFTHS/8B67ypS/v4yf/8iXEhFn+11seOCrq05unSk2YRPVpJOlLx0OxC7kut81Esjq9Et8Bj2uK7CGnAvbMnBVxg8iE7YsxCxoC18JIYQIDAQAB'
        def password_submit(flow,request):
            assert re.fullmatch(r'[0-9a-f]{256}',request['username_cipher'])
            assert re.fullmatch(r'[0-9a-f]{256}',request['password_cipher'])
            assert 'test-plain-password' not in str(request) and 'test-plain-account' not in str(request)
            flow.state='ready';flow.credential='SSON=encrypted-login-session'
        def openlist_refresh(client):
            assert client.cfg['refresh_token']=='mock-refresh-token'
            client.cfg.update(credential='mock-access-token',refresh_token='rotated-refresh-token',expires_at=0)
            return client.cfg
        def quota(client):
            return {'total_bytes':2*1024**4,'used_bytes':512*1024**3,'free_bytes':1536*1024**3,'checked_at':'2026-12-28T11:00:00+00:00'}
        try:
            with patch.object(netdisk.Client,'quota',quota),patch.object(netdisk_auth.Flow,'start',login_start),patch.object(netdisk_auth.Flow,'poll',login_poll),patch.object(netdisk_auth.Flow,'start_password',password_start),patch.object(netdisk_auth.Flow,'submit_password',password_submit),patch.object(netdisk.Client,'refresh_openlist',openlist_refresh),patch.object(netdisk.Client,'list',list_files),patch.object(netdisk.Client,'mkdir',mkdir),patch.object(netdisk.Client,'mutate',mutate),patch.object(netdisk.Client,'download',download),patch.object(netdisk.Client,'stream_download',stream_download),sync_playwright() as p:
                options={'args':['--no-sandbox','--disable-dev-shm-usage']}
                if not Path(p.chromium.executable_path).exists() and Path('/usr/lib/chromium/chromium').exists():options['executable_path']='/usr/bin/chromium'
                browser=p.chromium.launch(**options)
                ctx=browser.new_context(viewport={'width':1280,'height':850})
                assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                page=ctx.new_page();errors=[];layout_errors=[];page.on('pageerror',lambda exc:errors.append(str(exc)));page.on('console',lambda msg:layout_errors.append(msg.text) if '界面布局失败' in msg.text or '当前页面没有有效布局规则' in msg.text else None)
                quota_requests=[]
                page.on('request',lambda req:quota_requests.append(req.post_data_json['id']) if req.url.endswith('/api/netdisk') and req.method=='POST' and req.post_data_json.get('action')=='quota' else None)
                def assert_no_quota(since):
                    # Rendering, resize and settings navigation must not enqueue quota calls.
                    page.wait_for_timeout(300)
                    assert len(quota_requests)==since,quota_requests
                page.goto(url+'/',wait_until='domcontentloaded')
                if not page.locator('[data-setting="netdisk"]').is_visible():
                    page.locator('#settingsNav').click()
                page.locator('[data-setting="netdisk"]').click()
                page.locator('#netdiskTool').wait_for(state='visible')
                assert page.locator('#netdiskRefreshAll svg').count()==1
                assert page.locator('#netdiskRefreshAll').inner_text()=='刷新容量'
                page.wait_for_function("() => (document.body.dataset.spacingActive==='settingNetdisk')")
                assert not layout_errors,layout_errors
                assert page.locator('#settingsNavChildren [data-setting]').evaluate_all('a=>a.map(b=>b.dataset.setting)')[:3]==['webdav','netdisk','github']
                page.locator('#netdiskAdd').click()
                dlg=page.locator('dialog[open].netdiskDialog')
                assert not dlg.get_by_text('下载授权助手').count()
                assert dlg.get_by_role('button',name='保存连接',exact=True).is_disabled()
                # The real QR SVG renderer runs locally for Quark, and cancel
                # discards the server-side temporary state before a new login.
                assert dlg.locator('.netdiskOpenlistPanel').is_visible()
                assert dlg.locator('.netdiskOpenlistPanel a').get_attribute('href').startswith('https://api.oplist.org/#')
                dlg.get_by_role('button',name='夸克网盘',exact=True).click()
                dlg.get_by_role('button',name='扫码登录',exact=True).click()
                dlg.locator('.netdiskQrImage svg path').wait_for(state='attached')
                assert dlg.get_by_role('button',name='保存连接',exact=True).is_disabled()
                dlg.get_by_role('button',name='取消登录',exact=True).click()
                dlg.get_by_text('已取消登录。',exact=True).wait_for()
                dlg.get_by_role('button',name='百度网盘',exact=True).click()
                assert not dlg.get_by_role('button',name='扫码登录',exact=True).is_visible()
                dlg.locator('.netdiskForm select').nth(1).select_option('cookie')
                assert not dlg.get_by_role('button',name='扫码登录',exact=True).is_visible()
                assert dlg.locator('.netdiskManualAuth input').is_visible()
                dlg.get_by_role('button',name='天翼云盘',exact=True).click()
                assert not dlg.get_by_role('button',name='扫码登录',exact=True).is_visible()
                assert dlg.locator('.netdiskPasswordPanel').is_visible()
                dlg.get_by_role('button',name='夸克网盘',exact=True).click()
                dlg.get_by_role('button',name='扫码登录',exact=True).click()
                dlg.locator('.netdiskQrImage svg path').wait_for(state='attached')
                dlg.get_by_text('登录已确认，网盘连接验证成功。请保存连接。',exact=True).wait_for()
                assert dlg.get_by_role('button',name='保存连接',exact=True).is_enabled()
                dlg.get_by_role('button',name='保存连接',exact=True).click()
                page.locator('#netdiskConnections').get_by_text('夸克网盘',exact=True).wait_for()
                assert 'test-secret-token' not in page.locator('#netdiskConnections').inner_text()
                card=page.locator('.netdiskConnectionCard[data-provider=quark]')
                card.get_by_text('尚未查询容量，点击刷新读取',exact=True).wait_for()
                assert_no_quota(0)
                card.get_by_role('button',name='刷新',exact=True).click()
                card.get_by_text('512 GB',exact=True).wait_for()
                assert len(quota_requests)==1
                assert card.locator('progress').evaluate('p=>p.value')==25
                assert '2 TB' in card.inner_text() and '1.5 TB' in card.inner_text()
                card.get_by_role('button',name='查看 Cookie',exact=True).click()
                cred=page.locator('dialog[open].netdiskCredentialDialog')
                assert not cred.locator('textarea').count()
                cred.get_by_role('button',name='显示凭据',exact=True).click()
                cookie=cred.get_by_label('网页 Cookie',exact=True)
                cookie.wait_for()
                assert cookie.input_value()=='__pus=test-secret-token'
                cred.get_by_role('button',name='隐藏凭据',exact=True).click()
                assert not cred.locator('textarea').count()
                cred.get_by_role('button',name='关闭',exact=True).last.click()
                assert 'test-secret-token' not in card.inner_text()
                saved=next(iter(netdisk.records(console).values()))
                assert saved['auth_mode']=='cookie' and saved['user_agent']==netdisk_auth.UA
                # The settings shortcut now opens the real file-manager window,
                # with the saved provider visible alongside all storage types.
                page.locator('#netdiskConnections').get_by_role('button',name='打开文件',exact=True).click()
                page.wait_for_function("() => (window.fmState?.scope?.service==='netdisk'&&window.fmState.ready)")
                assert page.locator('#filesView').is_visible()
                assert not page.locator('dialog.netdiskFilesDialog').count()
                assert page.locator('#fmConnectionTypes button').count()==5
                assert page.locator('#fmConnectionCurrentName').inner_text()=='网盘 · 夸克网盘'
                win=page.locator('.fmWindow.fmFocused')
                win.get_by_text('原文件.txt',exact=True).wait_for()
                # Decode a synthetic clip in Chromium via the real native-netdisk
                # video player, with provider range responses, not a full download.
                fixture=data/'test-clip.webm'
                subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(),'-hide_banner','-loglevel','error',
                                '-f','lavfi','-i','testsrc2=size=160x120:rate=12','-t','2',
                                '-c:v','libvpx','-b:v','160k',str(fixture)],check=True,timeout=30)
                video_bytes=fixture.read_bytes()
                movie={'name':'测试视频.webm','path':'测试视频.webm','id':'901','directory':False,'size':len(video_bytes),'modified':None}
                files.append(movie);ranges=[]
                @contextmanager
                def native_range(client,row,range_header=None,**kwargs):
                    assert row['id']=='901'
                    ranges.append(range_header)
                    total=len(video_bytes)
                    a,b=media_preview.bounds(media_preview.parse_range(range_header),total) if range_header else (0,total-1)
                    raw=video_bytes[a:b+1]
                    headers={'Content-Length':str(len(raw)),'Content-Type':'video/webm','Accept-Ranges':'bytes'}
                    if range_header:headers['Content-Range']=f'bytes {a}-{b}/{total}'
                    yield SimpleNamespace(status_code=206 if range_header else 200,headers=headers,iter_content=lambda n:iter([raw])),'https://drive.quark.cn/object'
                with patch.object(netdisk.Client,'browser_download_url',return_value=None),patch.object(netdisk.Client,'open_download_response',native_range):
                    win.locator('[data-fm-id=fmReload]').click()
                    win.get_by_text('测试视频.webm',exact=True).click()
                    viewer=page.locator('dialog[open].fmMediaDialog')
                    player=viewer.locator('video')
                    page.wait_for_function("()=>{const v=document.querySelector('dialog[open].fmMediaDialog video');return v&&v.readyState>=1&&v.duration>1.5}",timeout=20000)
                    assert viewer.locator('select option[value=direct]').is_enabled()
                    assert viewer.locator('select option[value=openlist]').is_disabled()
                    viewer.locator('.fmMediaStatus').filter(has_text='IP Sync 中转').wait_for()
                    player.evaluate('v=>{v.currentTime=1.5}')
                    page.wait_for_function("()=>{const v=document.querySelector('dialog[open].fmMediaDialog video');return v&&!v.seeking&&Math.abs(v.currentTime-1.5)<.1}")
                    assert any(x and x.startswith('bytes=') for x in ranges),ranges
                    viewer.evaluate('d=>d.close()')
                files.remove(movie)
                win.locator('[data-fm-id=fmReload]').click()
                win.get_by_text('测试视频.webm',exact=True).wait_for(state='hidden')
                # >2GiB synthetic native video: select live compatibility in the
                # real player and decode frames without staging the source.
                big=data/'large-clip.mp4';binary=imageio_ffmpeg.get_ffmpeg_exe()
                subprocess.run([binary,'-hide_banner','-loglevel','error','-f','lavfi','-i',
                                'testsrc2=size=160x120:rate=10','-t','3','-c:v','mpeg4','-movflags','+faststart',str(big)],check=True,timeout=30)
                total=2*1024**3+1024**2;start=big.stat().st_size
                with big.open('ab') as f:
                    f.write(struct.pack('>I4s',total-start,b'free'));f.truncate(total)
                bigrow={'name':'大文件.mp4','path':'大文件.mp4','id':'902','directory':False,'size':total,'modified':None}
                files.append(bigrow)
                @contextmanager
                def large_range(client,row,range_header=None,**kw):
                    assert row['id']=='902'
                    a,b=media_preview.bounds(media_preview.parse_range(range_header),total) if range_header else (0,total-1)
                    headers={'Content-Length':str(b-a+1),'Content-Type':'video/mp4','Accept-Ranges':'bytes'}
                    if range_header:headers['Content-Range']=f'bytes {a}-{b}/{total}'
                    def chunks(n):
                        with big.open('rb') as f:
                            f.seek(a);remaining=b-a+1
                            while remaining:
                                chunk=f.read(min(remaining,n));remaining-=len(chunk)
                                assert chunk
                                yield chunk
                    yield SimpleNamespace(status_code=206 if range_header else 200,headers=headers,iter_content=chunks),'https://drive.quark.cn/object'
                page.evaluate("localStorage.setItem('ipsync.mediaPlaybackMode','relay')")
                with patch.object(netdisk.Client,'open_download_response',large_range),patch.object(media_compat,'executable',return_value=binary):
                    win.locator('[data-fm-id=fmReload]').click()
                    win.get_by_text('大文件.mp4',exact=True).click()
                    viewer=page.locator('dialog[open].fmMediaDialog')
                    viewer.get_by_role('button',name='兼容播放',exact=True).click()
                    page.wait_for_function("()=>document.querySelector('dialog[open].fmMediaDialog video')?.getAttribute('src')?.startsWith('/api/storage/compatible/')",timeout=20000)
                    player=viewer.locator('video')
                    player.evaluate('v=>{v.muted=true;v.play().catch(()=>{})}')
                    page.wait_for_function("()=>{const v=document.querySelector('dialog[open].fmMediaDialog video');return v&&v.readyState>=2&&v.videoWidth>0&&v.currentTime>.1}",timeout=25000)
                    viewer.locator('.fmMediaStatus').filter(has_text='流式兼容').wait_for()
                    viewer.evaluate('d=>d.close()')
                page.evaluate("localStorage.removeItem('ipsync.mediaPlaybackMode')")
                files.remove(bigrow)
                win.locator('[data-fm-id=fmReload]').click()
                win.get_by_text('大文件.mp4',exact=True).wait_for(state='hidden')
                win.get_by_text('原文件.txt',exact=True).click(button='right')
                menu=page.locator('.fmContextMenu')
                menu.wait_for()
                assert menu.get_by_role('menuitem',name='刷新',exact=True).count()==1
                assert not menu.get_by_role('menuitem',name='存储容量',exact=True).count()
                page.keyboard.press('Escape')
                win.get_by_label('选择 原文件.txt',exact=True).uncheck()
                assert_no_quota(1)
                assert win.locator('[data-fm-id=fmUpload]').is_enabled()
                assert win.locator('[data-fm-id=fmNewFile]').is_enabled()
                assert win.locator('[data-fm-id=fmLimit]').inner_text()==''
                assert win.locator('[data-fm-id=fmSearchScope]').is_enabled()
                assert win.locator('[data-fm-id=fmCopy]').is_disabled()
                win.locator('[data-fm-id=fmNewFolder]').click()
                prompt=page.locator('dialog[open].decisionDialog');prompt.locator('input').fill('新目录');prompt.get_by_role('button',name='创建',exact=True).click()
                win.get_by_text('新目录',exact=True).wait_for()
                win.get_by_label('选择 原文件.txt',exact=True).check()
                assert win.locator('[data-fm-id=fmCopy]').is_enabled()
                assert win.locator('[data-fm-id=fmShare]').is_enabled()
                win.locator('[data-fm-id=fmRename]').click()
                prompt=page.locator('dialog[open].decisionDialog');prompt.locator('input').fill('新名字');prompt.get_by_role('button',name='继续',exact=True).click()
                page.locator('dialog[open].decisionDialog').get_by_role('button',name='重命名',exact=True).click()
                win.get_by_text('新名字',exact=True).wait_for()
                win.get_by_label('选择 新名字',exact=True).check()
                win.locator('[data-fm-id=fmMove]').click()
                move=page.locator('dialog[open].fmLocalMoveDialog')
                move.get_by_text('新目录',exact=True).click()
                move.get_by_role('button',name='移动到此处',exact=True).click()
                page.locator('dialog[open].decisionDialog').get_by_role('button',name='移动',exact=True).click()
                win.get_by_text('新名字',exact=True).wait_for(state='hidden')
                win.get_by_text('新目录',exact=True).click()
                win.get_by_text('新名字',exact=True).wait_for()
                win.get_by_label('选择 新名字',exact=True).check()
                with page.expect_download() as got:
                    win.locator('[data-fm-id=fmDownload]').click()
                assert got.value.suggested_filename=='新名字'
                # Download does not alter the selection; wait for window to settle.
                page.wait_for_function("() => (!window.fmState.busy)")
                win.locator('[data-fm-id=fmDelete]').click()
                deleteDlg=page.locator('dialog[open].fmDeleteDialog')
                deleteDlg.get_by_text('直接删除',exact=True).click()
                deleteDlg.get_by_role('button',name='直接删除',exact=True).click()
                win.get_by_text('新名字',exact=True).wait_for(state='hidden')
                assert not any(x['id']=='101' for x in files)
                # Every unified-sync editor must offer the saved native account
                # and browse real provider-side directories on either endpoint.
                # Do not start a scheduled task from the UI smoke test.
                for view in ('unifiedArchiveView','unifiedOnewayView','unifiedTwowayView'):
                    nav=page.locator('[data-view="'+view+'"]')
                    if not nav.is_visible():page.locator('#unifiedSidebarNav').click()
                    nav.click()
                    page.locator('#unifiedView').wait_for(state='visible')
                    if not page.locator('#unifiedAdd').is_visible():page.locator('#unifiedTaskManage').click()
                    page.locator('#unifiedAdd').click()
                    editor=page.locator('dialog[open].unifiedDialog').last
                    cards=editor.locator('.unifiedEndpointForm')
                    for side in (0,1):
                        end=cards.nth(side)
                        end.locator('select').nth(0).select_option('netdisk')
                        connection=end.locator('select').nth(1)
                        assert connection.locator('option:checked').inner_text()=='夸克网盘'
                        end.get_by_role('button',name='浏览',exact=True).click()
                        picker=page.locator('dialog[open].sharedFilePicker')
                        picker.get_by_text('新目录',exact=True).wait_for()
                        if view=='unifiedArchiveView' and side==1:
                            picker.get_by_text('新目录',exact=True).dblclick()
                            picker.get_by_role('button',name='选择上传目录',exact=True).click()
                        else:
                            picker.get_by_label('选择 新目录',exact=True).check()
                            picker.get_by_role('button',name='确认选择',exact=True).click()
                        assert end.locator('.unifiedPathRow input').input_value()=='新目录'
                    editor.evaluate('d=>d.close()')
                    editor.wait_for(state='hidden')
                # Return to the real settings page without triggering the former layout error.
                if not page.locator('[data-setting="netdisk"]').is_visible():
                    page.locator('#settingsNav').click()
                page.locator('[data-setting="netdisk"]').click()
                page.locator('#netdiskTool').wait_for(state='visible')
                page.wait_for_function("() => (document.body.dataset.spacingActive==='settingNetdisk')")
                page.locator('.netdiskConnectionCard[data-provider=quark]').get_by_text('512 GB',exact=True).wait_for()
                assert_no_quota(1)
                # Default Baidu OpenList flow: a public refresh token is
                # entered once; neither access nor refresh token appears in the listing.
                page.locator('#netdiskAdd').click()
                dlg=page.locator('dialog[open].netdiskDialog')
                dlg.locator('.netdiskForm input').first.fill('百度公共授权')
                dlg.locator('.netdiskOpenlistPanel input').fill('mock-refresh-token')
                dlg.get_by_role('button',name='保存连接',exact=True).click()
                page.locator('#netdiskConnections').get_by_text('百度公共授权',exact=True).wait_for()
                entry=next(x for x in netdisk.records(console).values() if x['label']=='百度公共授权')
                assert entry['auth_mode']=='openlist' and entry['refresh_token']=='rotated-refresh-token'
                assert 'mock-access-token' not in page.locator('#netdiskConnections').inner_text()
                card=page.locator('.netdiskConnectionCard[data-provider=baidu]')
                card.get_by_role('button',name='查看令牌',exact=True).click()
                cred=page.locator('dialog[open].netdiskCredentialDialog')
                cred.get_by_role('button',name='显示凭据',exact=True).click()
                cred.get_by_label('Access Token',exact=True).wait_for()
                assert cred.get_by_label('Access Token',exact=True).input_value()=='mock-access-token'
                assert cred.get_by_label('Refresh Token',exact=True).input_value()=='rotated-refresh-token'
                assert not cred.get_by_label('网页 Cookie',exact=True).count()
                cred.get_by_role('button',name='关闭',exact=True).last.click()
                card=page.locator('.netdiskConnectionCard[data-provider=baidu]')
                summary=card.locator('.netdiskCardMore summary')
                rect=summary.bounding_box();other=card.get_by_role('button',name='查看令牌',exact=True).bounding_box()
                assert abs(rect['y']-other['y'])<2 and abs(rect['height']-other['height'])<2,(rect,other)
                summary.click();card.locator('.netdiskCardMoreMenu').get_by_role('button',name='查看 Cookie',exact=True).click()
                cred=page.locator('dialog[open].netdiskCredentialDialog')
                assert cred.get_by_role('button',name='显示凭据',exact=True).is_disabled()
                assert '尚未保存网页 Cookie' in cred.inner_text()
                cred.get_by_label('补充网页 Cookie').fill('BDUSS=web-secret; STOKEN=web-token')
                cred.get_by_role('button',name='验证并保存 Cookie',exact=True).click()
                cred.get_by_text('网页 Cookie 已保存，点击显示凭据即可查看。',exact=True).wait_for()
                cred.get_by_role('button',name='显示凭据',exact=True).click()
                cred.get_by_label('网页 Cookie',exact=True).wait_for()
                assert cred.get_by_label('网页 Cookie',exact=True).input_value()=='BDUSS=web-secret; STOKEN=web-token'
                assert not cred.get_by_label('Access Token',exact=True).count()
                cred.get_by_role('button',name='关闭',exact=True).last.click()
                assert 'web-secret' not in page.locator('#netdiskConnections').inner_text()
                # Real JSEncrypt browser entry point; only RSA ciphertext
                # reaches the server, not the account or password.
                page.locator('#netdiskAdd').click()
                dlg=page.locator('dialog[open].netdiskDialog')
                dlg.get_by_role('button',name='天翼云盘',exact=True).click()
                dlg.locator('.netdiskPasswordPanel input').first.fill('test-plain-account')
                dlg.locator('.netdiskPasswordPanel input').nth(1).fill('test-plain-password')
                dlg.get_by_role('button',name='登录并获取登录态',exact=True).click()
                dlg.get_by_text('登录已确认，网盘连接验证成功。请保存连接。',exact=True).wait_for()
                assert dlg.locator('.netdiskPasswordPanel input').first.input_value()==''
                assert dlg.locator('.netdiskPasswordPanel input').nth(1).input_value()==''
                dlg.get_by_role('button',name='保存连接',exact=True).click()
                page.locator('#netdiskConnections').get_by_text('天翼云盘',exact=True).wait_for()
                assert not any('test-plain' in str(x) for x in netdisk.records(console).values())
                assert page.locator('.netdiskConnectionCard').count()==3
                page.wait_for_function("() => [...document.querySelectorAll('.netdiskConnectionCard img')].every(i=>i.complete&&i.naturalWidth>0)")
                assert_no_quota(1)
                page.locator('#netdiskRefreshAll').click()
                page.wait_for_function("() => [...document.querySelectorAll('.netdiskConnectionCard progress')].every(p=>p.value===25)")
                assert len(quota_requests)==4
                # The page title is another explicit settings refresh action.
                with page.expect_request(lambda req:req.url.endswith('/api/netdisk') and req.method=='POST' and req.post_data_json.get('action')=='quota'):
                    page.locator('#settingsOverviewRefresh').click()
                page.wait_for_function("() => document.getElementById('netdiskRefreshAll').getAttribute('aria-busy')==='false'")
                assert len(quota_requests)==7
                page.set_viewport_size({'width':390,'height':845})
                page.wait_for_function("() => [...document.querySelectorAll('.netdiskConnectionCard')].every(c=>c.getBoundingClientRect().width<=390)")
                page.set_viewport_size({'width':1280,'height':850})
                page.locator('[data-view="filesView"]').click()
                page.locator('#fmNetdisk').wait_for(state='visible')
                page.locator('#fmNetdisk').click()
                page.locator('#fmConnectionPickerMenu').wait_for(state='visible')
                assert page.locator('#fmConnectionTypes button').last.locator('span').inner_text()=='网盘'
                assert page.locator('#fmConnectionTypes button').last.locator('small').inner_text()=='3'
                page.locator('#fmConnectionPickerMenu').get_by_text('百度公共授权',exact=True).click()
                page.wait_for_function("() => (window.fmState?.scope?.service==='netdisk'&&window.fmState.ready)")
                assert '百度公共授权' in page.locator('#fmConnectionCurrentName').inner_text()
                # Pagination must not truncate the shared file-manager connection list.
                for i in range(22):
                    netdisk.manage(console,{'action':'save','config':{'provider':'quark','root':'0','label':f'分页测试 {i:02d}','credential':f'__pus=page-fixture-{i}'}})
                page.set_viewport_size({'width':1920,'height':1080})
                if not page.locator('[data-setting="netdisk"]').is_visible():
                    page.locator('#settingsNav').click()
                page.locator('[data-setting="netdisk"]').click()
                page.locator('#netdiskTool').wait_for(state='visible')
                page.wait_for_function("() => document.querySelectorAll('.netdiskConnectionCard').length===12")
                page.wait_for_function("() => getComputedStyle(document.querySelector('#netdiskConnections')).gridTemplateColumns.split(/\\s+/).length===4")
                cards=page.locator('.netdiskConnectionCard')
                first=cards.evaluate_all("a=>a.map(x=>x.dataset.netdiskId)")
                coords=cards.evaluate_all("a=>a.map(x=>({x:Math.round(x.getBoundingClientRect().x),y:Math.round(x.getBoundingClientRect().y)}))")
                assert len({c['x'] for c in coords})==4 and len({c['y'] for c in coords})==3,coords
                assert page.locator('#netdiskPageNumber').inner_text()=='1 / 3'
                assert page.locator('#netdiskPrev').is_disabled()
                assert_no_quota(7)
                page.wait_for_function("() => {const f=document.querySelector('#netdiskPager').getBoundingClientRect();return f.bottom<=innerHeight-3&&f.bottom>=innerHeight-10}")
                assert page.locator('main').evaluate("m=>getComputedStyle(m).paddingBottom")=='3px'
                initial_width=cards.first.bounding_box()['width']
                page.locator('#netdiskNext').click()
                page.wait_for_function("() => document.querySelector('#netdiskPageNumber').textContent==='2 / 3'")
                second=cards.evaluate_all("a=>a.map(x=>x.dataset.netdiskId)")
                assert len(second)==12 and not set(first)&set(second)
                assert_no_quota(7)
                page.locator('#netdiskNext').click()
                page.wait_for_function("() => document.querySelectorAll('.netdiskConnectionCard').length===1")
                assert page.locator('#netdiskPageNumber').inner_text()=='3 / 3'
                assert page.locator('#netdiskNext').is_disabled()
                assert abs(cards.first.bounding_box()['width']-initial_width)<2
                assert not set(cards.evaluate_all("a=>a.map(x=>x.dataset.netdiskId)"))&(set(first)|set(second))
                # Deleting the final account clamps the page to the previous page.
                cards.first.locator('summary').click()
                cards.first.get_by_role('button',name='移除连接',exact=True).click()
                page.locator('dialog[open].decisionDialog').get_by_role('button',name='移除',exact=True).click()
                page.wait_for_function("() => document.querySelector('#netdiskPageNumber').textContent==='2 / 2'")
                assert cards.count()==12
                page.locator('#netdiskPrev').click()
                page.wait_for_function("() => document.querySelector('#netdiskPageNumber').textContent==='1 / 2'")
                assert cards.evaluate_all("a=>a.map(x=>x.dataset.netdiskId)")==first
                page.set_viewport_size({'width':390,'height':845})
                page.wait_for_function("() => document.querySelectorAll('.netdiskConnectionCard').length===3")
                assert page.locator('#netdiskPageNumber').inner_text()=='1 / 8'
                page.locator('#netdiskNext').click()
                assert cards.count()==3
                assert_no_quota(7)
                assert not layout_errors,layout_errors
                assert not errors,errors
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close()

if __name__=='__main__':main()
