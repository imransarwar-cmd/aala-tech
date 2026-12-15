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
    rec={'employee':'Example Employee','reference':'SLIP/001','country_code':'PK','country':'Pakistan','company_id':1,'company':'Example Company',
         'currency':'PKR','native_currency':'SAR','date_from':date(2026,10,26),'date_to':date(2026,11,25),'joining':date(2024,1,2),'wage':95000,
         'taxable_base':85000,'rate_per_sar':75,'rules':{'BASIC':95000,'GROSS':97000,'NET':92000,'DVZ_FBR':-1000,'DVZ_PF':-4000,'DVZ_FUEL':0},
         'rule_names':{'BASIC':'Basic','NET':'Net Salary'},'days':{'PRESENT':20,'ANNUAL':1.5,'ABSENT':0.5,'WEEKENDS':8,'PUBLIC_HOLIDAY':1}}
    rec.update(extra);return rec

def cells(root):
    return {c.get('r'):(''.join(c.find('m:is',N).itertext()) if c.find('m:is',N) is not None else c.findtext('m:v',None,N)) for c in root.findall('.//m:sheetData/m:row/m:c',N)}

def sheet(records):
    with ZipFile(BytesIO(m.make_workbook(records))) as z:
        assert z.testzip() is None
        return ET.fromstring(z.read('xl/worksheets/sheet1.xml'))

