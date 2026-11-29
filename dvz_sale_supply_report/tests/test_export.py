from io import BytesIO
from zipfile import ZipFile
from lxml import etree
from odoo.tests import tagged
from odoo.tests.common import TransactionCase
from ..report.xlsx_export import build_sale_supply_xlsx

@tagged('post_install', '-at_install')
class TestSaleSupplyXlsx(TransactionCase):
    def test_dynamic_columns(self):
        rows = [dict(order='=SO', product='Controller', ordered=8, delivered=7, stock_used=2, deliveries={'WH/OUT/001': 8, 'WH/IN/002': -1})]
        with ZipFile(BytesIO(build_sale_supply_xlsx(rows, {}))) as archive:
            self.assertIsNone(archive.testzip())
            sheet = etree.fromstring(archive.read('xl/worksheets/sheet1.xml'))
            ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
            self.assertEqual(sheet.xpath('//m:mergeCell/@ref', namespaces=ns), ['A1:E1', 'G1:K1'])
            self.assertEqual(sheet.xpath('//m:f/text()', namespaces=ns), ['SUM(H3:I3)'])
            self.assertEqual(sheet.xpath('string(//m:c[@r="J3"]/m:v)', namespaces=ns), '7')
            self.assertIn(b'=SO', archive.read('xl/sharedStrings.xml'))
