import copy
import unittest
import dns_sync as dns
import main as core

class NamingRuleGroupTests(unittest.TestCase):
    def setUp(self):
        mappings=[{'keyword':'zdx','label':'电信优选'},{'keyword':'zlt','label':'联通优选'},{'keyword':'hk','label':'香港'}]
        self.parts=[{'type':'group','group_id':'carrier'},{'type':'number','start':1,'direction':1},{'type':'group','group_id':'region'}]
        self.value={'mappings':mappings,'groups':[{'id':'carrier','name':'运营商','mappings':mappings[:2]},{'id':'region','name':'地区','mappings':mappings[2:]}],'parts':self.parts,'rule_groups':[{'id':'r1','name':'电信','group_id':'carrier','label':'电信优选','parts':self.parts},{'id':'r2','name':'联通','group_id':'carrier','label':'联通优选','parts':copy.deepcopy(self.parts)}]}
    def test_valid_groups(self):
        dns.validate_link_naming(self.value)
        dns.validate({'cloudflare':{'zones':[],'link_naming':self.value},'tasks':[]})
    def test_duplicate_selector(self):
        self.value['rule_groups'][1]['label']='电信优选'
        with self.assertRaisesRegex(core.SyncError,'重复'):dns.validate_link_naming(self.value)
    def test_invalid_label(self):
        self.value['rule_groups'][0]['label']='不存在'
        with self.assertRaisesRegex(core.SyncError,'映射标签'):dns.validate_link_naming(self.value)
    def test_invalid_group_part(self):
        self.value['rule_groups'][1]['parts'][0]['group_id']='missing'
        with self.assertRaisesRegex(core.SyncError,'不存在'):dns.validate_link_naming(self.value)
    def test_legacy(self):
        del self.value['rule_groups'];dns.validate_link_naming(self.value)