class ExportTests(TestCase):
    def test_report_calculations_and_actual_net(self):
        v=m.main_values(example(),1)
        self.assertEqual((v['D'],v['E'],v['F'],v['G'],v['H']),(30,1.5,0.5,2,29.5))
        self.assertEqual(v['Y'],92000)
        self.assertEqual(v['M'],round(97000/30*29.5-4000,2))
        self.assertEqual(v['N'],v['M']);self.assertEqual(v['O'],round(v['N']/1.1,2))
        self.assertEqual(v['Q'],v['N']-1000)
        self.assertEqual(v['U'],0);self.assertIsNone(v['T']);self.assertEqual(v['AA'],1248.64)
    def test_net_89930(self):
        r=example(rules={'BASIC':95000,'GROSS':95000,'NET':89930,'DVZ_FBR':-320,'DVZ_PF_EMPLOYEE':-4750},days={'PRESENT':20,'ANNUAL':2,'ABSENT':0,'WEEKENDS':8,'PUBLIC_HOLIDAY':1})
        v=m.main_values(r,1)
        for col,value in {'I':95000,'K':95000,'L':-4750,'M':90250,'N':90250,'O':82045.45,'P':-320,'Q':89930,'Y':89930}.items():self.assertEqual(v[col],value,col)
        a=sheet([r]);self.assertEqual(cells(a)['Y6'],'89930');self.assertIsNone(a.find('.//m:c[@r="Y6"]/m:f',N));self.assertEqual(a.findtext('.//m:c[@r="O6"]/m:f',None,N),'ROUND(N6/1.1,2)')
    def test_exact_template_and_visible(self):
        a=sheet([example()]);v=cells(a)
        self.assertEqual(v['C3'],'Joining');self.assertEqual(v['T4'].strip(),'Accommodation');self.assertEqual(v['Y3'],'Total Payable');self.assertEqual(v['AA4'],'Payable SAR')
        self.assertEqual(len(a.findall('m:cols/m:col',N)),27)
        self.assertFalse(any(c.get('hidden')=='1' for c in a.findall('m:cols/m:col',N)))
        self.assertEqual([x.get('ref') for x in a.findall('m:mergeCells/m:mergeCell',N)],['A1:D1','A2:D2','I3:M3','N3:Q3','R3:X3','Y3:Y4','Z3:Z4'])
        self.assertEqual(v['A1'],'Example Company')
        for pos in ('B1','C1','D1','B2','C2','D2'):
            self.assertFalse(v.get(pos))
        self.assertFalse(any(x.startswith('AB') for x in v))
    def test_dynamic_benefits(self):
        a=sheet([example(),example(employee='Second Example',rules={'NET':101500,'DVZ_ACCOMMODATION':1500,'DVZ_FUEL':800,'DVZ_ADVANCE':-500,'DVZ_INCENTIVE':400,'CUSTOM_NEW':123})]);v=cells(a)
        self.assertEqual(v['T6'],'-');self.assertEqual(v['T7'],'1500');self.assertEqual(v['W7'],'-500');self.assertEqual(v['X7'],'400');self.assertEqual(v['Y7'],'101500');self.assertEqual(v['T8'],'1500')
    def test_advance_adjustment_aliases(self):
        for code in m.MAIN_RULES['W']:
            r=example(rules={'NET':216217,code:-50000})
            self.assertEqual(m.main_values(r,1)['W'],-50000,code)
            v=cells(sheet([r]))
            self.assertEqual(v['W6'],'-50000',code)
            self.assertEqual(v['W7'],'-50000',code)
            self.assertEqual(v['Y6'],'216217',code)

    def test_advance_adjustment_exact_name(self):
        r=example(rules={'NET':216217,'CUSTOM_ADVANCE':-50000},
                  rule_names={'CUSTOM_ADVANCE':'  Salary Advance Adjustment '})
        self.assertEqual(cells(sheet([r]))['W6'],'-50000')
        r=example(rules={'NET':216217,'CUSTOM_ADVANCE':-50000},
                  rule_names={'CUSTOM_ADVANCE':'Advance adjustment for expenses'})
        self.assertEqual(cells(sheet([r]))['W6'],'-')

    def test_advance_adjustment_zero_and_duplicates(self):
        r=example(rules={'NET':216217,'DVZ_ADVANCE':0,'ADVANCE_ADJ':-50000})
        self.assertEqual(cells(sheet([r]))['W6'],'-50000')
        r=example(rules={'NET':216217,'DVZ_ADVANCE':-50000,'ADVANCE_ADJ':-50000})
        self.assertEqual(cells(sheet([r]))['W6'],'-50000')
        r=example(rules={'NET':216217,'DVZ_ADVANCE':0})
        self.assertEqual(cells(sheet([r]))['W6'],'0')
        r=example(rules={'NET':216217},benefits={'ADVANCE_ADJ':50000})
        self.assertEqual(cells(sheet([r]))['W6'],'-')

    def test_country_groups_and_subtotals(self):
        sa=example(employee='Saudi Example',country_code='SA',country='Saudi Arabia',currency='SAR',rules={'NET':5000})
        data=[example(),sa];a=sheet(data);v=cells(a)
        self.assertEqual(v['B5'],'Pakistan Staff (PKR)');self.assertEqual(v['B9'],'Saudi Arabia Staff (SAR)');self.assertEqual(v['Z10'],'1.0');self.assertEqual(v['AA10'],'5000');self.assertEqual(v['AA7'],'1248.64');self.assertEqual(v['AA11'],'5000');self.assertEqual(v['AA13'],'6248.64');self.assertEqual(v['B13'],'Total Salary in SAR')
        self.assertEqual(v['N10'],'-')
        with ZipFile(BytesIO(m.make_workbook(data))) as z:
            self.assertEqual(len(ET.fromstring(z.read('xl/workbook.xml')).findall('m:sheets/m:sheet',N)),1)
    def test_missing_rate_never_guessed_and_partial_total_not_shown(self):
        a=sheet([example(currency='INR'),example(currency='INR',employee='No rate',rate_per_sar=None)]);v=cells(a)
        self.assertEqual(v['Z7'],'-');self.assertEqual(v['AA7'],'-');self.assertEqual(v['AA8'],'-');self.assertEqual(v['AA10'],'-')
    def test_pkr_conversion_rate_is_fixed(self):
        v=m.main_values(example(rules={'NET':75000,'PKR_PER_SAR':75},rate_per_sar=80),1)
        self.assertEqual(v['Z'],73.68);self.assertEqual(v['AA'],1017.92)
        self.assertEqual(cells(sheet([example(rate_per_sar=None)]))['Z6'],'73.68')
    def test_native_rule_precedence(self):
        v=m.main_values(example(rules={'GROSS':95000,'NET':89930,'BANK_SALARY':80000,'TAXABLE_SALARY':71000,'SALARY_AFTER_TAX':79000,'SALARY_WORKED_DAYS':92000,'DVZ_ACCOMMODATION':500}),1)
        self.assertEqual((v['M'],v['N'],v['O'],v['Q'],v['T']),(92000,80000,71000,79000,500))
    def test_original_currency_formats_and_widths(self):
        pk=example(rules={'NET':89930.25,'GROSS':95000.5,'DVZ_PF':-4750.25},rate_per_sar=73.68)
        sa=example(employee='Saudi Example',country_code='SA',country='Saudi Arabia',currency='SAR',rules={'NET':5000.75})
        with ZipFile(BytesIO(m.make_workbook([pk,sa]))) as z:
            a=ET.fromstring(z.read('xl/worksheets/sheet1.xml'))
            st=ET.fromstring(z.read('xl/styles.xml'))
            fmt={x.get('numFmtId'):x.get('formatCode') for x in st.findall('m:numFmts/m:numFmt',N)}
            xfs=st.find('m:cellXfs',N)
            def nf(coord):
                style=int(a.find('.//m:c[@r="'+coord+'"]',N).get('s'))
                key=xfs[style].get('numFmtId')
                return fmt.get(key,key)
            pkr=r'[$PKR]\ #,##0_);\([$PKR]\ #,##0\)'
            sar=r'[$SAR]\ #,##0_);\([$SAR]\ #,##0\)'
            converted=r'[$SAR]\ #,##0.00_);\([$SAR]\ #,##0.00\)'
            for coord in ('I6','L6','Y6','Y7'):
                self.assertEqual(nf(coord),pkr,coord)
            for coord in ('I10','Y10','Y11'):
                self.assertEqual(nf(coord),sar,coord)
            for coord in ('AA6','AA7','AA10','AA11','AA13'):
                self.assertEqual(nf(coord),converted,coord)
            self.assertEqual(nf('Z6'),'0')
            self.assertEqual(cells(a)['Y6'],'89930.25')
            self.assertEqual(cells(a)['L6'],'-4750.25')
            self.assertEqual(cells(a)['Y10'],'5000.75')
            widths=[x.get('width') for x in a.findall('m:cols/m:col',N)]
            self.assertEqual(widths,['4.33203125','21.5546875','12','7.6640625','8.44140625','8.77734375','5.77734375','7.6640625','11.33203125','10.5546875','11.33203125','11','11.33203125','11.33203125','16.77734375','16.21875','12.6640625','9','11.21875','11.21875','10.109375','10.109375','10.88671875','10.109375','14.109375','11.6640625','14.77734375'])
            self.assertFalse(any(x.get('hidden')=='1' for x in a.findall('m:cols/m:col',N)))
    def test_injection_and_pay_periods(self):
        a=sheet([example(employee='=1+1')]);self.assertEqual(cells(a)['B6'],'=1+1');self.assertIsNone(a.find('.//m:c[@r="B6"]/m:f',N))
        r=example(date_from=date(2027,1,26),date_to=date(2027,2,25))
        self.assertEqual(m.main_values(r,1)['D'],30)
        with ZipFile(BytesIO(m.make_workbook([example(),r]))) as z:self.assertEqual(len(ET.fromstring(z.read('xl/workbook.xml')).findall('m:sheets/m:sheet',N)),2)

    def test_dynamic_period_and_sheet_names(self):
        r=example()
        self.assertEqual(m.export_filename([r]), 'Aala Tech Salary Slip (KSA _ Pakistan).xlsx')
        a=sheet([r]);v=cells(a)
        self.assertEqual(v['A2'], 'AALA TECH Payroll Sheet - November 2026')
        self.assertEqual(v['D6'], '30');self.assertEqual(v['H6'], '29.5')
        self.assertEqual(v['Y6'], '92000')
        for start,end,days in [(date(2027,2,26),date(2027,3,25),27),
                               (date(2028,2,26),date(2028,3,25),28),
                               (date(2027,4,26),date(2027,5,25),29),
                               (date(2027,1,1),date(2027,1,1),1)]:
            self.assertEqual(m.main_values(example(date_from=start,date_to=end),1)['D'],days)
        r2=example(date_from=date(2026,11,26),date_to=date(2026,12,25))
        self.assertEqual(m.export_filename([r,r2]), 'Aala Tech Salary Slip (KSA _ Pakistan).xlsx')
        with ZipFile(BytesIO(m.make_workbook([r,r2]))) as z:
            w=ET.fromstring(z.read('xl/workbook.xml'))
            names=[x.get('name') for x in w.findall('m:sheets/m:sheet',N)]
            self.assertEqual(names,['AALA TECH Payroll Sheet Nov 26','AALA TECH Payroll Sheet Dec 26'])
            self.assertTrue(all(len(n)<=31 for n in names))

if __name__=='__main__':main()
