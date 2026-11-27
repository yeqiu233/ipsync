import tempfile
import unittest
from unittest.mock import Mock, patch
import yaml
import dns_sync as dns
import main as core
import webui
from test_v180_dns import config, task, record, ROOT, ZONE


def rr(value, ident, name='placeholder.example.com', kind='A', proxied=False):
    return dict(record(value, ident, proxied, kind), name=name)


class V1815(unittest.TestCase):
    def test_placeholder_in_all_and_selected_groups(self):
        zero=rr('0.0.0.0',1)
        mixed=rr('1.1.1.1',2)
        ipv6=rr('::',3,kind='AAAA')
        other=rr('8.8.8.8',4,name='other.example.com')
        with dns.Cloudflare(config()['cloudflare']) as cf:
            cf.pages=Mock(return_value=[zero,mixed,ipv6,other])
            result=dns.filtered_records(cf,ZONE,dns.record_filter({'mode':'all'}))
            self.assertIn(zero,result)
            self.assertEqual(len(result),4)
            chosen=dns.filtered_records(cf,ZONE,dns.record_filter({'mode':'selected','groups':[
                {'label':'keyword','enabled':True,'keywords':['PLACEHOLDER']},
                {'label':'exact','enabled':True,'names':['placeholder.example.com.']},
                {'label':'disabled','enabled':False,'names':['other.example.com']}]}))
            self.assertEqual(chosen,[zero,mixed,ipv6])
            self.assertEqual({r['type']:r['count'] for r in dns.display_groups(chosen)},{'A':2,'AAAA':1})
            self.assertEqual(cf.pages.call_count,2)
            for c in cf.pages.call_args_list:
                self.assertEqual(c.args,('/zones/'+ZONE+'/dns_records',{}))

    def test_exact_rrset_contains_zero_even_if_search_would_omit_it(self):
        zero=rr('0.0.0.0',1,proxied=True)
        valid=rr('1.1.1.1',2,proxied=True)
        with dns.Cloudflare(config()['cloudflare']) as cf:
            def api_pages(path,params):
                return [valid] if params else [zero,valid,rr('::',3,kind='AAAA'),rr('8.8.8.8',4,name='other.example.com')]
            cf.pages=Mock(side_effect=api_pages)
            self.assertEqual(cf.records(ZONE,'PLACEHOLDER.example.com.','A'),[zero,valid])
            group={'zone_id':ZONE,**dns.display_groups([zero,valid])[0]}
            zone,rows=dns.manual_group(cf,{ZONE:'example.com'},[{'id':ZONE,'name':'example.com','status':'active'}],group)
            self.assertEqual(rows,[zero,valid])
            dns.require_snapshot(group,rows)
            self.assertEqual(dns.manual_plan(group,rows,'edit_ip',zero['id'],'9.9.9.9')['patches'][0]['content'],'9.9.9.9')

    def test_pagination_total_count_overrides_short_first_page(self):
        with dns.Cloudflare(config()['cloudflare']) as cf:
            cf.request=Mock(side_effect=[
                {'result':[rr('1.1.1.1',1)],'result_info':{'total_count':2,'per_page':1}},
                {'result':[rr('0.0.0.0',2)],'result_info':{'total_count':2,'per_page':1}},
            ])
            self.assertEqual([r['content'] for r in cf.records(ZONE)],['1.1.1.1','0.0.0.0'])
            self.assertEqual([c.kwargs['params']['page'] for c in cf.request.call_args_list],[1,2])

    def test_incomplete_inventory_is_error_not_empty(self):
        with dns.Cloudflare(config()['cloudflare']) as cf:
            cf.request=Mock(side_effect=[
                {'result':[rr('1.1.1.1',1)],'result_info':{'total_count':2}},
                {'result':[],'result_info':{'total_count':2}},
            ])
            with self.assertRaisesRegex(core.SyncError,'分页返回不完整'):
                cf.records(ZONE)
            cf.request.reset_mock(side_effect=True)
            cf.request.side_effect=[{'result':[rr('0.0.0.0',1),rr('0.0.0.0',1)],'result_info':{'total_count':2}}]
            with self.assertRaisesRegex(core.SyncError,'记录 ID 异常或重复'):
                cf.records(ZONE)

    def test_console_catalog_and_details_include_zero(self):
        c=config();zero=rr('0.0.0.0',1)
        with tempfile.TemporaryDirectory() as d:
            console=webui.Console(ROOT/'config.yaml',d);console.managed.write_text(yaml.safe_dump(c))
            obj={'settings':webui.public_config(c)['cloudflare']}
            with patch.object(dns.Cloudflare,'zones',return_value=[{'id':ZONE,'name':'example.com','status':'active'}]),patch.object(dns.Cloudflare,'pages',return_value=[zero]),patch.object(dns.Cloudflare,'batch') as batch:
                for filt in ({'mode':'all'},{'mode':'selected','names':['placeholder.example.com']}):
                    result=console.dns_discover({**obj,'record_filter':filt},True)
                    self.assertEqual(result['errors'],[])
                    group=result['records'][0]
                    self.assertEqual((group['name'],group['count']),('placeholder.example.com',1))
                    detail=console.dns_record_details({**obj,'group':group})
                    self.assertEqual(detail['records'][0]['content'],'0.0.0.0')
                    self.assertEqual(detail['snapshot'],group['snapshot'])
                batch.assert_not_called()

    def test_no_selection_preserves_placeholder_and_counts_it(self):
        t=task(record_name='placeholder.example.com')
        selected={'ips':[],'read_rows':1,'eligible':0,'bad_dates':0,'from':'2026-11-24','to':'2026-11-26'}
        with patch.object(dns,'read_source',return_value=b''),patch.object(dns,'select_ips',return_value=selected),patch.object(dns.Cloudflare,'check_zone'),patch.object(dns.Cloudflare,'pages',return_value=[rr('0.0.0.0',1)]),patch.object(dns.Cloudflare,'batch') as batch:
            result=dns.execute(t,config(t),'.')
            self.assertEqual((result['state'],result['old_count'],result['total'],result['removed'],result['added']),('no_records',1,1,0,0))
            batch.assert_not_called()
