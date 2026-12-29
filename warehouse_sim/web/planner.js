import {$, api, copy, fmt, focusError, html, icon, initIcons, label, notice, opts, parse, save} from "./elements.js";
import {timeline, route, metrics} from "./charts.js";
import {edit, initEditor} from "./editor.js";
import {initExperiments, readFile, resetExperiments} from "./experiments.js";
import {inspect, help, jobs, material} from "./handoffs.js";

const policies = {
  individual: ["Individual", {kind:"individual"}],
  cluster: ["Cluster", {kind:"cluster"}],
  batch: ["Bulk + bench sort", {kind:"batch"}],
  protected: ["Two singles, then pairs", {kind:"protected",protect:2,max_orders:2}],
  pairs: ["Pairs only", {kind:"cluster",max_orders:2}],
  priority: ["Rush first", {kind:"individual",dispatch:"priority"}],
  due: ["Earliest deadline", {kind:"individual",dispatch:"due"}],
  reserve: ["Dedicated rush picker", {kind:"individual",dispatch:"priority",reserve_rush:true}]
};
const state = {samples:{}, key:"eight", selected:{i:1}, stamp:0};
const {selected}=state;
let pending;
const defaults = {
  eight:["individual","protected"],slow:["batch","cluster"],stock:["individual","cluster"],
  refill:["individual","batch"],crossing:["individual","individual"],rush:["individual","priority"],
  shared:["cluster","cluster"],storage:["individual","individual"],recovery:["individual","individual"]
};

