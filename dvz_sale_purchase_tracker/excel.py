import io
from collections import Counter,defaultdict
import xlsxwriter

def workbook(rows,history,company):
    stream=io.BytesIO()
    with xlsxwriter.Workbook(stream,{'in_memory':True,'strings_to_formulas':False,'strings_to_urls':False}) as book:
        title=book.add_format({'bold':True,'bg_color':'#243750','font_color':'white','font_size':14,'valign':'vcenter'})
        header=book.add_format({'bold':True,'bg_color':'#11685F','font_color':'white','valign':'vcenter'})
        number=book.add_format({'num_format':'#,##0.####'})
        warn=book.add_format({'bg_color':'#FFE9CB','font_color':'#834300','bold':True})
        def sheet(name,cols,data):
            sh=book.add_worksheet(name)
            sh.hide_gridlines(2)
            sh.freeze_panes(3,2)
            sh.set_row(0,28)
            sh.merge_range(0,0,0,len(cols)-1,'PO Tracker   /   '+company+'   /   '+name,title)
            sh.merge_range(1,0,1,len(cols)-1,'Filtered sales lines • Inventory units • Product-only matches require review. History can repeat across lines. Sum confirmed quantities on Sales lines only.')
            sh.write_row(2,0,[label for _,label in cols],header)
            sh.set_row(2,24)
            for j,(key,label) in enumerate(cols):
                sh.set_column(j,j,max(16,len(label)+5,34 if key in ('customer','project','desc','next','why','origin','reason','suppliers','refs','brands','departments','systems') else 0))
            count=0
            for count,row in enumerate(data,1):
                if count>1048573:
                    raise ValueError('Reduce the number of selected orders.')
                for col,(key,_) in enumerate(cols):
                    v=row.get(key,'')
                    if isinstance(v,list):v=', '.join(v)
                    sh.write(count+2,col,v,number if isinstance(v,float) else None)
            sh.autofilter(2,0,count+2,len(cols)-1)
            if count and 'open' in dict(cols):
                j=list(dict(cols)).index('open')
                sh.conditional_format(3,j,count+2,j,{'type':'cell','criteria':'>','value':0,'format':warn})
        groups=defaultdict(lambda:defaultdict(float))
        for r in rows:
            for key,values in [('Total',['All']),('Status',[r['status']]),('Department',r['departments'] or ['Unassigned']),('Supplier',r['suppliers'] or ['Unassigned'])]:
                for label in set(values):
                    g=groups[key,label,r['unit']]
                    for f in ('qty','po','stock','rfq','open'):g[f]+=r[f]
                    g['lines']+=1
        sheet('Summary',[('type','Group'),('label','Category'),('unit','Unit'),('lines','Lines'),('qty','SO qty'),('po','PO qty'),('stock','Stock cover'),('rfq','RFQ qty'),('open','Open qty')],
              [dict(v,type=k[0],label=k[1],unit=k[2]) for k,v in groups.items()])
        base=[('so','Sales order'),('line','SO line ID'),('part','Part number'),('desc','Product'),('unit','Unit')]
        sheet('Sales lines',base+[(k,v) for k,v in zip('date customer project departments systems brands salesperson qty delivered reserved stock po received rfq open status refs suppliers possible age next placement'.split(),
              'SO date|Customer|Project|Department|System|Brand|Salesperson|SO qty|Delivered|Reserved|Stock cover|Confirmed PO|Received|RFQ qty|Open qty|Status|References|Suppliers|Possible matches|Age (days)|Next action|PO placement'.split('|'))],rows)
        sheet('Order history',base+[('ref','PO / RFQ'),('id','PO line ID'),('vendor','Supplier'),('date','Order date'),('state','State'),('origin','Source'),('linked_so','Linked SO / line'),('qty','Order qty'),('received','Received'),('why','Match evidence'),('counted','Counted here'),('by','Reviewed by'),('reason','Review reference')],history)
    return stream.getvalue()

