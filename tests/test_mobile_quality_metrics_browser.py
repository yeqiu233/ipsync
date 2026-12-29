"""Actual authenticated quality summary: three equal mobile cards, no clipping."""
from pathlib import Path
import copy
import os
import tempfile
import threading
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright
from webui import Console, make_handler
from test_mobile_content_browser import STATUS, QUALITY
import yaml

ROOT=Path(__file__).resolve().parents[1]
SCREENSHOTS=Path(os.environ.get('QUALITY_VISUAL_DIR','/tmp/ipsync-mobile-quality'))
CHECK="""() => {
 const cards=[...document.querySelectorAll('#qualityResults>.qualityMetrics>.qualityMetric')],rect=n=>n.getBoundingClientRect();
 const metrics=cards[0]?.parentElement,m=rect(metrics),errors=[];
 const boxes=cards.map(rect);
 for(const [i,card] of cards.entries()){
  const r=rect(card);
  for(const node of card.querySelectorAll('.qualityMetricLabel,.qualityMetricValue,.qualityMetricValue strong,.qualityMetricCaption')){
   if(!node.getClientRects().length)continue;
   const q=rect(node),cs=getComputedStyle(node);
   if(q.left<r.left-1||q.right>r.right+1||q.top<r.top-1||q.bottom>r.bottom+1||node.scrollHeight>node.clientHeight+2||node.scrollWidth>node.clientWidth+2||cs.textOverflow==='ellipsis')errors.push([i,node.className,node.textContent,node.scrollWidth,node.clientWidth,node.scrollHeight,node.clientHeight,{left:q.left,right:q.right,top:q.top,bottom:q.bottom}]);
  }
 }
 return {count:cards.length,columns:getComputedStyle(metrics).gridTemplateColumns,errors,
   boxes:boxes.map(r=>({left:r.left,right:r.right,top:r.top,bottom:r.bottom,width:r.width})),
   width:m.width,viewport:innerWidth,scrollWidth:document.scrollingElement.scrollWidth};
}"""

def verify(page,width,label):
    result=page.evaluate(CHECK)
    assert result['count']==3 and not result['errors'],(width,label,result)
    boxes=result['boxes'];assert max(b['width'] for b in boxes)-min(b['width'] for b in boxes)<=1,(width,label,result)
    assert max(b['top'] for b in boxes)-min(b['top'] for b in boxes)<=1,(width,label,result)
    assert max(b['bottom'] for b in boxes)-min(b['bottom'] for b in boxes)<=1,(width,label,result)
    assert all(boxes[i]['right']<=boxes[i+1]['left']+1 for i in (0,1)),(width,label,result)
    assert result['scrollWidth']<=width+1,(width,label,result)
    print(width,label,result['columns'],result['boxes'])

def main():
    SCREENSHOTS.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory() as temp:
        data=Path(temp);cfg=data/'config.yaml'
        config=yaml.safe_load((ROOT/'config.yaml').read_text(encoding='utf-8'));config['tasks']=[];config['dns_tasks']=[]
        cfg.write_text(yaml.safe_dump(config,allow_unicode=True),encoding='utf-8')
        console=Console(cfg,data);server=ThreadingHTTPServer(('127.0.0.1',0),make_handler(console,'admin','test-password-long'))
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        url='http://127.0.0.1:'+str(server.server_port)
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(args=['--no-sandbox','--disable-dev-shm-usage'])
                for width,height,scale in ((320,568,1.3),(379,729,1.2),(430,844,1),(844,390,1.2)):
                    fixture=copy.deepcopy(QUALITY)
                    snapshot=fixture['snapshots']['sample'];snapshot['country_count']=30
                    snapshot['countries'][0]['name']='美国'
                    ctx=browser.new_context(viewport={'width':width,'height':height},is_mobile=True,has_touch=True,device_scale_factor=1)
                    assert ctx.request.post(url+'/api/login',data={'username':'admin','password':'test-password-long'},headers={'X-Sync-Console':'1'}).ok
                    page=ctx.new_page()
                    page.route('**/api/status',lambda r:r.fulfill(json=STATUS))
                    page.route('**/api/quality-summary',lambda r:r.fulfill(json=fixture))
                    page.goto(url+'/',wait_until='domcontentloaded')
                    page.wait_for_function("()=>document.getElementById('autoSaveStatus')?.dataset.state==='saved'")
                    page.evaluate("scale=>document.documentElement.style.setProperty('--system-font-scale',String(scale))",scale)
                    page.locator('#systemQualityTab').click()
                    page.locator('.qualityMetric.leader .qualityMetricValue strong').wait_for()
                    page.wait_for_timeout(150)
                    verify(page,width,'美国')
                    page.locator('.qualityMetrics').screenshot(path=str(SCREENSHOTS/f'{width}-three-metrics.png'))
                    if width==379:page.screenshot(path=str(SCREENSHOTS/'379-quality-page.png'))
                    name='圣赫勒拿阿森松和特里斯坦达库尼亚群岛超长地区名称'
                    snapshot['countries'][0]['name']=name
                    page.locator('#qualityRead').click()
                    page.wait_for_function("name=>document.querySelector('.qualityMetric.leader .qualityMetricValue strong')?.textContent===name",arg=name)
                    verify(page,width,'long region')
                    page.locator('.qualityMetrics').screenshot(path=str(SCREENSHOTS/f'{width}-long-region.png'))
                    # Layout editor can still explicitly request a different column count.
                    page.evaluate("()=>spacingRefresh({'spacing.mobile.qualityMetrics.cardColumns':2})")
                    assert page.locator('.qualityMetrics').evaluate('n=>getComputedStyle(n).gridTemplateColumns.split(/ +/).length')==2
                    ctx.close()
                browser.close()
        finally:
            console.stop.set();server.shutdown();server.server_close();thread.join(timeout=3)
    print('Actual populated quality summary: equal three-card mobile row, long region text, custom columns passed.')

if __name__=='__main__':main()