function plansFor(s,key) {
  const layouts=Object.keys(s?.layouts||{});
  const methods=defaults[key]||["individual","cluster"];
  return methods.map((m,i)=>({layout:key==="slow"?layouts[0]:layouts[i]||layouts[0],
    policy:{...policies[m][1],...(["crossing","shared"].includes(key)?{route:"exact"}:{})}}));
}
function policyName(p) {
  if (p.kind==="groups")return "Groups "+p.groups.join(" / ");
  if (p.reserve_rush) return p.kind==="individual"&&p.dispatch==="priority" ? "reserve" : "Reserved · "+p.kind;
  if(p.kind==="individual")return p.dispatch==="fifo"?"individual":p.dispatch;
  if(p.dispatch!=="fifo")return p.kind+" · "+p.dispatch;
  if(p.kind==="protected")return p.protect===2&&p.max_orders===2?"protected":
     p.protect+" singles, then "+(p.max_orders??"full cart");
  if(p.kind==="cluster"&&p.max_orders===2)return "pairs";
  return p.max_orders==null?p.kind:p.kind+" · "+p.max_orders;
}
function renderPlans() {
  const s=state.scenario;
  $("plans").innerHTML=state.plans.map(({layout,policy,disruption},i)=>{
    const key=policyName(policy);
    const options=Object.entries(policies).filter(([k])=>k!=="reserve"||s.pickers>1).map(([k,v])=>[k,v[0]]);
    if(!Object.hasOwn(policies,key))options.push([key,key]);
    return `<div class="plan plan${i}">
      <div class="plan-name"><b class="letter">${i?"B":"A"}</b>${label(i)}</div>
      <label><span>Layout</span><select id="layout${i}" aria-label="${label(i)} layout">
        ${opts(Object.keys(s.layouts),layout)}</select></label>
      <label><span>Picking policy</span><select id="policy${i}" aria-label="${label(i)} picking policy">
        ${opts(options,key)}</select></label>
      ${disruption?.trip?`<button class="shock" data-reset="${i}"
        aria-label="Remove delay from ${label(i)} trip ${disruption.trip}, plus ${fmt(disruption.delay_s)} seconds">
        Trip ${disruption.trip} +${fmt(disruption.delay_s)} s ${icon("close",13)}</button>`:""}
    </div>`;
  }).join('<span class="vs" aria-hidden="true">'+icon("arrow",18)+'</span>');
  state.plans.forEach((p,i)=>{
    $("layout"+i).onchange=e=>replacePlan(i,{...p,layout:e.target.value});
    $("policy"+i).onchange=e=>{
      const next=policies[e.target.value]?.[1];
      if(!next)return;
      const policy={...next,route:p.policy.route,budget_ms:p.policy.budget_ms};
      replacePlan(i,{...p,policy});
    };
  });
  for(const el of $("plans").querySelectorAll("[data-reset]"))el.onclick=()=>{
    const i=+el.dataset.reset, p=copy(state.plans[i]);
    delete p.disruption;
    replacePlan(i,p);
  };
}
function changePage() {
  const page=["stress","evidence"].includes(location.hash.slice(1))?location.hash.slice(1):"compare";
  const evidence=page==="evidence";
  for(const tab of document.querySelectorAll("[data-page]")) {
    const current=tab.dataset.page===page;
    $(tab.dataset.page).hidden=!current;
    if(current)tab.setAttribute("aria-current","page");
    else tab.removeAttribute("aria-current");
  }
  $("plans").hidden=evidence;
  $("basis").textContent=evidence?"Reported records":"Modeled seconds";
  $("pageTitle").textContent={compare:"Picking comparison",stress:"Stress tests",evidence:"Evidence"}[page];
  $("export").hidden=evidence;
  window.scrollTo({top:0,behavior:"instant"});
}
function select(i,id,refocus=false) {
  const run=state.runs[i];
  const job=run.jobs.find(j=>j.id===id)||run.jobs[0];
  Object.assign(selected,{i,id:job.id});
  timeline(state.scenario,state.runs,selected);
  route(state.scenario,run,selected);
  jobs(state.runs,selected);
  $("status").textContent=label(i)+" · "+job.id+" selected";
  if(refocus)$("timeline").querySelector(".bar-work.active")?.focus({preventScroll:true});
}
function setSummary() {
  const s=state.scenario, n=s.orders.length, centers=Object.keys(s.centers??{}).length;
  const count=(x,name)=>x+" "+name+(x===1?"":"s");
  $("summary").textContent=[count(n,"job"),count(s.orders.reduce((sum,o)=>sum+o.lines.length,0),"pick"),
    count(s.pickers??1,"picker"),...(s.sorters?[count(s.sorters,"sorter")]:[]),
    centers?count(centers,"work center"):"No machine schedule"].join("   ·   ");
  $("sample").innerHTML=opts([...Object.entries(state.samples).map(([k,v])=>[k,v.name]),
    ...(state.key==="custom"?[["custom",s.name+" · Custom"]]:[])],state.key);
  $("sample").title=s.note||s.name;
  const warnings=[];
  if(state.runs.some(r=>r.status!=="simulated"))warnings.push("Incomplete plan. Check outstanding jobs, supply and staffed windows before comparing totals.");
  if(!centers)warnings.push("Starvation unknown. Add a machine calendar and cycle time to measure production delay.");
  if(state.runs.some(r=>r.jobs.some(j=>j.state==="cancelled")))warnings.push("Canceled jobs are excluded from completion times. Reconcile issued stock.");
  $("comparisonMessage").innerHTML=warnings.map(w=>`<div class="notice warn">${html(w)}</div>`).join("");
}

function commit(s,result,key="custom",trip) {
  const focused=document.activeElement?.id;
  state.stamp++;
  pending?.abort();
  notice("error");
  resetExperiments();
  const {runs}=result;
  const plans=runs.map(r=>({layout:r.layout,policy:r.policy,...(r.disruption.trip?{disruption:r.disruption}:{})}));
  const changed=state.scenario!==s;
  Object.assign(state,{scenario:s,result,runs,plans,key});
  if(changed) {
    $("filter").value="all";
    $("find").value="";
  }
  const candidates=runs[1].jobs;
  const chosen=runs[1].trips.find(t=>t.trip===trip)?.orders[0]||
    candidates.find(j=>j.late||j.reason)?.id||candidates.find(j=>j.starved_s>0)?.id||
    candidates.find(j=>j.priority)?.id||candidates[0].id;
  setSummary();
  renderPlans();
  metrics(runs);
  material(runs);
  select(1,chosen);
  if(focused&&/^(policy|layout)[01]$/.test(focused)) $(focused).focus({preventScroll:true});
}

