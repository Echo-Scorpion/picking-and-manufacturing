import {$, api, copy, fmt, html, icon, list, parse, save, seconds, table} from "./elements.js";

let generation=0;
const results=new Map();
const section=(title,body,name)=>`<div class="card result"><div class="panel-title"><h3>${title}</h3>
  <button class="quiet" data-download="${name}">${icon("download",15)} Export JSON</button></div>${body}</div>`;
const report=(h,r)=>'<div class="scroll">'+table(h,r)+'</div>';
function stressResult(r) {
  const title=r.complete ? `Worst case · ${seconds(r.worst_labor_s)} labor · ${r.max_late} late · ${seconds(r.worst_starvation_s)} starved` :
    "Incomplete schedule · Service cannot be established";
  const rows=r.cases.map(c=>[c.trip?"Trip "+c.trip:"No delay",seconds(c.labor_s),
    c.status==="simulated"?list(c.late):"Incomplete",seconds(c.starvation_s),seconds(c.production_end_s),
    `<button class="inspect" data-disruption="${c.trip}">Inspect ${icon("right",13)}</button>`]);
  return section(title,`<p>Each run adds ${seconds(r.delay_s)} to one trip in a fresh replay. All times are modeled.</p>`+
    report(["Delayed trip","Labor","Late kits","Starved","Last job",""],rows),"stress");
}
function searchResult(r) {
  const title=r.qualified ? `${r.qualified} of ${r.evaluated} groups meet the limits` : "No safe grouping found within this search";
  const detail=`<p>${r.exhaustive?"All":"First"} ${r.evaluated} groupings · ${r.on_time} on time before delays · ${r.delay_cases} delays tested · ${r.rejected} excluded</p>`;
  const rec=r.best ? `<div class="choice"><div><strong>Group sizes · ${r.best.groups.join(" / ")}</strong>
    <p>Worst modeled labor ${seconds(r.best.worst_labor_s)} · Maximum starvation ${seconds(r.best.worst_starvation_s)} · ${r.best.walk_m} m walked</p></div>
    <button class="solid" id="applyGroups">Use in proposal</button></div>` :
    "<p>Try another layout, a different idle limit or a smaller wave.</p>";
  return section(title,detail+rec+(r.reasons.length?"<p>"+list(r.reasons)+"</p>":""),"search");
}
function sweepResult(r) {
  const fmtMethod=m=>m.status==="simulated" ? `${fmt(m.labor_s)} / ${m.late.length} / ${fmt(m.starvation_s)}`:"Incomplete";
  const rows=r.rows.map(row=>{
    return [seconds(row.value),...["individual","cluster","batch"].map(k=>fmtMethod(row.methods[k])),
      ...["labor_s","starvation_s"].map(field=>row.leaders[field]?list(row.leaders[field]):"Unknown")];
  });
  const subtitle={cycle_s:"Machine cycle",bench_sort_s:"Bench sort",tote_drop_s:"Tote placement"};
  const switches=[];
  for(let i=1;i<r.rows.length;i++) {
    const a=r.rows[i-1], b=r.rows[i];
    for(const [field,name] of [["labor_s","Lowest labor"],["starvation_s","Least starvation"]]){
      const old=a.leaders[field],now=b.leaders[field];
      if(old&&now&&old.join()!==now.join())
        switches.push(`${name} changes from ${list(old)} at ${seconds(a.value)} to ${list(now)} at ${seconds(b.value)}.`);
    }
  }
  return section("Labor, misses and starvation",
    (switches.length?"<p><strong>"+switches.join(" ")+"</strong></p>":"")+
    "<p>Read each cell as modeled labor seconds / late kits / starved seconds. Lowest labor can still miss deadlines.</p>"+
    report([subtitle[r.variable],"Individual","Cluster","Batch","Least labor","Least starvation"],rows),"sweep");
}
function sequenceResult(r) {
  const {plan}=r;
  const rows=plan.production.map(s=>[html(s.id),html(s.center),seconds(s.start_s),seconds(s.end_s)]);
  return section(`${html(r.method)} · ${html(r.status)}`,
    `<p>Final completion from ${seconds(r.baseline_end_s)} to ${seconds(plan.production_end_s)}. The replay holds all checked handoffs fixed.</p>`+
    report(["Job","Work center","Start","End"],rows),"sequence");
}

