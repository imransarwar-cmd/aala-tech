import importlib.util
from datetime import date
from io import BytesIO
from pathlib import Path
from unittest import TestCase, main
from zipfile import ZipFile
from xml.etree import ElementTree as ET

p=Path(__file__).resolve().parent.parent/'models'/'report_xlsx.py'
spec=importlib.util.spec_from_file_location('dvz_report_xlsx',p);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
N={'m':m.NS}

def example(**extra):
    rec={'employee':'Example Employee','reference':'SLIP/001','country_code':'PK','country':'Pakistan','company_id':1,'company':'Aala Tech Co. Ltd',
         'currency':'PKR','native_currency':'SAR','date_from':date(2026,10,26),'date_to':date(2026,11,25),'joining':date(2024,1,2),'wage':95000,
         'taxable_base':85000,'rules':{'BASIC':95000,'GROSS':97000,'NET':92000,'DVZ_FBR':-1000,'DVZ_PF':-4000,'DVZ_FUEL':0},
         'rule_names':{'BASIC':'Basic','NET':'Net Salary'},'days':{'PRESENT':20,'ANNUAL':1.5,'ABSENT':0.5,'WEEKENDS':8,'PUBLIC_HOLIDAY':1}}
    rec.update(extra);return rec

def cells(root):
    return {c.get('r'):(''.join(c.find('m:is',N).itertext()) if c.find('m:is',N) is not None else c.findtext('m:v',None,N)) for c in root.findall('.//m:sheetData/m:row/m:c',N)}

class ExportTests(TestCase):
    def test_mapping(self):
        row=m.main_values(example(),1)
        self.assertEqual((row['E'],row['F'],row['G'],row['I']),(31,1.5,0.5,30.5));self.assertEqual(row['Y'],92000);self.assertEqual(row['N'],91000)
        self.assertEqual(row['U'],0);self.assertIsNone(row['S']);self.assertEqual(row['P'],85000);self.assertIsNone(row['AA'])
    def test_fixed_layout_and_dynamic_medical(self):
        r1=example();r2=example(employee='Second Example',reference='SLIP/002',rules={'BASIC':100000,'NET':101500,'DVZ_MEDICAL':1500,'CUSTOM_NEW':123})
        with ZipFile(BytesIO(m.make_workbook([r1,r2]))) as z:
            self.assertIsNone(z.testzip());a=ET.fromstring(z.read('xl/worksheets/sheet1.xml'));b=ET.fromstring(z.read('xl/worksheets/sheet2.xml'))
            va=cells(a);vb=cells(b);self.assertEqual(va['B4'],'Employee Name');self.assertEqual(va['F6'],'1.5');self.assertEqual(va['S6'],'-');self.assertEqual(va['U6'],'0');self.assertEqual(va['Y6'],'92000')
            self.assertEqual(vb['N3'],'-');self.assertEqual(vb['N4'],'1500');self.assertTrue(any('CUSTOM_NEW' in str(v) for v in vb.values()));self.assertEqual(len(a.findall('m:mergeCells/m:mergeCell',N)),5)
            self.assertTrue(any(c.get('hidden')=='1' for c in a.findall('m:cols/m:col',N)))
            self.assertFalse(any('Asad Aslam' in z.read(n).decode(errors='ignore') for n in z.namelist()))
    def test_grouping_currency(self):
        sa=example(employee='Saudi Example',country_code='SA',country='Saudi Arabia',currency='SAR',rules={'NET':5000})
        with ZipFile(BytesIO(m.make_workbook([example(),sa]))) as z:
            s=ET.fromstring(z.read('xl/workbook.xml')).findall('m:sheets/m:sheet',N)
            self.assertEqual(len(s),4);self.assertTrue(any('KSA' in x.get('name') for x in s))
        self.assertEqual(m.main_values(sa,1)['AA'],5000)
    def test_exchange_rate_explicit(self):
        r=example(rules={'NET':75000,'PKR_PER_SAR':75});self.assertEqual(m.main_values(r,1)['AA'],1000)
    def test_injection(self):
        with ZipFile(BytesIO(m.make_workbook([example(employee='=1+1')]))) as z:
            r=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
            self.assertEqual(cells(r)['B6'],'=1+1');self.assertFalse(r.findall('.//m:f',N))
if __name__=='__main__':main()
