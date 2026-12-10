"""Portable, read-only OOXML writer. No external Excel libraries required on Odoo.
The bundled assets contain sample formatting only, never historic salary data.
"""
from collections import defaultdict
from datetime import date, datetime
from decimal import Decimal
from io import BytesIO
from pathlib import Path
import json
import math
import re
from xml.etree import ElementTree as ET
from zipfile import ZipFile, ZIP_DEFLATED

RESOURCES = Path(__file__).resolve().parent.parent / 'resources'
LAYOUT = json.loads((RESOURCES / 'layout.json').read_text(encoding='utf8'))
NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
PKG = 'http://schemas.openxmlformats.org/package/2006/relationships'
CT = 'http://schemas.openxmlformats.org/package/2006/content-types'
ET.register_namespace('', NS)
ET.register_namespace('r', REL)
DASH = '-'

# Explicit aliases only; never use fuzzy matching on payroll amounts.
MAIN_RULES = {
    'K': ('DVZ_APPRAISAL', 'APPRAISAL', 'APPRAISAL_FREEZE'),
    'L': ('GROSS', 'GROSS_SALARY'),
    'M': ('DVZ_PF', 'DVZ_PF_EMPLOYEE', 'PF_EMPLOYEE', 'PF', 'PROVIDENT_FUND'),
    'N': ('SALARY_WORKED_DAYS', 'DVZ_SALARY_WORKED_DAYS', 'WORKED_SALARY'),
    'O': ('BANK_SALARY', 'SALARY_BANK_TRANSFER', 'BANK_TRANSFER_SALARY'),
    'P': ('TAXABLE_SALARY', 'DVZ_TAXABLE_SALARY', 'TAXABLE'),
    'Q': ('DVZ_FBR', 'FBR_TAX', 'INCOME_TAX', 'TAX_DEDUCTION'),
    'R': ('SALARY_AFTER_TAX', 'DVZ_SALARY_AFTER_TAX'),
    'S': ('DVZ_ARREARS', 'ARREARS'),
    'T': ('DVZ_LEAVE_ENCASH', 'LEAVE_ENCASH', 'LEAVE_ENCASHMENT'),
    'U': ('DVZ_FUEL', 'FUEL', 'FUEL_ALLOWANCE'),
    'V': ('DVZ_CASH', 'CASH', 'CASH_ALLOWANCE'),
    'W': ('DVZ_ADVANCE', 'DVZ_ADVANCE_ADJ', 'ADVANCE_ADJ', 'SALARY_ADVANCE'),
    'X': ('DVZ_INCENTIVE', 'INCENTIVE'),
    'Y': ('NET', 'NET_SALARY', 'TOTAL_PAYABLE'),
    'Z': ('PKR_PER_SAR', 'DVZ_PKR_PER_SAR'),
    'AA': ('NET_SAR', 'DVZ_NET_SAR', 'TOTAL_PAYABLE_SAR'),
}
FIXED_DETAILS = [
    ('Medical Allowance', ('DVZ_MEDICAL','MEDICAL','MEDICAL_ALLOWANCE','EB_MEDICAL')),
    ('Overtime', ('DVZ_OT','OT','OVERTIME','OVERTIME_PAY')),
    ('Meal / Food Allowance', ('DVZ_MEAL','MEAL','FOOD_ALLOWANCE','MEAL_ALLOWANCE')),
    ('Accommodation', ('DVZ_ACCOMMODATION','ACCOMMODATION','HOUSING_ALLOWANCE')),
    ('Travel', ('DVZ_TRAVEL','TRAVEL','TRAVEL_ALLOWANCE')),
    ('Mobile', ('DVZ_MOBILE','MOBILE','MOBILE_ALLOWANCE')),
    ('Special Duty', ('DVZ_SPECIAL_DUTY','SPECIAL_DUTY')),
    ('Car Maintenance', ('DVZ_CAR_MAINT','CAR_MAINT')),
    ('Air Ticket', ('DVZ_AIR_TICKET','AIR_TICKET')),
    ('Staff Welfare', ('DVZ_WELFARE','WELFARE')),
    ('End of Service Benefits', ('DVZ_EOSB','EOSB')),
    ('Notice Period', ('DVZ_NOTICE','NOTICE')),
    ('Ex-Gratia', ('DVZ_EX_GRATIA','EX_GRATIA')),
]


def rule_value(lines, codes):
    """Only the first existing alias; distinguish zero from an absent line."""
    for code in codes:
        if code in lines:
            return lines[code]
    return None


