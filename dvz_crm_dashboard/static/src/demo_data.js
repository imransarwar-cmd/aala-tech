/** @odoo-module **/

// Isolated V4 practice records. No ORM calls, accounts, business records,
// quotation sequences or credentials are created. The four first project
// names and codes come from the supplied LOCAL-PRACTICE reference.
const TODAY = "2026-12-27";
const NEXT = "2026-12-28";
const TEAMS = ["Control & Automation", "Extra Low Voltage (ELV)", "MEP", "Maintenance"];
const SALES = ["Abdulrahim Ibrahim", "Amr ElKeshk", "Jawad Mohammad", "Abdul Raheem"];
const PRESALES = ["Haris Yousaf", "Masna Ayyaz", "Muhammad Zohaib", "Tayyab Akram", "Deva Prasad Rao", "Yousuf Amanullah", "Muhammad Ashraf"];
const STAGES = ["Not started", "Documents reviewed", "Quantity takeoff", "Costing completed", "Under internal review", "Quotation sent", "Negotiation", "Blocked", "Won"];
const CUSTOMERS = ["Crescent Demo Contracting", "Garden Demo Group", "Sample Hospitality Co."];
const extra = [
    ["North Gate Annex",0,"BMS","Honeywell Trend",2,0,0,1,0,"2026-12-27","2026-12-28","Bidding","Quote"],
    ["Garden Residence",0,"KNX","Honeywell KNX",1,1,1,2,1,"2026-12-28","2026-12-28","In Hand","Quote"],
    ["Skyline Business Centre",1,"CCTV","Hikvision",3,2,3,2,2,"2026-12-28","2026-12-29","Bidding","Revised quote"],
    ["Crescent Retail Plaza",0,"GRMS","Honeywell INNCOM",4,0,6,0,0,"2026-12-27","2026-12-27","In Hand","Quote"],
    ["Palm Logistics Hub",2,"HVAC","Carrier",2,1,4,2,1,"2026-12-30","2026-12-30","Bidding","Quote"],
    ["Garden Medical Centre",1,"Access Control","Honeywell",7,3,3,1,2,"2026-12-24","2026-12-27","In Hand","Quote"],
    ["West Park Extension",0,"BMS","Honeywell Trend",5,0,0,1,0,"2026-12-27","2026-12-27","In Hand","Revised quote"],
    ["Atrium Conference Hall",1,"PAVA","Honeywell",4,2,3,2,1,"2026-12-28","2026-12-28","Bidding","Technical submittal"],
    ["Sample City Hotel",0,"GRMS","Honeywell INNCOM",6,1,6,2,0,"2026-12-30","2026-12-29","In Hand","Quote"],
    ["North Gate Plant Room",2,"HVAC","Trane",8,3,4,0,2,"2026-12-27","2026-12-27","In Hand","Quote"],
    ["Crescent Campus",3,"BMS","Honeywell Trend",1,0,5,0,1,"2026-12-27","2026-12-28","In Hand","Maintenance"],
    ["Garden Courtyard",0,"Lighting Control","ABB",2,1,2,1,0,"2026-12-25","2026-12-27","Bidding","Quote"],
    ["Palm Service Centre",3,"UPS","Eaton",7,2,5,1,1,"2026-12-26","2026-12-27","In Hand","Maintenance"],
    ["West Industrial Park",2,"Electrical","Schneider Electric",3,3,4,0,2,"2026-12-29","2026-12-30","Bidding","Quote"],
    ["Sample Hospitality Annex",1,"Fire Alarm","Gent",5,0,3,2,0,"2026-12-30","2026-12-29","In Hand","Quote"],
    ["Crescent Office Tower",0,"BMS","Honeywell Trend",8,1,0,0,0,"2026-12-27","2026-12-27","In Hand","Quote"],
    ["Garden Training Centre",3,"BMS","Honeywell Trend",2,2,5,1,1,"2026-12-28","2026-12-28","In Hand","Maintenance"],
    ["Palm Workshop",2,"HVAC","Carrier",0,3,-1,1,2,"2026-12-29","","Bidding","Quote"],
    ["Sample Exhibition Centre",1,"CCTV","Hanwha",2,0,3,2,1,"2026-12-29","2026-12-30","Bidding","Quote"],
    ["West Park Villas",0,"KNX","GVS",1,1,6,0,0,"2026-12-30","2026-12-31","In Hand","Technical submittal"],
    ["Garden Commercial Block",0,"Energy Meter","Netix",3,2,2,1,2,"2026-12-27","2026-12-28","Bidding","Quote"],
    ["Crescent Data Centre",3,"UPS","Eaton",6,0,5,2,0,"2026-12-29","2026-12-29","In Hand","Quote"],
];
const source = [
    ["Crescent Tower",0,"BMS","Honeywell Trend",0,0,-1,0,0,TODAY,TODAY,"In Hand","Quote"],
    ["Palm Offices",0,"BMS","Honeywell Trend",2,0,0,0,0,"2026-12-26",NEXT,"In Hand","Quote"],
    ["Atrium Hotel",0,"BMS","Honeywell Trend",4,0,0,0,0,TODAY,TODAY,"In Hand","Quote"],
    ["West Park",0,"BMS","Honeywell Trend",5,0,0,1,0,TODAY,TODAY,"In Hand","Quote"],
    ...extra,
];
const cities = ["Riyadh", "Jeddah", "Dammam"];
const DEMO_RECORDS = source.map((v,i) => {
    const [project,team,system,brand,stage,sales,presales,customer,area,due,closing,status,activity] = v;
    const won = stage === 8;
    const remarks = [
        "Awaiting presales assignment.",
        "Review the revised control sequence.",
        "Awaiting independent review.",
        "Quotation issued; reference sample SR 49,500.",
    ][i] || (stage === 7 ? "Waiting for missing customer information." : stage === 4 ? "Ready for technical review." : stage === 8 ? "Sample purchase order confirmed." : "Fictional practice record.");
    return {
        id: i+1, code: `${8201+i}-01`, title: project, project,
        customer:CUSTOMERS[customer], team:TEAMS[team], team_id:team+1,
        system, brand, area:cities[area], activity, status:won?"Won":status,
        sales:SALES[sales], sales_id:sales+1,
        presales:presales<0?"":PRESALES[presales], presales_id:presales+1,
        stage:STAGES[stage], stage_id:stage+1, inquiry:i===1?"2026-12-21":i<4?TODAY:`2026-12-${String(14+i%13).padStart(2,"0")}`,
        due, closing, updated:TODAY, followup:i%4===0?TODAY:"",
        remarks, next:!won&&closing===NEXT, overdue:!won&&!!due&&due<TODAY,
        archived:false, won, closed:won?TODAY:"", type:"opportunity",
    };
});
const keys = ["team","sales","presales","stage","system","brand","area"];
const dictionary = {};
for(const key of keys){
    let vals=[...new Set(DEMO_RECORDS.map(r=>r[key]).filter(Boolean))].sort();
    dictionary[key]=vals.map((label,i)=>({id:i+1,label}));
    for(const row of DEMO_RECORDS) row[key+"_id"]=dictionary[key].find(v=>v.label===row[key])?.id||0;
}
function group(records,key) {
    const map=new Map();
    for(const r of records){
        const id=r[key+"_id"]||0;
        if(!map.has(id)) map.set(id,{id,label:r[key]||"Unassigned",count:0});
        map.get(id).count++;
    }
    return [...map.values()].sort((a,b)=>b.count-a.count||a.label.localeCompare(b.label));
}
const open=r=>!r.archived&&!r.won;
const conditions={
    all:r=>!r.archived, open, plan:r=>!r.archived&&r.closing===TODAY,
    closed_today:r=>r.won&&r.closed===TODAY, next:r=>open(r)&&r.closing===NEXT,
    blocked:r=>open(r)&&r.stage==="Blocked", overdue:r=>r.overdue,
    unassigned:r=>open(r)&&!r.sales, won:r=>r.won, archived:r=>r.archived,
    my:r=>open(r)&&r.sales==="Abdulrahim Ibrahim",
    pipeline:r=>open(r)&&r.type==="opportunity", followup:r=>open(r)&&r.followup&&r.followup<=TODAY,
};