def missing_products(rows,company):
    """One row per open sales line. Always keep the product and part number visible."""
    rows=[r for r in rows if r['open']>0]
    rows.sort(key=lambda r:(r['po']>0,r['code']!='missing',-r['age'],r['so'],r['line']))
    cols=[('desc','Product Name',36),('part','Part Number',21),('open','Missing Qty',17),
          ('unit','Unit',12),('so','Sales Order',17),('status','PO Status',20),
          ('project','Project',26),('refs','RFQ / PO',22),('next','Next Action',32),
          ('qty','SO Qty',13),('po','PO Qty',13),('rfq','RFQ Qty',13),
          ('stock','Stock Cover',16),('delivered','Delivered',15),('age','Age (days)',15),
          ('customer','Customer',29),('departments','Department',23),('systems','System',23),
          ('brands','Brand',25),('line','SO Line ID',15)]
    out=io.BytesIO()
    with xlsxwriter.Workbook(out,{'in_memory':True,'strings_to_formulas':False,'strings_to_urls':False}) as book:
        sh=book.add_worksheet('Missing Products')
        sh.hide_gridlines(2)
        sh.freeze_panes(4,2)
        sh.set_tab_color('#11746D')
        sh.set_landscape()
        sh.set_paper(8)
        sh.fit_to_pages(1,0)
        sh.repeat_rows(0,3)
        sh.set_zoom(85)
        def fmt(**kwargs):
            return book.add_format(dict({'font_name':'Calibri','font_size':11,'valign':'vcenter'},**kwargs))
        title=fmt(bg_color='#21374F',font_color='white',font_size=16,bold=True,indent=1)
        sub=fmt(bg_color='#E2F2EE',font_color='#17594F',bold=True,indent=1)
        note=fmt(bg_color='#EFF3F8',font_color='#425368',indent=1)
        head=fmt(bg_color='#11685F',font_color='white',bold=True,indent=1)
        sh.set_row(0,35)
        sh.merge_range('A1:G1','Products missing PO coverage',title)
        sh.set_row(1,25)
        sh.merge_range('A2:G2',company+'   |   '+str(len(rows))+' open sales lines   |   '+str(len({r['product'] for r in rows}))+' products',sub)
        sh.set_row(2,25)
        sh.merge_range('A3:G3','Missing Qty includes open RFQs. Check existing orders and stock allocations before purchasing.',note)
        sh.set_row(3,27)
        for j,(key,label,width) in enumerate(cols):
            sh.set_column(j,j,width)
            sh.write(3,j,label,head)
        cache={}
        for i,row in enumerate(rows,4):
            lines=1
            for j,(key,label,width) in enumerate(cols):
                v=row.get(key,'')
                if isinstance(v,list):v=', '.join(v)
                if key=='desc':v=v or row.get('part') or 'Name unavailable'
                if v is False or v is None or v=='':v='—'
                style={'bg_color':'#F0F6F9' if i%2 else '#FFFFFF','font_color':'#203750',
                       'text_wrap':True,'indent':1,'bottom':1,'bottom_color':'#DFE7EE'}
                if key=='desc':style.update(bold=True)
                if key=='open':style.update(bg_color='#FFEDD4',font_color='#893C08',bold=True)
                if key=='status':
                    style.update(bold=True,font_color={'missing':'#AD3232','partial':'#2355A3'}.get(row['code'],'#905500'))
                if isinstance(v,(int,float)):style.update(num_format='#,##0.######',align='right')
                else:lines=max(lines,sum(1+len(x)//max(1,int(width*.78)) for x in str(v).splitlines()))
                token=tuple(style.items())
                if token not in cache:cache[token]=fmt(**style)
                sh.write(i,j,v,cache[token])
            sh.set_row(i,min(405,10+17*lines))
        sh.autofilter(3,0,3+len(rows),len(cols)-1)
    return out.getvalue()
