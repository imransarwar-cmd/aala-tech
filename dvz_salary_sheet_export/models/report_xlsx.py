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
    'J': ('DVZ_APPRAISAL', 'APPRAISAL', 'APPRAISAL_FREEZE'),
    'K': ('GROSS', 'GROSS_SALARY'),
    'L': ('DVZ_PF', 'DVZ_PF_EMPLOYEE', 'PF_EMPLOYEE', 'PF', 'PROVIDENT_FUND'),
    'M': ('SALARY_WORKED_DAYS', 'DVZ_SALARY_WORKED_DAYS', 'WORKED_SALARY'),
    'N': ('BANK_SALARY', 'SALARY_BANK_TRANSFER', 'BANK_TRANSFER_SALARY'),
    'O': ('TAXABLE_SALARY', 'DVZ_TAXABLE_SALARY', 'TAXABLE'),
    'P': ('DVZ_FBR', 'FBR_TAX', 'INCOME_TAX', 'TAX_DEDUCTION'),
    'Q': ('SALARY_AFTER_TAX', 'DVZ_SALARY_AFTER_TAX'),
    'R': ('DVZ_ARREARS', 'ARREARS'),
    'S': ('DVZ_LEAVE_ENCASH', 'LEAVE_ENCASH', 'LEAVE_ENCASHMENT'),
    'T': ('DVZ_ACCOMMODATION', 'ACCOMMODATION', 'ACCOMMODATION_ALLOWANCE'),
    'U': ('DVZ_FUEL', 'FUEL', 'FUEL_ALLOWANCE'),
    'V': ('DVZ_CASH', 'CASH', 'CASH_ALLOWANCE'),
    'W': ('DVZ_ADVANCE', 'DVZ_ADVANCE_ADJ', 'ADVANCE_ADJ', 'SALARY_ADVANCE',
          'DVZ_ADVANCE_ADJUSTMENT', 'ADVANCE_ADJUSTMENT',
          'DVZ_SALARY_ADVANCE', 'DVZ_SALARY_ADVANCE_ADJ',
          'DVZ_SALARY_ADVANCE_ADJUSTMENT', 'SALARY_ADVANCE_ADJ',
          'SALARY_ADVANCE_ADJUSTMENT', 'ADVANCE'),
    'X': ('DVZ_INCENTIVE', 'INCENTIVE'),
    'Y': ('NET', 'NET_SALARY', 'TOTAL_PAYABLE'),
    'Z': ('PKR_PER_SAR', 'DVZ_PKR_PER_SAR', 'CURRENCY_PER_SAR', 'DVZ_CURRENCY_PER_SAR'),
    'AA': ('NET_SAR', 'DVZ_NET_SAR', 'TOTAL_PAYABLE_SAR'),
}
AMOUNT_COLUMNS = tuple('IJKLMNOPQRSTUVWXY')


def rule_value(lines, codes):
    """Use the first present alias, preserving a computed zero."""
    for code in codes:
        if code in lines:
            return lines[code]
    return None


# Match computed lines only, not Employee Benefits assignments. Exact names
# cover manually created salary rules with a custom code.
ADVANCE_NAMES = frozenset((
    'salary advance adjustment', 'advance adjustment', 'salary advance',
))


def advance_value(record):
    lines = record['rules']
    names = record.get('rule_names') or {}
    candidates = [code for code in MAIN_RULES['W'] if code in lines]
    candidates += sorted(
        code for code, name in names.items()
        if code in lines and code not in candidates
        and ' '.join((name or '').split()).casefold() in ADVANCE_NAMES
    )
    # A zero placeholder must not mask a nonzero computed adjustment under
    # another alias. Prefer the canonical rule when multiple aliases have a
    # nonzero amount; never add duplicate versions of the same deduction.
    for code in candidates:
        if lines[code] != 0:
            return lines[code]
    return lines[candidates[0]] if candidates else None


