import unittest,tempfile
from pathlib import Path
from unittest.mock import patch
import yaml
import quality_summary as qs
import webui

RULE='{ip} #{country}| 延迟{latency}| {ignore} 速度{speed}'
RAW=('104.18.36.53 #新加坡| 延迟77.93| 8 速度67MB/S\n'
     '1.1.1.1 #德国| 延迟195.24| 8 速度18.35MB/S\n'
     '2.2.2.2 #德国| 延迟83.21| 速度50MB/S\n'
     '2001:db8::1 #中国香港| 延迟92ms| 9 速度30MB/S\n').encode()
LAYOUT={'mode':'template','rule':RULE,'order':['speed','country','latency']}

class RuleTests(unittest.TestCase):
    def test_manual_rule_sample_and_stats(self):
        preview=qs.rule_preview(qs.text_lines(RAW),RULE)['rows']
        self.assertEqual(preview[0],{'ip':'104.18.36.53','country':'新加坡','latency':'77.93','speed':'67MB/S'})
        self.assertIsNone(preview[2]);self.assertEqual(preview[3]['ip'],'2001:db8::1')
        result=qs.summarize_text(RAW,LAYOUT)
        self.assertEqual(result['total'],3);self.assertEqual(result['unparsed'],1)
        self.assertEqual(result['detail_rows']['德国'],[{'ip':'1.1.1.1','latency':'195.24','speed':'18.35MB/S'}])
    def test_delete_same_parser_and_unmatched_preserved(self):
        s=qs.summarize_text(RAW,LAYOUT);out,n=qs.remove_country(RAW,{'kind':'github'},s,'德国',LAYOUT)
        self.assertEqual(n,1);self.assertEqual(out.decode().splitlines(),[RAW.decode().splitlines()[i] for i in (0,2,3)])
    def test_literals_flexible_whitespace_and_multiple_ignored(self):
        rule='{ip}|{country}|{ignore}|{latency}|{ignore}|{speed};'
        self.assertEqual(qs.parse_rule_line('1.1.1.1|United States|8|12ms|abc|50MB/s;',rule),('1.1.1.1','United States','12ms','50MB/s'))
        self.assertEqual(qs.parse_rule_line('1.1.1.1  #德国|\t延迟7|   8  速度5MB/s',RULE),('1.1.1.1','德国','7','5MB/s'))
        self.assertIsNone(qs.parse_rule_line('1.1.1.1|德国|8|12ms|abc|50MB/s',rule))
    def test_invalid_template_and_wrong_fields(self):
        for rule in ['{ip}{country} {latency} {speed}','{ip} {country} {latency} {speed} {speed}','{ip} {country} {latency} {unknown}','{country} {ip} {latency} {speed}']:
            with self.subTest(rule=rule), self.assertRaises(qs.core.SyncError):qs.validate_layout({'mode':'template','rule':rule})
        self.assertIsNone(qs.parse_rule_line('1.1.1.1 #德国| 延迟-2| 8 速度2MB/s',RULE))
    def test_position_order_does_not_reinterpret(self):
        layout={'separator':' ','count':5,'country':2,'latency':3,'speed':5,'field_order':[5,3,2,4]}
        self.assertEqual(qs.validate_layout(layout),layout)
        self.assertEqual(qs.summarize_text(RAW,layout)['total'],3)
        with self.assertRaises(qs.core.SyncError):qs.validate_layout(dict(layout,field_order=[5,5,2,4]))
    def test_rule_persist_and_preview_no_remote_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);cfg=yaml.safe_load((Path(__file__).resolve().parents[1]/'config.yaml').read_text());cfg['tasks']=[];path=root/'config.yaml';path.write_text(yaml.safe_dump(cfg));c=webui.Console(path,root/'data');entry=c.quality_summary({'action':'add_source','kind':'github','target':'ip.txt'})['last_source'];c.quality_summary({'action':'layout','source':entry,'layout':LAYOUT});
            with patch('quality_summary.read_target',side_effect=AssertionError('unexpected remote read')):
                self.assertEqual(c.quality_summary({'action':'rule_preview','source':entry,'lines':qs.text_lines(RAW),'rule':RULE})['rows'][0]['speed'],'67MB/S')
            self.assertEqual(c.quality_summary()['sources'][0]['layout'],LAYOUT)