def main_values(record, number):
    lines = record['rules']
    days = record['days']
    approved, unpaid = days.get('ANNUAL', 0), days.get('ABSENT', 0)
    period = (record['date_to'] - record['date_from']).days + 1
    values = {'A':number, 'B':record['employee'], 'C':None, 'D':record['joining'],
              'E':period, 'F':approved, 'G':unpaid, 'H':approved + unpaid,
              'I':period - unpaid, 'J':record['wage']}
    values.update({col:rule_value(lines, aliases) for col,aliases in MAIN_RULES.items()})
    # The sample's N is worked salary after employee PF. Prefer a dedicated line;
    # otherwise use the actually computed BASIC plus its signed PF line, not a new proration.
    if values['N'] is None:
        basic = rule_value(lines, ('BASIC','BASIC_SALARY'))
        if basic is not None:
            values['N'] = basic + (values['M'] or 0)
    # This is a stored result of the existing FBR computation, not a new calculation.
    if values['P'] is None and values['Q'] is not None:
        values['P'] = record.get('taxable_base')
    if values['R'] is None and values['O'] is not None and values['Q'] is not None:
        values['R'] = values['O'] + values['Q']
    if record['currency'] == 'SAR':
        if values['Z'] is None:
            values['Z'] = 1
        if values['AA'] is None:
            values['AA'] = values['Y']
    elif record['currency'] == 'PKR' and values['AA'] is None:
        if values['Y'] is not None and values['Z'] is not None and values['Z'] > 0:
            values['AA'] = round(values['Y'] / values['Z'], 2)
    values['AB'] = abs(values['Q']) if values['Q'] is not None else None
    return values


def q(tag):
    return '{%s}%s' % (NS, tag)


def sub(parent, tag, attrs=None, **kw):
    return ET.SubElement(parent,q(tag), attrs or {}, **kw)


def xml(root):
    return ET.tostring(root, encoding='utf-8', xml_declaration=True)


def col_name(n):
    out = ''
    while n:
        n, r = divmod(n-1,26)
        out = chr(65+r)+out
    return out


def clean_text(value):
    # Excel rejects control characters; inline strings also prevent formula injection.
    return re.sub(r'[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]', '', str(value))[:32767]


def put_cell(row, coord, value, style=0):
    attrs={'r':coord,'s':str(style)}
    if value is None:
        sub(row,'c',attrs)
        return
    if isinstance(value, (date, datetime)):
        value = (value.date() if isinstance(value,datetime) else value) - date(1899,12,30)
        value = value.days
    if isinstance(value,(int,float,Decimal)) and not isinstance(value,bool) and math.isfinite(float(value)):
        sub(sub(row,'c',attrs),'v').text = str(value)
    else:
        attrs['t']='inlineStr'
        text=sub(sub(sub(row,'c',attrs),'is'),'t',{'{http://www.w3.org/XML/1998/namespace}space':'preserve'})
        text.text=clean_text(value)


def styled_row(sheetdata, n, pattern, values=None, missing=False, style_map=None):
    row=sub(sheetdata,'row',{'r':str(n),'ht':str(pattern['height']),'customHeight':'1'})
    for cell in pattern['cells']:
        col=cell['col']; val=values.get(col) if values is not None else cell['text']
        if missing and val is None and col!='C':val=DASH
        style=cell['style']
        if style_map:style=style_map.get(col,style)
        put_cell(row,col+str(n),val,style)
    return row


def style_variants():
    """Copy original styles; keep currency/precision appropriate for KSA and fractions."""
    root=ET.fromstring((RESOURCES/'styles.xml').read_bytes())
    for parent in list(root.iter()):
        for key in list(parent.attrib):
            if key.startswith('{'):
                del parent.attrib[key]
        for child in list(parent):
            if child.tag == q('extLst') or not child.tag.startswith('{'+NS+'}'):
                parent.remove(child)
    formats=root.find(q('numFmts')); xfs=root.find(q('cellXfs'))
    ids=[int(x.get('numFmtId','0')) for x in formats]
    next_id=max([163]+ids)+1
    def numfmt(code):
        nonlocal next_id
        n=next_id; next_id+=1
        sub(formats,'numFmt',{'numFmtId':str(n),'formatCode':code})
        return n
    fraction=numfmt('0.##;[Red](0.##);0')
    currencies={c:numfmt('"'+c+'" #,##0.00;("'+c+'" #,##0.00);"'+c+'" 0.00') for c in ['PKR','SAR','OTHER']}
    plain=numfmt('#,##0.00;(#,##0.00);0.00')
    cache={}
    def variant(base,fmt):
        key=(base,fmt)
        if key not in cache:
            new=ET.fromstring(ET.tostring(xfs[base]));new.set('numFmtId',str(fmt));new.set('applyNumberFormat','1')
            cache[key]=len(xfs);xfs.append(new)
        return cache[key]
    styles={}
    for c in currencies:
        styles[c]={}
        for typ in ('body_first','body'):
            mapping={}
            for cell in LAYOUT[typ]['cells']:
                col=cell['col'];base=cell['style']
                if col in ('E','F','G','H','I'):mapping[col]=variant(base,fraction)
                elif col=='Z':mapping[col]=variant(base,plain)
                elif col in ('AA',):mapping[col]=variant(base,currencies['SAR'])
                elif col in ('J','K','L','M','N','O','P','Q','R','S','T','U','V','W','X','Y','AB'):
                    # Keep the sample's font, border, color, alignment; use correct currency/precision.
                    mapping[col]=variant(base,currencies[c] if c!='OTHER' else plain)
            styles[c][typ]=mapping
        styles[c]['details_amount']=variant(23,currencies[c] if c!='OTHER' else plain)
    styles['detail_days']=variant(21,fraction)
    formats.set('count',str(len(formats)));xfs.set('count',str(len(xfs)))
    return xml(root),styles


