import {$, fmt, html, icon, label, list, seconds, table} from "./elements.js";

export function jobs(runs,selected) {
  const [a,b]=runs;
  const exception=j=>j.late || j.starved_s>0 || j.reason;
  const filter=$("filter").value, term=$("find").value.toLowerCase();
  const rows=[];
  for(const [n,job] of b.jobs.entries()) {
    const old=a.jobs[n];
    if(!job.id.toLowerCase().includes(term))continue;
    if(filter==="exceptions" && !exception(job)&&!exception(old))continue;
    if(filter==="priority" && !job.priority)continue;
    const delta=job.handoff_s==null||old.handoff_s==null ? null : job.handoff_s-old.handoff_s;
    const status=job.late==null ? (job.state==="cancelled"?"Canceled":"Pending"):
      job.late ? "Late":"On time";
    const control=(slot,j)=>`<button class="cell-value" data-plan="${slot}" data-job="${html(j.id)}"
      aria-label="${label(slot)} ${html(j.id)} handoff ${seconds(j.handoff_s)}">${fmt(j.handoff_s)}
      ${j.late?'<span class="late-flag">Late</span>':""}</button>`;
    rows.push(`<tr class="${selected.id===job.id?"selected":""}">
      <th scope="row"><button class="job" data-job="${html(job.id)}" data-plan="1">${html(job.id)}
      ${job.priority?'<span class="urgent">Rush</span>':""}</button></th>
      <td>${fmt(job.due_s)}</td><td>${control(0,old)}</td><td>${control(1,job)}</td>
      <td>${delta==null?"—":(delta>0?"+":"")+fmt(delta)}</td>
      <td>${fmt(job.start_s)}</td><td>${fmt(job.queue_s)}</td>
      <td>${job.starved_s?'<strong class="amber">'+fmt(job.starved_s)+'</strong>':fmt(job.starved_s)}</td>
      <td><span class="pill ${job.late==null?"":job.late?"bad":"ok"}">${status}</span></td>
      <td><button class="icon" aria-label="Inspect ${html(job.id)}" data-info="${html(job.id)}">${icon("right",15)}</button></td></tr>`);
  }
  $("jobCount").textContent=`${rows.length}${rows.length===b.jobs.length?"":" / "+b.jobs.length}`;
  $("jobs").innerHTML=rows.length?`<table><caption class="sr-only">Modeled seconds. Start, queue, starvation and status refer to the proposal.</caption>
    <thead><tr><th>Job</th><th>Due</th><th>A · Handoff</th><th>B · Handoff</th>
    <th>Change</th><th>B · Start</th><th>B · Queue</th><th>B · Starved</th><th>B · Kit</th><th></th></tr></thead>
    <tbody>${rows.join("")}</tbody></table>`:'<p class="blank">No jobs match. Clear the search or change the filter.</p>';
}

export function material(runs) {
  const target=$("material");
  if(!runs[0].stock) {
    target.innerHTML='<p class="assumption">Stock assumed available · All results are modeled. No inventory or handoffs have been confirmed.</p>';
    return;
  }
  const rows=runs.flatMap((r,i)=>r.stock.lots.map(lot=>[label(i),html(lot.sku),html(lot.lot),
    fmt(lot.received),fmt(lot.held),fmt(lot.back),fmt(lot.transit),fmt(lot.free),
    fmt(Object.values(lot.reserved).reduce((sum,q)=>sum+q,0)),fmt(lot.issued),fmt(lot.returned)]));
  const events=runs[1].stock.history.map(e=>[seconds(e.at_s),html(e.id),html(e.kind),html(e.sku),html(e.lot),fmt(e.each)]);
  target.innerHTML=`<section class="card table-panel">
    <div class="panel-title"><h2>Material balance</h2><span>Modeled units at each replay cutoff</span></div>
    <div class="scroll">${table(["Plan","Item","Lot","Received","Held","Back stock","In transit","Free","Reserved","Issued","Returned"],rows)}</div>
    <details class="fold"><summary>Proposal stock events</summary><div class="scroll">${table(["At","Event","Action","Item","Lot","Units"],events)}</div></details>
    <p class="assumption">Issued stock includes allocations awaiting reconciliation. Use Evidence for reported deliveries.</p>
    </section>`;
}

