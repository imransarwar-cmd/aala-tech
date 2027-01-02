/** @odoo-module **/
import { Component, onWillStart, useState } from "@odoo/owl";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { makeDemoSnapshot } from "./demo_data";
import { stageChart, salesChart } from "./chart_data";

const model = "crm.lead";
const EMPTY = {
    user: "", company: "", today: "", next_day: "", cards: [], queues: [],
    workload: [], rows: [], options: {}, total: 0, offset: 0, limit: 25,
    open_count: 0, domain: [], summary: {}, charts: {}, can_followup: false,
};

export class AalaCrmDashboard extends Component {
    static template = "dvz_crm_dashboard.Dashboard";
    static props = ["*"];
    setup() {
        this.orm = useService("orm");
        this.action = useService("action");
        this.notification = useService("notification");
        this.state = useState({
            tab: "Dashboard", data: {...EMPTY}, filter: "all", query: "",
            team: "", sales: "", stage: "", system: "", brand: "", area: "", presales: "",
            sort: "recent", group: "stage_id", offset: 0, loading: true, error: "",
            demo: false, sampleDetail: null,
        });
        this.request = 0;
        onWillStart(() => this.reload());
    }
    get tabs() {
        return [
            {name: "Dashboard", icon: "fa-th-large"},
            {name: "Daily activity", icon: "fa-calendar-check-o", hide: !this.state.data.can_followup},
            {name: "Inquiries", icon: "fa-list-alt"},
            {name: "Reports", icon: "fa-bar-chart"},
            {name: "Pipeline", icon: "fa-line-chart"},
            {name: "Team", icon: "fa-users"},
            {name: "Recent updates", icon: "fa-history"},
        ].filter(t => !t.hide);
    }
    get title() {
        return {"Dashboard":"CRM overview","Daily activity":"Daily CRM activity","Inquiries":"Inquiry register",
                "Reports":"CRM reports","Pipeline":"Sales pipeline","Team":"Team workload","Recent updates":"Recently updated CRM records"}[this.state.tab];
    }
    get initials() {
        return this.state.data.user.split(/\s+/).slice(0, 2).map(v => v[0] || "").join("").toUpperCase();
    }
    get filterChoices() {
        return [
            ["all","All active inquiries"], ["open","Open"], ["plan","Today's plan"], ["closed_today","Closed today"],
            ["next","Next workday"], ["blocked","Blocked"], ["overdue","Overdue"], ["unassigned","Unassigned"],
            ...(this.state.data.can_followup ? [["followup","Follow-ups due"]] : []),
            ["my","My open CRM"], ["pipeline","Open opportunities"], ["won","Won"], ["archived","Archived"],
        ];
    }
    get selectors() {
        return [
            ["team","All teams"], ["sales","All salespeople"], ["presales","All presales"],
            ["stage","All stages"], ["system","All systems"], ["brand","All brands"], ["area","All areas"],
        ].filter(([k]) => this.state.data.options[k] && this.state.data.options[k].length);
    }
    get reportRows() {
        const obj = this.state.data.summary[this.state.group];
        return obj ? obj.rows.slice().sort((a,b) => b.count-a.count || a.label.localeCompare(b.label)) : [];
    }
    get stageGraphic() {
        return stageChart(this.state.data.charts?.stage || []);
    }
    get salesGraphic() {
        return salesChart(this.state.data.charts?.sales || []);
    }
    async toggleDemo() {
        this.state.demo = !this.state.demo;
        this.state.sampleDetail = null;
        await this.setTab("Dashboard");
    }
    async chartFilter(key, id) {
        if (id === null) return;
        this.clearFilters();
        this.state.filter = key === "sales" ? "open" : "all";
        this.state[key] = String(id);
        await this.reload();
    }
    closeSample() {
        this.state.sampleDetail = null;
    }
    async reload() {
        const serial = ++this.request;
        this.state.loading = true;
        this.state.error = "";
        const options = {
            filter: this.state.filter, query: this.state.query,
            sort: this.state.sort, offset: this.state.offset,
        };
        for (const k of ["team","sales","stage","system","brand","area","presales"]) {
            if (this.state[k] !== "") {
                options[k] = Number(this.state[k]);
            }
        }
        try {
            const result = this.state.demo ? makeDemoSnapshot(options) : await this.orm.call(model, "dvz_dashboard_snapshot", [options]);
            if (serial !== this.request) return;
            this.state.data = result;
            this.state.offset = result.offset;
        } catch (e) {
            if (serial !== this.request) return;
            this.state.error = e?.data?.message || e?.message || "Could not load CRM dashboard.";
            this.state.data = {...EMPTY};
        } finally {
            if (serial === this.request) this.state.loading = false;
        }
    }
    clearFilters() {
        for (const k of ["query","team","sales","stage","system","brand","area","presales"]) {
            this.state[k] = "";
        }
        this.state.offset = 0;
    }
    async setTab(name) {
        this.state.tab = name;
        this.clearFilters();
        this.state.filter = {"Daily activity":"followup","Pipeline":"pipeline","Team":"open"}[name] || "all";
        this.state.sort = name === "Daily activity" ? "due" : "recent";
        await this.reload();
    }
    async chooseFilter(key) {
        this.clearFilters();
        this.state.filter = key;
        await this.reload();
    }
    async filterTeam(id) {
        this.clearFilters();
        this.state.filter = "open";
        this.state.team = String(id);
        await this.reload();
    }
    async changeFilter(k, event) {
        this.state[k] = event.target.value;
        this.state.offset = 0;
        await this.reload();
    }
    async search(ev) {
        ev.preventDefault();
        this.state.offset = 0;
        await this.reload();
    }
    async reset() {
        await this.setTab(this.state.tab);
    }
    async page(direction) {
        this.state.offset = Math.max(0, this.state.offset + direction*this.state.data.limit);
        await this.reload();
    }
    async drill(item) {
        const field = {stage_id:"stage",user_id:"sales",team_id:"team"}[this.state.group];
        if (!field) return;
        this.state[field] = String(item.id);
        this.state.offset = 0;
        this.state.tab = "Inquiries";
        await this.reload();
    }
    async detail(row) {
        if (this.state.demo) {
            this.state.sampleDetail = row;
            return;
        }
        await this.action.doAction({
            type:"ir.actions.act_window", name:row.title, res_model:model, res_id:row.id,
            views:[[false,"form"]], target:"new", context:{active_test:false, form_view_initial_mode:"readonly"},
        }, {onClose:()=>this.reload()});
    }
    openList() {
        if (this.state.demo) {
            // Export every matching fixture row, never query the live database.
            const options={filter:this.state.filter,query:this.state.query,sort:this.state.sort};
            for(const k of ["team","sales","stage","system","brand","area","presales"]) {
                if(this.state[k] !== "") options[k]=Number(this.state[k]);
            }
            let data=makeDemoSnapshot(options), rows=[...data.rows];
            for(let i=data.limit;i<data.total;i+=data.limit) rows.push(...makeDemoSnapshot({...options,offset:i}).rows);
            const fields=["code","customer","project","status","system","brand","activity","sales","presales","team","inquiry","stage","due","closing","remarks"];
            const quote=(v)=>'"'+String(v??"").replace(/"/g,'""')+'"';
            const content=[fields.map(quote).join(","),...rows.map(r=>fields.map(k=>quote(r[k])).join(","))].join("\r\n");
            const url=URL.createObjectURL(new Blob(["\ufeff",content],{type:"text/csv;charset=utf-8"}));
            const link=document.createElement("a");
            link.href=url;link.download="Aala_CRM_Dummy_Data.csv";document.body.appendChild(link);link.click();link.remove();
            setTimeout(()=>URL.revokeObjectURL(url),1000);
            return;
        }
        return this.action.doAction({
            type:"ir.actions.act_window", name:"CRM records", res_model:model,
            domain:this.state.data.domain, views:[[false,"list"],[false,"form"]],
            context:{active_test:false}, target:"current",
        });
    }
}
registry.category("actions").add("dvz_crm_dashboard.dashboard", AalaCrmDashboard);
