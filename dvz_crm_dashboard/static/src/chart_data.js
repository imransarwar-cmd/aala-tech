/** @odoo-module **/
const PALETTE = ["#1b3b66","#3981eb","#7350c7","#5aa7dc","#95580a","#647d9d","#bdcee1"];
export function stageChart(rows=[]) {
    const ordered=rows.filter(r=>r.count>0).slice().sort((a,b)=>b.count-a.count||a.label.localeCompare(b.label));
    const total=ordered.reduce((sum,row)=>sum+row.count,0);
    if(!total) return {total:0,items:[],gradient:"#e9eff6"};
    const items=ordered.slice(0,7);
    if(ordered.length>7) items.push({id:null,label:"Other stages",count:ordered.slice(7).reduce((s,r)=>s+r.count,0)});
    let at=0, ordinary=0;
    const decorated=items.map(item=>{
        const name=item.label.toLowerCase();
        const color=item.id===null?"#bdcee1":name==="won"?"#087a62":/blocked|on hold|waiting|insufficient/.test(name)?"#bf4246":PALETTE[ordinary++%PALETTE.length];
        const start=at;
        at+=100*item.count/total;
        return {...item,color,start,end:at,percent:Math.round(100*item.count/total)};
    });
    return {total,items:decorated,gradient:"conic-gradient("+decorated.map(r=>`${r.color} ${r.start}% ${r.end}%`).join(",")+")"};
}
export function salesChart(rows=[]) {
    const ordered=rows.filter(r=>r.count>0).slice().sort((a,b)=>b.count-a.count||a.label.localeCompare(b.label)).slice(0,5);
    const maximum=Math.max(1,...ordered.map(r=>r.count));
    return ordered.map((r,i)=>({...r,width:100*r.count/maximum,color:PALETTE[i%PALETTE.length]}));
}
