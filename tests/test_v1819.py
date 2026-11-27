import copy
import unittest
import dns_sync as dns
import main as core

class GroupMappingTests(unittest.TestCase):
    def setUp(self):
        self.value={'mappings':[{'keyword':'zdx','label':'电信'},{'keyword':'hk','label':'香港'}], 'groups':[{'id':'carrier','name':'运营商','mappings':[{'keyword':'zdx','label':'电信'}]},{'id':'region','name':'地区','mappings':[{'keyword':'hk','label':'香港'}]}], 'parts':[{'type':'group','group_id':'carrier'},{'type':'text','text':'|'},{'type':'group','group_id':'region'}]}
    def test_group_configuration(self):
        dns.validate_link_naming(self.value)
        dns.validate({'cloudflare':{'zones':[], 'link_naming':self.value}, 'tasks':[]})
    def test_invalid_reference(self):
        v=copy.deepcopy(self.value);v['parts'][0]['group_id']='missing'
        with self.assertRaisesRegex(core.SyncError,'不存在'):dns.validate_link_naming(v)
    def test_duplicate_id_and_name(self):
        for key in ['id','name']:
            v=copy.deepcopy(self.value);v['groups'][1][key]=v['groups'][0][key]
            with self.assertRaisesRegex(core.SyncError,'重复'):dns.validate_link_naming(v)
    def test_legacy_mapping_consistency(self):
        v=copy.deepcopy(self.value);v['groups'][1]['mappings'][0]['label']='不同'
        with self.assertRaisesRegex(core.SyncError,'不一致'):dns.validate_link_naming(v)