function trialResult(r) {
  const {order_balance:b}=r;
  const labels={labor_s:"Labor (s)",elapsed_s:"Elapsed (s)",walk_m:"Walk (m)",late:"Late kits",
    urgent_late:"Urgent late",starvation_s:"Starved (s)",mispicks:"Mispicks",corrections:"Corrections",
    correct_per_labor_hour:"Correct kits / labor hour"};
  const rows=Object.entries(r.paired_deltas).map(([k,v])=>[labels[k],fmt(v.mean),
    fmt(v.median),fmt(v.minimum),fmt(v.maximum),fmt(v.stdev)]);
  return section(`Reported · ${r.paired_blocks} matched block${r.paired_blocks===1?"":"s"}`,
    `<p>Candidate minus current. Current ran first ${b.current_first} times. Candidate ran first ${b.candidate_first} times.</p>`+
    report(["Metric","Mean","Median","Min","Max","Sample SD"],rows)+
    "<p>Variation describes the supplied blocks. A single block cannot estimate between-block variation.</p>","trial");
}
function proofResult(r,example) {
  const rows=r.jobs.map(j=>[html(j.id),html(j.status),html(j.center??"—"),
    j.lots?.map(l=>html(l.sku)+" · "+html(l.lot)+" × "+fmt(l.qty)).join("<br>")??"—",
    seconds(j.allocated_s),seconds(j.checked_s),seconds(j.delivered_s),
    html(j.reason??"Checked lot allocation and delivery match")]);
  return section((example?"Held stock example":"Reported evidence")+` · ${r.confirmed.length} of ${rows.length} handoffs confirmed`,
    `<p>Revision ${html(r.revision)} · Known by ${seconds(r.as_of_s)} · This check covers material at the work center. Machine availability needs a separate schedule.</p>`+
    report(["Job","Status","Center","Item · Lot × Units","Allocated","Checked","Delivered","Reason"],rows),"proof");
}

export function resetExperiments() {
  generation++;
  for(const k of ["stress","search","sequence","sweep","proof"]) {
    $(k+"Result").replaceChildren();
    results.delete(k);
  }
}
function whole(id) {
  if(!$(id).checkValidity() || $(id).value==="")throw new Error("Enter a valid whole number of seconds.");
  return $(id).valueAsNumber;
}
export async function readFile(file) {
  if(!file || file.size > 1_900_000)throw new Error("Use a file smaller than 1.9 MB.");
  return new TextDecoder("utf-8",{fatal:true}).decode(await file.arrayBuffer());
}

export function initExperiments(get,apply) {
  const tickets={};
  function wire(button,kind,operation,body,view) {
    const target=$(kind+"Result");
    $(button).onclick=async()=>{
      const ticket=tickets[kind]=Symbol();
      const stamp=generation;
      const current=()=>ticket===tickets[kind]&&(stamp===generation||kind==="trial");
      const {scenario,plans}=get(), {layout,policy}=plans[1];
      $(button).disabled=true;
      target.innerHTML='<p class="loading" role="status">Calculating…</p>';
      try{
        const data=await body({scenario,layout,policy});
        if(!current())return;
        const result=await api(operation,data);
        if(!current())return;
        results.set(kind,{result,data});
        target.innerHTML=view(result,button==="tryProof");
        for(const el of target.querySelectorAll("[data-download]"))
          el.onclick=()=>save(kind+".json",result);
        for(const el of target.querySelectorAll("[data-disruption]"))el.onclick=()=>{
          const next=copy(plans[1]);
          const trip=+el.dataset.disruption;
          if(trip)next.disruption={trip,delay_s:result.delay_s};
          else delete next.disruption;
          apply(next,trip);
        };
        if(kind==="search"&&result.best) $("applyGroups").onclick=()=>{
          apply({layout,policy:{kind:"groups",groups:result.best.groups}});
        };
      }catch(err){
        if(current())target.innerHTML=`<div class="notice error" role="alert">${html(err.message)}</div>`;
      }finally{$(button).disabled=false;}
    };
  }
  wire("runStress","stress","stress",p=>({...p,delay_s:whole("shock")}),stressResult);
  wire("runSearch","search","search",({scenario,layout})=>({scenario,layout,
    idle_limit_s:whole("idle"),delay_s:whole("shock")}),searchResult);
  wire("runSweep","sweep","sweep",({scenario,layout})=>({scenario,layout,variable:$("variable").value}),sweepResult);
  wire("runSequence","sequence","sequence",p=>({...p,disruption:get().plans[1].disruption}),sequenceResult);
  wire("tryProof","proof","audit",async()=>({scenario:get().samples.stock,
    evidence:await (await fetch("/handoffs.json")).json()}),proofResult);
  wire("trialFile","trial","trials",async()=>({csv:await readFile($("trialFile").files[0])}),trialResult);
  wire("proofFile","proof","audit",async({scenario})=>({scenario,
    evidence:await parse(await readFile($("proofFile").files[0]))}),proofResult);
  for(const [btn,key] of [["importTrials","trialFile"],["importProof","proofFile"]]){
    const el=$(key);
    el.onchange=el.onclick;
    el.onclick=null;
    $(btn).onclick=()=>{el.value="";el.click();};
  }
}
