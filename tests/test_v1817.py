import unittest
import copy
import dns_sync as dns
import main as core

class LinkNamingTests(unittest.TestCase):
    def setUp(self):
        self.value={'mappings':[{'keyword':'sg','label':'新加坡'}], 'parts':[{'type':'text','text':'电信优选'},{'type':'number','start':1,'direction':1},{'type':'label'}]}
    def test_optional_config(self):
        dns.validate_link_naming(None)
        dns.validate({'cloudflare':{'zones':[], 'link_naming':self.value}, 'tasks':[]})
    def test_bad_mapping(self):
        v=copy.deepcopy(self.value);v['mappings'][0]['label']=''
        with self.assertRaisesRegex(core.SyncError,'关键词'):dns.validate_link_naming(v)
    def test_bad_sequence(self):
        for start in [None,0,-1,1.5,True,1000001]:
            v=copy.deepcopy(self.value);v['parts'][1]['start']=start
            with self.assertRaisesRegex(core.SyncError,'序号'):dns.validate_link_naming(v)
    def test_bad_type(self):
        v=copy.deepcopy(self.value);v['parts'][2]['type']='unknown'
        with self.assertRaisesRegex(core.SyncError,'类型'):dns.validate_link_naming(v)
