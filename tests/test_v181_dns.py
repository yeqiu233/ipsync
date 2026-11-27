import tempfile
import unittest
from unittest.mock import Mock, MagicMock, patch
import yaml
import main as core
import dns_sync as dns
import webui
from test_v180_dns import config, ROOT, ZONE, ACCOUNT, record


class DnsReadFixTests(unittest.TestCase):
    def test_details_403_falls_back_to_verified_zone_list(self):
        with dns.Cloudflare(config()['cloudflare']) as cf:
            cf.request=Mock(side_effect=dns.CloudflareError(403,'detail forbidden'))
            cf.zones=Mock(return_value=[{'id':ZONE,'name':'example.com','status':'active'}])
            cf.check_zone(ZONE,'example.com')
            cf.zones.assert_called_once()
            with self.assertRaises(core.SyncError): cf.check_zone(ZONE,'other.com')
            cf.zones.return_value[0]['status']='pending'
            with self.assertRaises(core.SyncError): cf.check_zone(ZONE,'example.com')

    def test_detail_non403_does_not_fallback(self):
        with dns.Cloudflare(config()['cloudflare']) as cf:
            cf.request=Mock(side_effect=dns.CloudflareError(500,'error'))
            cf.zones=Mock()
            with self.assertRaises(dns.CloudflareError): cf.check_zone(ZONE,'example.com')
            cf.zones.assert_not_called()

    def test_read_endpoint_has_official_message_without_token(self):
        with dns.Cloudflare(config()['cloudflare']) as cf:
            response=Mock(ok=False,status_code=403)
            response.json.return_value={'success':False,'errors':[{'code':10000,'message':'Authentication error '+cf.token+' '+cf.account}]}
            cf.session.request=MagicMock()
            cf.session.request.return_value.__enter__.return_value=response
            with self.assertRaises(dns.CloudflareError) as result: cf.records(ZONE)
            message=str(result.exception)
            self.assertIn('读取 DNS 记录',message)
            self.assertIn('10000',message)
            self.assertIn('Authentication error',message)
            self.assertNotIn(cf.token,message)
            self.assertNotIn(cf.account,message)

    def test_read_multiple_zones_preserves_success_and_identifies_error(self):
        other='c'*32
        with tempfile.TemporaryDirectory() as d:
            console=webui.Console(ROOT/'config.yaml',d)
            c=config();c['cloudflare']['zones'].append({'id':other,'name':'other.com'})
            console.managed.write_text(yaml.safe_dump(c))
            with patch('dns_sync.Cloudflare.zones',return_value=[{'id':ZONE,'name':'example.com','status':'active'},{'id':other,'name':'other.com','status':'active'}]),patch('dns_sync.Cloudflare.records',side_effect=[[record('1.1.1.1')],dns.CloudflareError(403,'读取 DNS 记录：403')]),patch('dns_sync.Cloudflare.check_zone') as detail:
                result=console.dns_discover({'settings':webui.public_config(c)['cloudflare']},records=True)
                detail.assert_not_called()
            self.assertEqual(result['records'][0]['zone'],'example.com')
            self.assertEqual(result['errors'],[{'zone':'other.com','error':'读取 DNS 记录：403'}])

    def test_zone_list_ownership_filter(self):
        with dns.Cloudflare(config()['cloudflare']) as cf:
            cf.pages=Mock(return_value=[{'id':ZONE,'name':'example.com','status':'active','account':{'id':'c'*32}}])
            self.assertEqual(cf.zones(),[])
            with self.assertRaises(core.SyncError): cf.check_listed_zone(ZONE,'example.com',cf.zones())