function busy(value) {
  $("main").setAttribute("aria-busy",value);
  $("edit").disabled=$("export").disabled=value||!state.result;
  for(const el of $("plans").querySelectorAll("select,button"))el.disabled=value;
}
async function request(load,key,trip,goBack=false) {
  const stamp=++state.stamp;
  pending?.abort();
  pending=new AbortController();
  const {signal}=pending;
  busy(true);
  notice("error");
  try{
    const {scenario,plans}=await load();
    if(signal.aborted)return;
    const result=await api("compare",{scenario,plans},signal);
    if(signal.aborted)return;
    commit(scenario,result,key,trip);
    if(goBack)location.hash="compare";
  }catch(err){
    if(stamp!==state.stamp||signal.aborted)return;
    if(state.result) {
      renderPlans();
      $("sample").value=state.key;
    }
    focusError("error",new Error(err.message+(state.result?" The previous comparison is unchanged.":"")));
  }finally{
    if(pending?.signal===signal)busy(false);
  }
}
function replacePlan(i,next,trip,goBack=false) {
  const plans=copy(state.plans);
  plans[i]=next;
  return request(()=>({scenario:state.scenario,plans}),state.key,trip,goBack);
}
function sample(key) {
  const scenario=state.samples[key];
  if(scenario)return request(()=>({scenario,plans:plansFor(scenario,key)}),key);
}
function connect() {
  window.addEventListener("hashchange",changePage);
  document.querySelectorAll('a[href^="#"]').forEach(link=>link.addEventListener("click",e=>{
    if(!link.classList.contains("skip")&&link.hash===location.hash){e.preventDefault();changePage();}
  }));
  $("sample").onchange=e=>sample(e.target.value);
  $("import").onclick=()=>{ $("sourceFile").value="";$("sourceFile").click(); };
  $("sourceFile").onchange=()=>request(async()=>{
    const data=await parse(await readFile($("sourceFile").files[0]));
    if(data.schema==="warehouse.study.v1"&&(!data.basis||data.basis==="modeled"))return data;
    if(data.schema==="warehouse.v1")return {scenario:data,plans:plansFor(data)};
    throw new Error("Expected a modeled study or warehouse.v1 scenario.");
  },"custom",null,true);
  $("export").onclick=()=>{
    const {scenario,plans,result}=state;
    const study={schema:"warehouse.study.v1",basis:"modeled",scenario,plans,result};
    if(new Blob([JSON.stringify(study,null,2)]).size>1450000){
      delete study.result;
      notice("status","Saved the inputs only. Import to recalculate this large study.");
    }
    save("kit-study.json",study);
  };
  $("edit").onclick=()=>edit(state.scenario,state.plans);
  $("help").onclick=()=>help(state.scenario,state.runs);
  $("find").oninput=$("filter").onchange=()=>jobs(state.runs,selected);
  $("compare").addEventListener("click",e=>{
    const button=e.target.closest("button");
    if(!button)return;
    const d=button.dataset;
    if (d.job)select(+d.plan,d.job,e.detail===0);
    if (d.info||button.id==="inspect"){
      if(d.info)select(1,d.info);
      inspect(state.scenario,state.runs,selected);
    }
    if(d.map)select(+d.map,selected.id);
    if(d.step){
      const run=state.runs[selected.i];
      const now=run.jobs.find(j=>j.id===selected.id).trip;
      const next=run.trips[now-1+(+d.step)];
      if(next)select(selected.i,next.orders[0]);
      if(e.detail===0)document.querySelector(`[data-step="${d.step}"]:not([disabled])`)?.focus();
    }
  });
  $("timeline").onkeydown=e=>{
    if(!["ArrowLeft","ArrowRight","ArrowUp","ArrowDown"].includes(e.key))return;
    e.preventDefault();
    const i=selected.i;
    const items=state.runs[i].jobs;
    const n=items.findIndex(j=>j.id===selected.id);
    if(["ArrowUp","ArrowDown"].includes(e.key))select(1-i,selected.id,true);
    else select(i,items[(n+items.length+(e.key==="ArrowLeft"?-1:1))%items.length].id,true);
  };
  initEditor(commit);
  initExperiments(()=>state,(next,trip)=>replacePlan(1,next,trip,true));
}
async function init() {
  initIcons();
  changePage();
  busy(true);
  state.samples=await api("samples");
  connect();
  await sample("eight");
  document.documentElement.dataset.ready="true";
}
init().catch(err=>focusError("error",err));