function dl(entries) {
  return "<dl>"+entries.map(([k,v])=>`<div><dt>${html(k)}</dt><dd>${v}</dd></div>`).join("")+"</dl>";
}
function materialFlow(job) {
  return (job.material_flow??[]).map((item,index)=>{
    const q=item.at_release;
    const eligible=Math.min(item.required,q.eligible);
    const opening=[
      ["Received",q.received],["On hold",q.held],["Cleared on hand",q.cleared],
      ["Back stock",q.back],["In transit",q.transit],["Reserved elsewhere",q.reserved_elsewhere],
      ["Reserved for this job",q.reserved_for_job],["Free",q.free],["Previously issued",q.issued],
      ["Returned",q.returned],["Withheld for delayed records",q.withheld]
    ].filter(([name,count])=>count || ["Received","Cleared on hand","Free"].includes(name));
    return `<details class="fold flow" ${index===0?"open":""}>
      <summary>${html(item.sku)} · ${fmt(eligible)} of ${fmt(item.required)} eligible at release</summary>
      <p>Stock at ${seconds(job.release_s)}, before this round of dispatches. Other jobs can claim free units.</p>
      ${dl(opening.map(([name,count])=>[name,fmt(count)]))}
      <p>Modeled units for ${html(job.id)} through the final check and handoff</p>
      ${dl([["Allocated",fmt(item.allocated)],["Checked",fmt(item.checked)],
        ["Delivered",fmt(item.delivered)],["Usable at machine start",item.usable_at_start==null?"Unknown":fmt(item.usable_at_start)]])}
    </details>`;
  }).join("");
}
export function inspect(s,runs,selected) {
  const {i,id}=selected;
  const rows=runs.map(r=>r.jobs.find(j=>j.id===id)), j=rows[i];
  const trip=runs[i].trips[j.trip-1];
  const order=s.orders.find(o=>o.id===id);
  const fields=[
    ["Released","release_s"],["Dispatched","dispatch_s"],["Final check","checked_s"],
    ["Delivered","handoff_s"],["Kit due","due_s"],["Machine available","machine_ready_s"],
    ["Starved","starved_s"],["Kit queue","queue_s"],["Started","start_s"],["Finished","end_s"]];
  const phase=fields.map(([key,field])=>[key,...rows.map(job=>seconds(job[field]))]);
  const stage=runs[i].production.find(r=>r.id===id);
  const gaps=stage?.gaps?.map(([a,b])=>fmt(a)+"–"+fmt(b)+" s").join(", ");
  const narrative=j.reason?html(j.reason):gaps?
    `${html(j.center)} was staffed and waiting for this kit at ${gaps}. The final check ended at ${seconds(j.checked_s)}. Delivery followed at ${seconds(j.handoff_s)}.`:
    j.start_s!=null?`Material arrived at ${seconds(j.handoff_s)}. ${html(j.center)} began this job at ${seconds(j.start_s)}.`:
    "There is no machine schedule. Machine delay is unknown.";
  const body=[
    `<p class="kicker">Modeled seconds · ${label(i)}</p><p>${narrative}</p>`,
    table(["Milestone","A · Baseline","B · Proposal"],phase),
    "<h3>Material</h3>",
    dl([["Demand",order.lines.map(l=>html(l.sku)+" × "+l.qty).join(", ")],
      ["Supply",j.supply_status==="assumed"?"Assumed available":html(j.supply_status)],
      ...(s.supply?[["Stock eligible",seconds(j.stock_ready_s)],["Waiting for stock",seconds(j.material_wait_s)]]:[]),
      ...(j.stock_waits??[]).map(w=>["Short at "+seconds(w.start_s),
        Object.entries(w.short).map(([sku,q])=>html(sku)+" × "+q).join(", ")]),
      ...(j.short?[["Missing",Object.entries(j.short).map(([sku,q])=>html(sku)+" × "+q).join(", ")]]:[]),
      ...(j.allocation?[["Lots",j.allocation.map(l=>html(l.sku)+" · "+html(l.lot)+" × "+l.qty).join(", ")]]:[])
    ]),
    materialFlow(j),
    "<h3>Job history</h3>",
    table(["State","Modeled time"],j.history.map(e=>[html(e.state.replaceAll("_"," ")),seconds(e.at_s)]))
  ];

  if(trip){
    const segments=trip.segments.map(x=>[html(x.kind)+(x.job?" · "+html(x.job):""),
      html(x.resource),fmt(x.start_s),fmt(x.end_s),fmt(x.end_s-x.start_s)]);
    const totals=new Map();
    for (const segment of trip.segments)
      totals.set(segment.kind,(totals.get(segment.kind)??0)+segment.end_s-segment.start_s);
    body.push(`<h3>Trip ${trip.trip} · ${html(trip.mode)}</h3>`,
      dl([["Shared with",list(trip.orders.filter(k=>k!==id))],["Picker",html(trip.worker)],
        ["Route",trip.route.path.map(html).join(" → ")],
        ...trip.corrections.map(c=>["Repick · "+c.job,c.route.path.map(html).join(" → ")]),
        ["Total walked",fmt(trip.walk_m)+" m"],
        ["Lines",fmt(trip.load.max_picks)],
        ...(trip.route.legs.length&&trip.segments.some(e=>e.kind==="disruption")?
          [["Travel ended",seconds(trip.route.legs.at(-1).arrive_s)]]:[]),
        ["Ready for bench",seconds(trip.returned_s)],
        ["Waiting for bench",seconds(trip.bench_start_s-trip.returned_s)],
        ...[...totals].map(([k,v])=>[k[0].toUpperCase()+k.slice(1),seconds(v)])]),
      "<h3>Work log</h3><p>All work on the trip, including other kits and rechecks. Staffing gaps are off the clock.</p>",
      '<div class="scroll">'+table(["Task","Worker","Start","End","Time"],segments)+'</div>');
  }
  const r=runs[i];
  if (r.storage.free_slots!=null || r.storage.moves.length) {
    body.push("<h3>Storage</h3>",dl([
      ["Mode",html(r.storage.mode)],["Vacant slots",fmt(r.storage.free_slots)],
      ["Closed slots",fmt(r.storage.closed_slots)],
      ...r.storage.moves.map(m=>[m.sku+" · "+seconds(m.at_s),html(m.from)+" → "+html(m.location)])
    ]));
  }
  if(j.center && Object.keys(r.unavailable_s[j.center]).length) {
    body.push("<h3>Machine interruptions</h3>",
      dl(Object.entries(r.unavailable_s[j.center]).map(([k,v])=>[k,seconds(v)])));
  }
  body.push("<h3>Whole plan · Labor</h3>",dl([["Pickers",seconds(r.picker_labor_s)],
    ["Bench",seconds(r.bench_labor_s)],["Relocation",seconds(r.move_labor_s)],
    ["Replenishment",seconds(r.replenishment_labor_s)],["Total",seconds(r.labor_s)],
    ["Kits / labor hour",fmt(r.correct_per_labor_hour)],
    ["Bench queue",seconds(r.bench_wait_s)]]));
  $("detailTitle").textContent=id+" · "+label(i);
  $("detailBody").innerHTML=body.join("");
  $("detail").showModal();
  $("detailBody").scrollTop=0;
}

