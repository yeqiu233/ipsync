"""Click the real file manager's new-file button through the actual HTTP handler."""
from pathlib import Path
from urllib.parse import urlsplit, unquote, quote
import os, sys, threading, xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from playwright.sync_api import sync_playwright
from test_webui import WebTests

class DavFixture(BaseHTTPRequestHandler):
    objects={}
    writes=[]
    def log_message(self,*args):pass
    def reply(self,status,data=b'',headers=None):
        self.send_response(status)
        for k,v in (headers or {}).items():self.send_header(k,v)
        self.send_header('Content-Length',str(len(data)));self.end_headers()
        if data:self.wfile.write(data)
    def do_PROPFIND(self):
        self.rfile.read(int(self.headers.get('Content-Length','0')))
        root=ET.Element('{DAV:}multistatus')
        for p,raw in [('/dav/',None),*sorted(self.objects.items())]:
            r=ET.SubElement(root,'{DAV:}response');ET.SubElement(r,'{DAV:}href').text=quote(p,safe='/')
            ps=ET.SubElement(r,'{DAV:}propstat');prop=ET.SubElement(ps,'{DAV:}prop')
            typ=ET.SubElement(prop,'{DAV:}resourcetype')
            if raw is None:ET.SubElement(typ,'{DAV:}collection')
            else:ET.SubElement(prop,'{DAV:}getcontentlength').text=str(len(raw))
            ET.SubElement(ps,'{DAV:}status').text='HTTP/1.1 200 OK'
        self.reply(207,ET.tostring(root),{'Content-Type':'application/xml'})
    def do_PUT(self):
        p=unquote(urlsplit(self.path).path);n=self.headers.get('Content-Length')
        if n is None:return self.reply(411)
        if p in self.objects:return self.reply(412)
        self.writes.append((p,n,self.headers.get('If-None-Match')))
        self.objects[p]=self.rfile.read(int(n));self.reply(201)
    def do_GET(self):
        # Mimic a cloud-backed DAV server which never gives a download URL for an empty file.
        p=unquote(self.path)
        if p not in self.objects:return self.reply(404)
        if not self.objects[p]:return self.reply(403)
        self.reply(200,self.objects[p])

def main():
    case=WebTests();case.setUp()
    dav=ThreadingHTTPServer(('127.0.0.1',0),DavFixture)
    threading.Thread(target=dav.serve_forever,daemon=True).start()
    local=case.data/'local-tables';local.mkdir(exist_ok=True)
    orig=case.console.file_settings
    def file_settings(obj,service):
        cfg=orig(obj,service)
        if service=='webdav':cfg.update(url=f'http://127.0.0.1:{dav.server_port}/dav',username='',password='',verify_ssl=True)
        return cfg
    calls=[]
    def route(r):
        u=urlsplit(r.request.url);path=u.path+('?' +u.query if u.query else '')
        obj=r.request.post_data_json if r.request.method=='POST' else None
        response=case.post(path,obj) if obj is not None else case.get(path)
        if path=='/api/storage/files' and (obj or {}).get('action')=='create':
            calls.append((obj,response.status_code,response.text))
            print('create API:',calls[-1],flush=True)
        r.fulfill(status=response.status_code,headers={k:v for k,v in response.headers.items() if k.lower() not in ('content-encoding','content-length','transfer-encoding','connection','server','date')},body=response.content)
    try:
        with patch.object(case.console,'file_settings',side_effect=file_settings),sync_playwright() as pw:
            browser=pw.chromium.launch(executable_path=os.environ.get('IPSYNC_CHROMIUM') or None,args=['--no-sandbox','--disable-dev-shm-usage'])
            page=browser.new_page(viewport={'width':1440,'height':900})
            errs=[];page.on('pageerror',lambda e:errs.append(str(e)))
            page.route('http://ipsync.test/**',route);page.goto('http://ipsync.test/',wait_until='domcontentloaded')
            page.locator('[data-view=filesView]').first.click()
            for service,selector,name in [('local','本地表格','local.txt'),('webdav','默认','ceshi.txt')]:
                if service=='webdav':page.locator('[data-fm-id="fmConnectionPickerToggle"]').first.click()
                page.locator('[data-fm-id="fmConnectionTypes"] .fmConnectionType').filter(has_text='本地' if service=='local' else 'WebDAV').first.click()
                page.locator('[data-fm-id="fmConnectionList"] .fmConnectionPick').filter(has_text=selector).first.click()
                new=page.locator('[data-fm-id="fmNewFile"]').first
                new.click()
                d=page.locator('.decisionDialog[open]');d.get_by_label('文件名称').fill(name);d.get_by_role('button',name='创建',exact=True).click()
                page.locator('.fmFileName').filter(has_text=name).first.wait_for(timeout=15000)
                print('created',service,name,flush=True)
            assert (local/'local.txt').read_bytes()==b''
            assert DavFixture.objects['/dav/ceshi.txt']==b'' and DavFixture.writes[-1]==('/dav/ceshi.txt','0','*')
            assert not errs,errs
            assert len(calls)==2 and all(c[1]==200 and c[0].get('empty') is True for c in calls)
            browser.close()
    finally:
        dav.shutdown();dav.server_close();case.doCleanups()
if __name__=='__main__':main()