def main_values(record, number):
    lines = record['rules']
    days = record['days']
    approved = days.get('ANNUAL', 0)
    unpaid = days.get('ABSENT', 0)
    # Export convention: elapsed days (26 Oct to 25 Nov = 30).
    # Keep a one-day minimum for single-day payslips to avoid division by zero.
    period = max(1, (record['date_to'] - record['date_from']).days)
    values = {'A': number, 'B': record['employee'], 'C': record['joining'],
              'D': period, 'E': approved, 'F': unpaid, 'G': approved + unpaid,
              'H': period - unpaid, 'I': record['wage']}
    values.update({col: rule_value(lines, aliases) for col, aliases in MAIN_RULES.items()})
    values['W'] = advance_value(record)
    # The report follows the sample's column calculations only when the
    # corresponding computed salary rule is unavailable. Never write payroll.
    if values['M'] is None and values['K'] is not None:
        values['M'] = round(values['K'] / period * values['H'] + (values['L'] or 0), 2)
    # The sample uses bank transfer amounts for Pakistan, not a second payment
    # for the KSA rows. Without a distinct bank rule this is a reporting proxy.
    if values['N'] is None and record['country_code'] == 'PK':
        values['N'] = values['M']
    if values['O'] is None and record['country_code'] == 'PK' and values['N'] is not None:
        values['O'] = round(values['N'] / 1.1, 2)
    if values['Q'] is None and values['N'] is not None:
        values['Q'] = round(values['N'] + (values['P'] or 0), 2)
    # NET is always the computed payslip line, never inferred from visible
    # allowance columns (the template does not list every salary component).
    if record['currency'] == 'SAR':
        values['Z'] = 1.0
        if values['AA'] is None:
            values['AA'] = values['Y']
    else:
        if record['currency'] == 'PKR':
            values['Z'] = 73.68
        else:
            values['Z'] = rule_value(lines, ('CURRENCY_PER_SAR', 'DVZ_CURRENCY_PER_SAR'))
        if values['Z'] is None or values['Z'] <= 0:
            values['Z'] = record.get('rate_per_sar')
        if values['Z'] is not None and values['Z'] <= 0:
            values['Z'] = None
        if values['AA'] is None and values['Y'] is not None and values['Z']:
            values['AA'] = round(values['Y'] / values['Z'], 2)
    return values


class ReportFormula:
    def __init__(self, expression, value):
        self.expression = expression
        self.value = value


def formula_values(record, number, row):
    values = main_values(record, number)
    lines = record['rules']
    def derived(col, expr):
        if values[col] is not None:
            values[col] = ReportFormula(expr, values[col])
    derived('G', f'SUM(E{row}:F{row})')
    derived('H', f'D{row}-F{row}')
    if rule_value(lines, MAIN_RULES['M']) is None:
        derived('M', f'ROUND(K{row}/D{row}*H{row}+SUM(L{row}),2)')
    if rule_value(lines, MAIN_RULES['N']) is None and record['country_code'] == 'PK':
        derived('N', f'M{row}')
    if rule_value(lines, MAIN_RULES['O']) is None and record['country_code'] == 'PK':
        derived('O', f'ROUND(N{row}/1.1,2)')
    if rule_value(lines, MAIN_RULES['Q']) is None:
        derived('Q', f'ROUND(N{row}+SUM(P{row}),2)')
    if rule_value(lines, MAIN_RULES['AA']) is None:
        if record['currency'] == 'SAR':
            derived('AA', f'Y{row}')
        else:
            derived('AA', f'ROUND(Y{row}/Z{row},2)')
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
    if isinstance(value, ReportFormula):
        cell = sub(row, 'c', attrs)
        sub(cell, 'f').text = value.expression
        sub(cell, 'v').text = str(value.value)
        return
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
        if missing and val is None:val=DASH
        style=cell['style']
        if style_map:style=style_map.get(col,style)
        put_cell(row,col+str(n),val,style)
    return row


def style_variants(currencies):
    """Restore original currency display without changing numeric amounts."""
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
    # Original salary cells display currency codes and whole units. Converted
    # SAR amounts display two decimals. Use formatting, not string conversion
    # or rounding of the stored salary values.
    def currency_format(code, decimals=0):
        digits = '#,##0' + ('.' + '0' * decimals if decimals else '')
        if re.fullmatch(r'[A-Z]{3}', code or ''):
            return r'[$%s]\ %s_);\([$%s]\ %s\)' % (code, digits, code, digits)
        return digits + ';(' + digits + ')'
    converted_fmt=numfmt(currency_format('SAR', 2))
    rate_fmt=0  # General, as in the October workbook; preserve the full rate.
    date_fmt=numfmt(r'[$-409]d\-mmm\-yy')
    cache={}
    def variant(base,fmt):
        key=(base,fmt)
        if key not in cache:
            new=ET.fromstring(ET.tostring(xfs[base]));new.set('numFmtId',str(fmt));new.set('applyNumberFormat','1')
            cache[key]=len(xfs);xfs.append(new)
        return cache[key]
    styles={}
    for currency in sorted(set(currencies)):
        currency_fmt=numfmt(currency_format(currency))
        styles[currency]={}
        for typ in ('body_first','body','subtotal','grand_total'):
            mapping={}
            for cell in LAYOUT[typ]['cells']:
                col=cell['col'];base=cell['style']
                if col=='C' and typ in ('body_first','body'):
                    mapping[col]=variant(base,date_fmt)
                elif col in ('D','E','F','G','H'):
                    mapping[col]=variant(base,fraction)
                elif col=='Z':
                    mapping[col]=variant(base,rate_fmt)
                elif col=='AA':
                    mapping[col]=variant(base,converted_fmt)
                elif col in AMOUNT_COLUMNS:
                    mapping[col]=variant(base,currency_fmt)
            styles[currency][typ]=mapping
    formats.set('count',str(len(formats)));xfs.set('count',str(len(xfs)))
    return xml(root),styles


