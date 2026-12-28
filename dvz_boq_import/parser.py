from io import BytesIO
from math import isfinite
from zipfile import ZipFile
import openpyxl

HEADERS=['Sr. No.','SO','Analytical Code','Customer Name','Department','System','Brand','Area','Part Number','Description','Qty','Supplier name to create the Auto PO','Remarks']

def text(v):
    return ' '.join(str(v if v is not None else '').split())

def rows(raw):
    if len(raw)>5_000_000:
        raise ValueError('Maximum upload is 5 MB.')
    with ZipFile(BytesIO(raw)) as z:
        if sum(i.file_size for i in z.infolist())>40_000_000:
            raise ValueError('Workbook is too large.')
    w=openpyxl.load_workbook(BytesIO(raw),read_only=True,data_only=False,keep_links=False)
    try:
        s=w.worksheets[0]
        if (s.max_row or 0)>2002:
            raise ValueError('Maximum 2000 rows.')
        iterator=s.iter_rows(min_row=2,max_row=2003,min_col=2,max_col=14,values_only=True)
        headers=[text(c).lower().replace('decritpion','description') for c in next(iterator)]
        if headers!=[c.lower() for c in HEADERS]:
            raise ValueError('Use the original B2:N2 headers.')
        result=[]
        for n,row in enumerate(iterator,3):
            if text(row[0]).startswith('Create New BOQ (BOQ1)'):
                break
            if not any(text(v) for v in row):
                continue
            if n>2002 or any(text(v).startswith('=') for v in row):
                raise ValueError(f'Row {n}: use plain values within the first 2000 items.')
            values=[text(v) for v in row]
            if not values[8] or not values[11]:
                raise ValueError(f'Row {n}: enter part number and supplier.')
            try:
                qty=float(row[10])
            except (ValueError,TypeError):
                qty=0
            if isinstance(row[10],bool) or not isfinite(qty) or qty<=0:
                raise ValueError(f'Row {n}: enter a positive quantity.')
            result.append((n,values,qty))
        if not result:
            raise ValueError('No items found.')
        return result
    finally:
        w.close()
