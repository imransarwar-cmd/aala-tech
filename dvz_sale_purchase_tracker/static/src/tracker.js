/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";

class PurchaseTracker extends Component {
    static template = "dvz_sale_purchase_tracker.Tracker";
    static props = ["*"];
    setup(){
        this.orm=useService("orm");
        this.action=useService("action");
        

        this.size=60;
        this.s=useState({rows:[],company:"",reviewer:false,search:"",selectedId:null,suggest:false,
            page:0,detail:null,busy:false,expanded:{}});
        onWillStart(()=>this.load());
    }
    call(method,args=[]){return this.orm.call("dvz.po.tracker",method,args);}
    async load(){
        this.s.busy=true;
        try {Object.assign(this.s,await this.call("dashboard"));this.reset();}
        finally{this.s.busy=false;}
    }
    reset(){this.s.page=0;this.s.expanded={};}
    toggleOrder(id){this.s.expanded[id]=!this.s.expanded[id];}
    searchSO(ev){
        this.s.search=ev.target.value;
        this.s.selectedId=null;
        this.s.suggest=true;
        this.reset();
    }
    chooseSO(order){
        this.s.search=order.head.so;
        this.s.selectedId=order.id;
        this.s.suggest=false;
        this.reset();
    }
    clear(){this.s.search="";this.s.selectedId=null;this.s.suggest=false;this.reset();}
    closeOnEscape(ev){if(ev.key==="Escape")this.s.suggest=false;}
    keySO(ev,options){
        if(ev.key==="Enter" && options.length){
            ev.preventDefault();
            this.chooseSO(options.find(o=>o.head.so.toLowerCase()===this.s.search.trim().toLowerCase())||options[0]);
        }
        if(ev.key==="ArrowDown" && options.length){
            ev.preventDefault();
            ev.currentTarget.parentElement.querySelector("button")?.focus();
        }
    }
    hideOptions(ev){
        if(!ev.currentTarget.contains(ev.relatedTarget))this.s.suggest=false;
    }
    get report(){
        const query=this.s.search.trim().toLowerCase();
        const orders=new Map();
        for(const r of this.s.rows){
            if(!(r.open>0))continue;
            if(!orders.has(r.order_id))orders.set(r.order_id,{id:r.order_id,head:r,lines:[]});
            orders.get(r.order_id).lines.push(r);
        }
        const matches=[...orders.values()].filter(o=>o.head.so.toLowerCase().includes(query));
        const visible=this.s.selectedId==null?matches:matches.filter(o=>o.id===this.s.selectedId);
        const total=visible.length;
        const page=Math.min(this.s.page,Math.max(0,Math.ceil(total/this.size)-1));
        const rows=visible.flatMap(o=>o.lines);
        return {suggestions:matches.slice(0,20),rows,missing:rows,total,page,shown:visible.slice(page*this.size,(page+1)*this.size)};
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
