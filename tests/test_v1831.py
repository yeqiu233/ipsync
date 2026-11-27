import io
import unittest
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Font
import file_manage as fm
import main as core

class EditorTests(unittest.TestCase):
    def test_rows_and_multi_sheet(self):
        wb=Workbook();a=wb.active;a.title='测速';b=wb.create_sheet('备注');a['A118']='末行';a['C2']='=1+2';a['C2'].font=Font(bold=True);b['A1']='旧值';out=io.BytesIO();wb.save(out);wb.close();raw=out.getvalue()
        self.assertEqual(len(fm.describe(raw,'a.xlsx')['rows']),100)
        self.assertEqual(len(fm.describe(raw,'a.xlsx',limit=500)['rows']),118)
        self.assertEqual(fm.describe(raw,'a.xlsx',limit=500)['rows'][-1][0],'末行')
        with self.assertRaises(core.SyncError):fm.describe(raw,'a.xlsx',limit=501)
        result=fm.change_sheet(raw,'a.xlsx',{'sheet':0,'changes':[{'sheet':0,'row':118,'col':1,'value':'新末行'},{'sheet':1,'row':1,'col':1,'value':'新值'}]})
        wb=load_workbook(io.BytesIO(result));self.assertEqual(wb['测速']['A118'].value,'新末行');self.assertEqual(wb['备注']['A1'].value,'新值');self.assertEqual(wb['测速']['C2'].value,'=1+2');self.assertTrue(wb['测速']['C2'].font.bold);wb.close()
        with self.assertRaises(core.SyncError):fm.change_sheet(raw,'a.xlsx',{'sheet':0,'changes':[{'sheet':2,'row':1,'col':1,'value':'x'}]})