def view(root, freeze_cols,freeze_rows, selected=False):
    views=sub(root,'sheetViews'); v=sub(views,'sheetView',{'showGridLines':'0','workbookViewId':'0','zoomScale':'85',**({'tabSelected':'1'} if selected else {})})
    sub(v,'pane',{'xSplit':str(freeze_cols),'ySplit':str(freeze_rows),'topLeftCell':col_name(freeze_cols+1)+str(freeze_rows+1),'activePane':'bottomRight','state':'frozen'})
    sub(v,'selection',{'pane':'bottomRight','activeCell':col_name(freeze_cols+1)+str(freeze_rows+1),'sqref':col_name(freeze_cols+1)+str(freeze_rows+1)})


def salary_sheet(records, styles, selected=False):
    first=records[0]
    root=ET.Element(q('worksheet'))
    dimension=sub(root,'dimension',{'ref':'A1:AA1'})
    view(root,2,4,selected)
    sub(root,'sheetFormatPr',{'defaultColWidth':'14.44','defaultRowHeight':'15'})
    cols=sub(root,'cols')
    for col in LAYOUT['columns']:
        sub(cols, 'col', {k:v for k,v in col.items() if k != 'hidden'})
    data=sub(root,'sheetData')
    for i,pat in enumerate(LAYOUT['headers'],1):
        overrides={c['col']:c['text'] for c in pat['cells']}
        if i==1:overrides['A']=first['company']
        if i==2:overrides['A']='AALA TECH Payroll Sheet - %s' % first['date_to'].strftime('%B %Y')
        styled_row(data,i,pat,overrides)
    country_groups=defaultdict(list)
    for rec in records:
        country_groups[(rec['country_code'], rec['country'], rec['currency'])].append(rec)
    row=5; totals=[]
    priority={'PK':0,'SA':1,'IN':2}
    for key,group in sorted(country_groups.items(), key=lambda item:(priority.get(item[0][0],3),item[0])):
        country_code,country,currency=key
        group=sorted(group,key=lambda r:(r['employee'].casefold(),r['reference']))
        label={'PK':'Pakistan','SA':'Saudi Arabia','IN':'India'}.get(country_code,country)
        styled_row(data,row,LAYOUT['group'],{'B':f'{label} Staff ({currency})'})
        row+=1; start=row; raw=[]
        for n,rec in enumerate(group,1):
            typ='body_first' if n==1 else 'body'
            raw.append(main_values(rec,n))
            styled_row(data,row,LAYOUT[typ],formula_values(rec,n,row),True,styles[currency][typ]);row+=1
        subtotal={'B':'Sub Total'}
        for col in (*AMOUNT_COLUMNS,'AA'):
            amounts=[r[col] for r in raw if r.get(col) is not None]
            # Do not present a partial NET or converted total as a complete one.
            complete=col not in ('Y','AA') or len(amounts)==len(raw)
            if amounts and complete:
                subtotal[col]=ReportFormula(f'SUM({col}{start}:{col}{row-1})',round(sum(amounts),2))
            else:
                subtotal[col]=DASH
        styled_row(data,row,LAYOUT['subtotal'],subtotal,False,styles[currency]['subtotal'])
        totals.append((row,subtotal['AA'].value if isinstance(subtotal['AA'],ReportFormula) else None))
        row+=2
    grand={'B':'Total Salary in SAR'}
    if all(val is not None for _,val in totals):
        grand['AA']=ReportFormula('SUM('+','.join(f'AA{n}' for n,_ in totals)+')',round(sum(val for _,val in totals),2))
    else:
        grand['AA']=DASH
    styled_row(data,row,LAYOUT['grand_total'],grand,False,styles['SAR']['grand_total'])
    dimension.set('ref',f'A1:AA{row}')
    merges=sub(root,'mergeCells',{'count':str(len(LAYOUT['merges']))})
    for ref in LAYOUT['merges']:sub(merges,'mergeCell',{'ref':ref})
    sub(root,'pageMargins',{'left':'0.70866','right':'0.70866','top':'0.74803','bottom':'0.74803','header':'0','footer':'0'})
    sub(root,'pageSetup',{'orientation':'landscape'})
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


def export_filename(records):
    return 'Aala Tech Salary Slip (KSA _ Pakistan).xlsx'


def make_workbook(records):
    if not records:raise ValueError('No computed payslips selected.')
    groups=defaultdict(list)
    for rec in records:
        groups[(rec['company_id'],rec['date_from'],rec['date_to'])].append(rec)
    styles_bytes,styles=style_variants({'SAR'} | {rec['currency'] for rec in records});sheets=[];used=set()
    for key,group in sorted(groups.items(),key=lambda kv:(kv[0][1],kv[0][2],kv[0][0])):
        tag='AALA TECH Payroll Sheet ' + key[2].strftime('%b %y')
        sheets.append((unique_name(tag,used),salary_sheet(group,styles,not sheets)))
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