def view(root, freeze_cols,freeze_rows, selected=False):
    views=sub(root,'sheetViews'); v=sub(views,'sheetView',{'showGridLines':'0','workbookViewId':'0','zoomScale':'85',**({'tabSelected':'1'} if selected else {})})
    sub(v,'pane',{'xSplit':str(freeze_cols),'ySplit':str(freeze_rows),'topLeftCell':col_name(freeze_cols+1)+str(freeze_rows+1),'activePane':'bottomRight','state':'frozen'})
    sub(v,'selection',{'pane':'bottomRight','activeCell':col_name(freeze_cols+1)+str(freeze_rows+1),'sqref':col_name(freeze_cols+1)+str(freeze_rows+1)})


def salary_sheet(records, styles, selected=False):
    first=records[0];currency=first['currency']; cstyles=styles.get(currency,styles['OTHER'])
    root=ET.Element(q('worksheet'))
    sub(root,'dimension',{'ref':'A1:AB'+str(5+len(records))});view(root,2,4,selected)
    sub(root,'sheetFormatPr',{'defaultColWidth':'14.44','defaultRowHeight':'15'})
    cols=sub(root,'cols')
    for col in LAYOUT['columns']:sub(cols,'col',col)
    data=sub(root,'sheetData')
    for i,pat in enumerate(LAYOUT['headers'],1):
        overrides={c['col']:c['text'] for c in pat['cells']}
        if i==1:overrides['B']=first['company']
        if i==2:overrides['B']='Staff Salary Sheet %s - %s' % (first['date_to'].strftime('%b'),first['date_to'].year)
        styled_row(data,i,pat,overrides)
    styled_row(data,5,LAYOUT['group'],{'B':first['country']+' Staff'})
    for n,rec in enumerate(records,1):
        typ='body_first' if n==1 else 'body'
        styled_row(data,n+5,LAYOUT[typ],main_values(rec,n),True,cstyles[typ])
    merges=sub(root,'mergeCells',{'count':str(len(LAYOUT['merges']))})
    for ref in LAYOUT['merges']:sub(merges,'mergeCell',{'ref':ref})
    sub(root,'pageMargins',{'left':'0.70866','right':'0.70866','top':'0.74803','bottom':'0.74803','header':'0','footer':'0'})
    sub(root,'pageSetup',{'orientation':'landscape'})
    return xml(root)


def detail_sheet(records, styles):
    first=records[0];currency=first['currency']; cstyles=styles.get(currency,styles['OTHER'])
    # Fixed allowances stay visible even if no corresponding rule has been computed.
    # Every actual code is also included; fixed groups are a convenience, not totals.
    codes=sorted({code for rec in records for code in rec['rules']},key=str.casefold)
    names={code:name for rec in records for code,name in rec.get('rule_names',{}).items()}
    base=['No.','Employee Name','Payslip Reference','Period From','Period To','Nationality','Expected Currency','Native Currency','Present','Annual Leave','Weekends','Public Holidays','Unpaid Leave']
    header=base+[label+' (summary)' for label,_ in FIXED_DETAILS]+[f'{names.get(code,code)} [{code}]' for code in codes]
    root=ET.Element(q('worksheet'));sub(root,'dimension',{'ref':f'A1:{col_name(len(header))}{len(records)+2}'});view(root,2,2)
    sub(root,'sheetFormatPr',{'defaultRowHeight':'15'});cols=sub(root,'cols')
    for i in range(1,len(header)+1):
        width=5 if i==1 else 30 if i==2 else 19 if i<=13 else 23
        sub(cols,'col',{'min':str(i),'max':str(i),'width':str(width),'customWidth':'1'})
    data=sub(root,'sheetData');r=sub(data,'row',{'r':'1','ht':'22','customHeight':'1'})
    put_cell(r,'A1','Generated payslip rule totals | missing rule = - | summary columns repeat selected rule values; do not sum across columns',2)
    r=sub(data,'row',{'r':'2','ht':'50.4','customHeight':'1'})
    for i,h in enumerate(header,1):put_cell(r,col_name(i)+'2',h,7)
    for n,rec in enumerate(records,1):
        days=rec['days'];r=sub(data,'row',{'r':str(n+2),'ht':'15','customHeight':'1'})
        vals=[n,rec['employee'],rec['reference'],rec['date_from'],rec['date_to'],rec['country'],rec['currency'],rec['native_currency'],days.get('PRESENT',0),days.get('ANNUAL',0),days.get('WEEKENDS',days.get('REST',0)),days.get('PUBLIC_HOLIDAY',0),days.get('ABSENT',0)]
        vals += [rule_value(rec['rules'],aliases) for _,aliases in FIXED_DETAILS]
        vals += [rec['rules'].get(code) for code in codes]
        for i,v in enumerate(vals,1):
            st=18 if i in (4,5) else styles['detail_days'] if 9<=i<=13 else cstyles['details_amount'] if i>13 else 27
            put_cell(r,col_name(i)+str(n+2),DASH if v is None else v,st)
    sub(root,'autoFilter',{'ref':f'A2:{col_name(len(header))}{len(records)+2}'})
    return xml(root)