export function makeDemoSnapshot(opts={}) {
    const all=DEMO_RECORDS;
    const opened=all.filter(open);
    const count=k=>all.filter(conditions[k]).length;
    const metrics=[
        ["plan","Today's plan","Expected closing today","purple","fa-calendar"],
        ["closed_today","Closed today","Won in Saudi business day","green","fa-check-circle"],
        ["next","Next workday",NEXT,"blue","fa-calendar-o"],
        ["blocked","Blocked","Blocked / waiting CRM stages","red","fa-exclamation-circle"],
    ];
    const cards=metrics.map(([key,label,sub,tone,icon])=>({key,label,sub,tone,icon,value:count(key)}));
    const queues=[["open","Open inquiries"],["overdue","Overdue"],["unassigned","Unassigned salesperson"],["followup","Follow-ups due"],["won","Won"]].map(([key,label])=>({key,label,count:count(key)}));
    const workload=group(opened,"team").map(t=>{
        const items=opened.filter(r=>r.team_id===t.id);
        const parts=[items.filter(r=>r.closing&&r.closing<=TODAY).length,items.filter(r=>r.closing===NEXT).length,items.filter(r=>!r.closing||(r.closing>TODAY&&r.closing!==NEXT)).length];
        return {...t,parts};
    });
    const max=Math.max(1,...workload.map(t=>t.count));
    workload.forEach(t=>t.widths=t.parts.map(n=>100*n/max));
    const filter=conditions[opts.filter]?opts.filter:"all";
    let rows=all.filter(conditions[filter]);
    for(const key of keys) if(Number.isInteger(opts[key])) rows=rows.filter(r=>r[key+"_id"]===opts[key]);
    const query=String(opts.query||"").trim().toLowerCase();
    if(query) rows=rows.filter(r=>[r.code,r.project,r.customer,r.sales,r.presales,r.team,r.system,r.brand,r.remarks].join(" ").toLowerCase().includes(query));
    const sortKey={recent:"updated",inquiry:"inquiry",due:"due",closing:"closing"}[opts.sort]||"updated";
    rows=rows.slice().sort((a,b)=> (opts.sort==="due"||opts.sort==="closing"?(a[sortKey]||"9999").localeCompare(b[sortKey]||"9999"):b[sortKey].localeCompare(a[sortKey]))||a.id-b.id);
    const total=rows.length, limit=25, offset=Math.min(Math.max(0,opts.offset||0),Math.max(0,Math.floor((total-1)/limit)*limit));
    return {
        user:"Asad Aslam",company:"Aala Tech · Local practice",today:TODAY,next_day:NEXT,cards,queues,workload,
        open_count:opened.length,rows:rows.slice(offset,offset+limit),total,offset,limit,filter,domain:[],
        options:dictionary,can_followup:true,charts:{stage:group(all,"stage"),sales:group(opened,"sales")},
        summary:{stage_id:{label:"CRM stage",rows:group(rows,"stage")},user_id:{label:"Salesperson",rows:group(rows,"sales")},team_id:{label:"Presales team",rows:group(rows,"team")}},
    };
}
