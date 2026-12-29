import {$, api, clean, copy, focusError, html, icon, notice, opts, parse} from "./elements.js";

let draft, advanced, token=0;
const fields=[];
function field(obj, key, name, fallback, settings={}) {
  const ix=fields.push({obj,key,fallback,settings})-1;
  const value=obj[key]??fallback;
  const attr=`data-field="${ix}" aria-label="${html(name)}"`;
  if(settings.options) return `<label>${html(name)}<select ${attr}>${opts(settings.options,value)}</select></label>`;
  if(settings.toggle) return `<label class="checkline"><input type="checkbox" ${attr} ${value?"checked":""}>${html(name)}</label>`;
  const type=settings.text?"text":"number";
  const limits=type==="text"?"":`min="${settings.min??0}" step="1" max="${settings.max??Number.MAX_SAFE_INTEGER}"`;
  return `<label>${html(name)}<input ${attr} value="${html(value??"")}" type="${type}" ${limits}
    ${settings.optional?"":"required"}></label>`;
}
const group=(title, content, open=false)=>`<details class="fold"${open?" open":""}><summary>${html(title)}</summary>
  <div class="fold-content">${content}</div></details>`;
const grid=items=>`<div class="form-grid">${items.join("")}</div>`;
function changes() {
  for(const input of $("fields").querySelectorAll("[data-field]")) {
    const {obj,key,fallback,settings}=fields[+input.dataset.field];
    if(input.value==="" && settings.optional) {
      if (key==="max_orders" && obj.kind==="protected") obj[key]=null;
      else delete obj[key];
      continue;
    }
    const value=settings.toggle ? input.checked : input.type==="number" ? input.valueAsNumber : input.value;
    if (value !== fallback || Object.hasOwn(obj,key)) obj[key]=value;
  }
  for (const plan of draft.plans) {
    if (!plan.disruption?.trip) delete plan.disruption;
    else plan.disruption.delay_s??=2;
    if (plan.policy.max_orders===0) delete plan.policy.max_orders;
  }
}
function forms() {
  fields.length=0;
  const s=draft.scenario, b=draft.plans[1], rates=s.rates;
  s.cart??={};
  const top=grid([field(s,"name","Study name","",{text:true}),field(s,"revision","Revision","1",{text:true})]);
  const rateBox=grid([
    field(rates,"seconds_per_m","Walk (s/m)",1,{min:1}),
    field(rates,"pick_s","Pick (s/line)",2),
    field(rates,"check_s","Final check (s/kit)",2),
    field(s,"delivery_s","Delivery (s/kit)",0),
    field(rates,"tote_drop_s","Tote placement (s/line)",2),
    field(rates,"bench_sort_s","Bench sort (s/line)",2)
  ]);
  const resources=grid([
    field(s,"pickers","Pickers",1,{min:1,max:32}),
    field(s,"sorters","Separate sorters",0,{max:32}),
    field(rates,"totes","Totes per cart",4,{min:1}),
    field(s.cart,"max_picks","Line limit per cart",null,{optional:true,min:1}),
    field(s.cart,"max_orders","Job limit per cart",null,{optional:true,min:1}),
    field(s,"exclusive_aisles","One picker per edge",false,{toggle:true})
  ]);
  const centers=Object.entries(s.centers??{}).map(([key,c])=>`<h4>${html(key)}</h4>`+grid([
    field(c,"opens_s","Opens (s)",0), field(c,"cycle_s","Cycle (s)",20,{min:1}),
    field(c,"sequence","Sequence","fixed",{options:[["fixed","In order"],["ready","First ready"],["priority","Ready, then priority"]]}),
    field(c,"continuous","Uninterrupted work",false,{toggle:true})
  ])).join("")||"<p>Starvation is unknown. Add a center and its calendar in Full JSON.</p>";
  const planBox=draft.plans.map((p,i)=>{
    p.disruption??={};
    const options=[
      field(p.policy,"route","Route","simple",{options:[["simple","Nearest"],["exact","Exact to 10 stops"],["ortools","OR-Tools"]]}),
      field(p.policy,"budget_ms","Solver budget (ms)",100,{min:1,max:5000})
    ];
    if(p.policy.kind!=="groups") {
      options.push(field(p.policy,"dispatch","Dispatch","fifo",
        {options:[["fifo","As listed"],["due","Earliest deadline"],["priority","Rush first"]]}),
        field(p.policy,"reserve_rush","Reserve rush picker",false,{toggle:true}));
      if(["protected","cluster","batch"].includes(p.policy.kind))
        options.push(field(p.policy,"max_orders","Group limit",null,{optional:true,min:1}));
      if(p.policy.kind==="protected") options.push(field(p.policy,"protect","Initial singles",0));
    }
    return `<h4>${i?"B · Proposal":"A · Baseline"}</h4>`+grid([...options,
      field(p.disruption,"trip","Delay trip (0 = off)",0),field(p.disruption,"delay_s","Delay (s)",2)]);
  }).join("")+"<p>Leave the group limit blank to use the full safe cart capacity. Reserve a rush picker only with at least two pickers. A delay is added just before return.</p>";
  const jobs=s.orders.map(o=>`<h4>${html(o.id)}</h4>`+grid([
    field(o,"release_s","Release (s)",0),
    field(o,"due_s","Handoff deadline (s)",0,{min:-999999999}),
    field(o,"priority","Priority",0),
    field(o,"correction_s","Correction (s)",null,{optional:true})
  ])).join("");
  const layout=s.layouts[b.layout];
  const locations=Object.keys(layout.locations);
  const place=grid(locations.map(sku=>field(layout.locations,sku,sku,layout.locations[sku],
    layout.network ? {options:Object.keys(layout.network.nodes)}:{})));
  const slot=`<div class="slot-line"><strong>${html(b.layout)}</strong>
    <button class="outline" type="button" id="duplicate">${icon("plus",15)} Copy layout</button></div>
    <p>${b.layout===draft.plans[0].layout?"Both plans use this layout. Copy it first to keep A fixed. ":""}
    ${layout.network?"Choose a node for each item.":"Set each item’s position in meters."}</p>`+
    grid([field(layout,"storage","Assignment","dedicated",{options:[["dedicated","Dedicated"],["abc","By frequency"],["random","Random"],...(layout.bins?[["chaotic","Chaotic"]]:[])]}),
      field(layout,"seed","Storage seed",0), field(layout,"move_labor_s","Move labor (s)",0)])+place;
  $("fields").innerHTML=top+"<p>Shared inputs apply to both plans. Change revision when the source snapshot changes.</p>"+
    group("Handling times",rateBox,true)+group("Workers & cart limits",resources)+
    group("Proposal layout",slot)+group("Dispatch & disruption",planBox)+
    group("Work centers",centers)+group("Jobs & corrections",
      "<p>Higher priority goes first under rush dispatch. Leave correction blank unless a recheck is needed.</p>"+jobs);
  $("duplicate").onclick=()=>{
    if(!$("editorForm").reportValidity())return;
    changes();
    const name=b.layout+" copy";
    let key=name, n=2;
    while(Object.hasOwn(s.layouts,key))key=name+" "+n++;
    s.layouts[key]=copy(layout);
    b.layout=key;
    forms();
    $("duplicate").closest("details").open=true;
    $("duplicate").focus();
  };
}

