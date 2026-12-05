import base64
import threading
import unittest
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'app'))
import terminal_service as term

class TerminalBufferTests(unittest.TestCase):
    def test_replay_and_gap(self):
        service=object.__new__(term.Terminals)
        s={'buffer_lock':threading.Lock(),'buffer':bytearray(b'abcdef'),'end':10,'ended':False}
        r=service.output(s,0)
        self.assertTrue(r['gap'])
        self.assertEqual(r['offset'],10)
        self.assertEqual(base64.b64decode(r['data']),b'abcdef')
        self.assertEqual(service.output(s,0),r)
        self.assertFalse(service.output(s,10)['closed'])
        s['ended']=True
        self.assertTrue(service.output(s,10)['closed'])
    def test_invalid_offset(self):
        service=object.__new__(term.Terminals)
        s={'buffer_lock':threading.Lock(),'buffer':bytearray(),'end':0,'ended':False}
        for offset in (-1,1,True,'0'):
            with self.assertRaises(Exception):service.output(s,offset)
    def test_large_output_chunk(self):
        service=object.__new__(term.Terminals)
        s={'buffer_lock':threading.Lock(),'buffer':bytearray(b'a'*100000),'end':100000,'ended':True}
        r=service.output(s,0)
        self.assertTrue(r['more']);self.assertFalse(r['closed'])
        self.assertEqual(r['offset'],65536)
        self.assertTrue(service.output(s,r['offset'])['closed'])