export function help(s,runs) {
  $("detailTitle").textContent="Reading the comparison";
  $("detailBody").innerHTML=`<p>${html(s.note??s.name)}</p><h3>Compare the same work</h3>
    <p>Plan A is the baseline. Plan B is the proposal. The large values show B. The signed changes subtract A from B. Both plans share demand, deadlines, resources and calendars.</p>
    <p>Start with the same policy on each layout to isolate walking distance. Then hold layout fixed and change picking policy. Edit scenario to copy a layout, change rates or add a delay.</p>
    <h3>Follow a job</h3>
    <p>Choose a picker trip, machine bar, amber wait or handoff value. Inspect shows checks, delivery, machine availability and the work log. Use the arrow keys on a timeline bar to move between jobs.</p>
    <p>All simulated time is in modeled seconds. The line starves only while staffed and waiting for material. Queue time runs from delivery to processing. Unavailable windows include planned closures. A dash means unknown or inapplicable.</p>
    <h3>Test the choice</h3>
    <p>Under Stress tests, delay one trip at a time. Compare lateness and line starvation first. A policy that saves labor can increase both. Group search starts from the unshocked proposal layout.</p>
    <h3>Keep a copy</h3><p>Export study saves the inputs, plan settings and calculated output. Import recomputes the results. This page keeps changes in memory until you close or reload it. Use fictional, de-identified examples.</p>
    <h3>Assumptions</h3>${dl([["Revision",html(s.revision)],["Line checks",seconds(s.rates.check_s)+" per kit"],
      ["Pick time",seconds(s.rates.pick_s)+" per line"],["Supply",s.supply?"Explicit events":"Assumed"],
      ["Baseline trips",fmt(runs[0].trips.length)],["Proposal trips",fmt(runs[1].trips.length)]])}`;
  $("detail").showModal();
  $("detailBody").scrollTop=0;
}