def relationships(items):
    root=ET.Element('Relationships',{'xmlns':PKG})
    for rid,typ,target in items:
        ET.SubElement(root,'Relationship',{'Id':rid,'Type':REL+'/'+typ,'Target':target})
    return xml(root)


def unique_name(candidate,used):
    base=re.sub(r'[\[\]:*?/\\]','-',candidate).strip(" '")[:31] or 'Salary'
    name=base;i=2
    while name.casefold() in used:
        suffix=' '+str(i);name=base[:31-len(suffix)]+suffix;i+=1
    used.add(name.casefold());return name


def make_workbook(records):
    if not records:raise ValueError('No computed payslips selected.')
    groups=defaultdict(list)
    for rec in records:
        groups[(rec['company_id'],rec['country_code'],rec['currency'],rec['date_from'],rec['date_to'])].append(rec)
    styles_bytes,styles=style_variants();sheets=[];used=set()
    for key,group in sorted(groups.items(),key=lambda kv:(kv[0][3],kv[0][4],kv[0][0],kv[0][1],kv[0][2])):
        group=sorted(group,key=lambda r:(r['employee'].casefold(),r['reference']))
        tag={'PK':'Pakistan','SA':'KSA'}.get(key[1],key[1] or 'Other')+' '+key[4].strftime('%b-%y')
        sheets.append((unique_name(tag,used),salary_sheet(group,styles,not sheets)))
        sheets.append((unique_name(tag+' Rules',used),detail_sheet(group,styles)))
    workbook=ET.Element(q('workbook'));views=sub(workbook,'bookViews');sub(views,'workbookView',{'activeTab':'0'});s=sub(workbook,'sheets')
    for i,(name,_) in enumerate(sheets,1):sub(s,'sheet',{'name':name,'sheetId':str(i),'{%s}id'%REL:'rId'+str(i)})
    content=ET.Element('Types',{'xmlns':CT})
    for ext,typ in [('rels','application/vnd.openxmlformats-package.relationships+xml'),('xml','application/xml')]:ET.SubElement(content,'Default',{'Extension':ext,'ContentType':typ})
    overrides=[('/xl/workbook.xml','application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml'),('/xl/styles.xml','application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml'),('/xl/theme/theme1.xml','application/vnd.openxmlformats-officedocument.theme+xml')]
    overrides += [(f'/xl/worksheets/sheet{i}.xml','application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml') for i in range(1,len(sheets)+1)]
    for part,typ in overrides:ET.SubElement(content,'Override',{'PartName':part,'ContentType':typ})
    buf=BytesIO()
    with ZipFile(buf,'w',ZIP_DEFLATED) as z:
        z.writestr('[Content_Types].xml',xml(content));z.writestr('_rels/.rels',relationships([('rId1','officeDocument','xl/workbook.xml')]))
        z.writestr('xl/workbook.xml',xml(workbook));z.writestr('xl/_rels/workbook.xml.rels',relationships([('rId'+str(i),'worksheet',f'worksheets/sheet{i}.xml') for i in range(1,len(sheets)+1)]+[('rIdStyles','styles','styles.xml'),('rIdTheme','theme','theme/theme1.xml')]))
        z.writestr('xl/styles.xml',styles_bytes);z.writestr('xl/theme/theme1.xml',(RESOURCES/'theme.xml').read_bytes())
        for i,(_,body) in enumerate(sheets,1):z.writestr(f'xl/worksheets/sheet{i}.xml',body)
    return buf.getvalue()