function setTab(json) {
  advanced=json;
  $("fields").hidden=json;
  $("advanced").hidden=!json;
  $("editorForm").noValidate=json;
  $("simpleTab").setAttribute("aria-pressed",!json);
  $("jsonTab").setAttribute("aria-pressed",json);
  notice("editError");
  if(json) $("json").value=clean(draft);
  else forms();
}

export function edit(scenario,plans) {
  token++;
  draft=copy({scenario,plans});
  setTab(false);
  $("editor").showModal();
  $("editor").querySelector(".drawer-content").scrollTop=0;
}
export function initEditor(commit) {
  document.querySelectorAll("[data-close]").forEach(el=>el.onclick=()=>el.closest("dialog").close());
  $("editor").onclose=()=>++token;
  $("jsonTab").onclick=()=>{
    if(advanced||!$("editorForm").reportValidity())return;
    changes();
    setTab(true);
    $("json").focus();
  };
  $("simpleTab").onclick=async()=>{
    if (!advanced)return;
    const id=++token;
    try {
      const input=await parse($("json").value);
      const {runs}=await api("compare",input);
      if(id!==token)return;
      draft={scenario:input.scenario,plans:runs.map(r=>({layout:r.layout,policy:r.policy,
        ...(r.disruption.trip?{disruption:r.disruption}:{})}))};
      setTab(false);
    } catch(err) { if(id===token)focusError("editError",err); }
  };
  $("editorForm").onsubmit=async e=>{
    e.preventDefault();
    const id=++token;
    $("apply").disabled=true;
    notice("editError");
    try{
      if(!advanced)changes();
      const input=advanced?await parse($("json").value):draft;
      const result=await api("compare",input);
      if(id!==token)return;
      commit(input.scenario,result);
      $("editor").close();
    }catch(err){ if(id===token)focusError("editError",err); }
    finally{$("apply").disabled=false;}
  };
}
