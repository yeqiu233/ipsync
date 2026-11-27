import io
from openpyxl import Workbook
import quality_summary as qs
import test_v1828 as fixture

def test_link_table_saved_mapping_read_only():
    case=fixture.TableMapping();case.setUp()
    try:
        case.action('table_layout',layout=fixture.LAYOUT)
        before=case.console.quality_summary();file_before=case.target.read_bytes()
        r=case.action('link_table')
        assert r['sheet']=='新模板' and len(r['rows'])==4
        assert r['rows'][0]['country']=='德国' and r['rows'][0]['latency_ms']==77.93 and r['rows'][0]['speed_mbs']==18.35
        assert case.console.quality_summary()==before and case.target.read_bytes()==file_before
    finally:case.doCleanups()

def test_direct_undated_source_and_units():
    wb=Workbook();ws=wb.active;ws.append(['IP 地址','国家/地区','TCP延迟(ms)','平均速率(MB/s)']);ws.append(['192.0.2.1','德国|','0.2s','80Mbps']);ws.append(['2001:db8::1','日本',30,'1GiB/s']);ws.append(['0.0.0.0','日本',1,1]);ws.append(['192.0.2.1','德国',10,20]);ws.append(['broken','德国',0,0]);out=io.BytesIO();wb.save(out);wb.close()
    r=qs.link_table_rows(out.getvalue(),0)
    assert r['columns']['date'] is None and r['invalid']==2 and len(r['rows'])==3
    assert r['rows'][0]['latency_ms']==200 and r['rows'][0]['speed_mbs']==10
    assert r['rows'][1]['speed_mbs']==1073.741824 and r['rows'][1]['date']==''
    assert qs.link_metric('未知','speed') is None and qs.link_metric('-4','latency') is None

def test_link_table_direct_source_not_persisted():
    case=fixture.TableMapping();case.setUp()
    try:
        wb=Workbook();wb.active.append(['IP 地址','国家/地区']);wb.active.append(['192.0.2.1','日本']);path=case.target.parent/'direct.xlsx';wb.save(path);wb.close()
        before=case.console.quality_summary();original=path.read_bytes()
        result=case.console.quality_summary({'action':'link_table','direct':{'kind':'local_table','target':'direct.xlsx','sheet':0}})
        assert result['rows'][0]['ip']=='192.0.2.1' and result['columns']['date'] is None
        assert case.console.quality_summary()==before and path.read_bytes()==original
    finally:case.doCleanups()
