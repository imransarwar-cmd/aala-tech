/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

const filters = {placement:"PO placement",departments:"Department",systems:"System",brands:"Brand",customer:"Customer",
    project:"Project",suppliers:"Supplier",salesperson:"Salesperson",status:"Status",so:"Sales Order",refs:"PO / RFQ"};
const cards = [
    ["all","Sales lines","All confirmed orders"],["open","Open lines","Still uncovered"],
    ["missing","No PO","Missing or cancelled"],["review","Needs review","RFQ or possible match"],
    ["partial","Partial PO","Balance outstanding"],["placed","PO placed","Fully ordered"],
    ["covered","Other coverage","Stock or delivered"],
];
class PurchaseTracker extends Component {
    static template = "dvz_sale_purchase_tracker.Tracker";
    static props = ["*"];
    setup(){
        this.orm=useService("orm");
        this.action=useService("action");
        
        this.keys=Object.keys(filters);
        this.filters=filters;
        this.size=60;
        this.s=useState({rows:[],company:"",reviewer:false,search:"",from:"",to:"",age:"",
            filter:{},group:"",tab:"all",page:0,detail:null,busy:false,collapsed:{}});
        onWillStart(()=>this.load());
    }
    call(method,args=[]){return this.orm.call("dvz.po.tracker",method,args);}
    async load(){
        this.s.busy=true;
        try {Object.assign(this.s,await this.call("dashboard"));this.reset();}
        finally{this.s.busy=false;}
    }
    selectCard(key){this.s.tab=key;this.reset();}
    reset(){this.s.page=0;this.s.collapsed={};}
    clear(){Object.assign(this.s,{filter:{},group:"",search:"",from:"",to:"",age:"",tab:"all"});this.reset();}
    vals(r,k){const v=r[k];return Array.isArray(v)?v:[v];}
    options(k){return [...new Set(this.s.rows.flatMap(r=>this.vals(r,k)).filter(Boolean))].sort();}
    matches(r,k){
        return k==="all" || (k==="open" && r.open>0) ||
            (k==="missing" && ["missing","cancel"].includes(r.code)) ||
            (k==="review" && ["check","rfq"].includes(r.code)) ||
            (k==="covered" && ["stock","delivered"].includes(r.code)) || r.code===k;
    }
    get report(){
        const s=this.s,query=s.search.trim().toLowerCase();
        const base=s.rows.filter(r=>(!query || [r.part,r.desc,r.so,r.project,r.customer,...r.refs,...r.suppliers].join(" ").toLowerCase().includes(query))
            && (!s.from||r.date>=s.from) && (!s.to||r.date<=s.to) && r.age>=Number(s.age||0)
            && this.keys.every(k=>!s.filter[k]||this.vals(r,k).includes(s.filter[k])));
        const rows=base.filter(r=>this.matches(r,s.tab));
        const groups=new Map();
        for (const r of rows){
            const name=s.group?(this.vals(r,s.group).join(", ")||"Unassigned"):"All";
            if(!groups.has(name))groups.set(name,[]);
            groups.get(name).push(r);
        }
        const page=Math.min(s.page,Math.max(0,Math.ceil(rows.length/this.size)-1));
        let offset=0;
        const shown=[];
        for(const [name,list] of groups){
            const start=Math.max(0,page*this.size-offset);
            const end=Math.min(list.length,(page+1)*this.size-offset);
            if(end>start)shown.push({name,total:list.length,list:list.slice(start,end)});
            offset+=list.length;
        }
        return {rows,shown,page,missing:rows.filter(r=>r.open>0),cards:cards.map(([key,label,hint])=>({key,label,hint,count:base.filter(r=>this.matches(r,key)).length}))};
    }
    fmt(value){return Number(value).toLocaleString(undefined,{maximumFractionDigits:6});}
    open(model,id){
        return this.action.doAction({type:"ir.actions.act_window",res_model:model,res_id:id,views:[[false,"form"]],target:"current"});
    }
    async history(id){
        this.s.busy=true;
        try{this.s.detail=await this.call("history",[id]);}
        finally{this.s.busy=false;}
    }
    async review(p){
        const r=this.s.detail.row;
        const reason=p.manual?"Remove link":window.prompt("Assign this entire purchase line ("+this.fmt(p.qty)+" "+r.unit+") to "+r.so+" / line "+r.line+"? Enter supporting reference. Do not assign shared quantities.");
        if(!reason?.trim() || (p.manual && !window.confirm("Remove this tracker link? The orders will remain unchanged.")))return;
        this.s.busy=true;
        try{
            await this.call("review",[r.id,p.id,reason,Boolean(p.manual)]);
            await this.load();await this.history(r.id);
        }finally{this.s.busy=false;}
    }
    async download(missingOnly=false){
        const ids=(missingOnly?this.report.missing:this.report.rows).map(r=>r.id);
        if(!ids.length)return;
        this.s.busy=true;
        try{
            const data=await this.call("export_excel",[ids,missingOnly]);
            const url=URL.createObjectURL(new Blob([Uint8Array.from(atob(data),c=>c.charCodeAt(0))],
                {type:"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}));
            const a=document.createElement("a");a.href=url;a.download=missingOnly?"Missing_Products.xlsx":"Sales_Order_PO_Tracker.xlsx";
            document.body.appendChild(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),30000);
        }finally{this.s.busy=false;}
    }
}
registry.category("actions").add("dvz_sale_purchase_tracker.dashboard",PurchaseTracker);
