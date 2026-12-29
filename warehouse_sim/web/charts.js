import {$, html, fmt, icon, seconds, label, list} from "./elements.js";

const COLORS = ["#586ca6", "#0a806a"];
const length = (start, end, limit) => `left:${100*start/limit}%;width:${100*(end-start)/limit}%`;
const pct = val => Math.max(0, Math.min(100, val));

export function metrics(runs) {
  const values = [
    ["Total labor", "labor_s", "s", "All workers including moves and replenishment"],
    ["Walking", "walk_m", "m", "Round trips from the dispatch bench"],
    ["Late kits", "late", "", "Checked handoffs after their deadlines"],
    ["Line starvation", "starvation_s", "s", "Staffed machine time lost waiting for material"],
    ["Mean kit queue", "queue_mean_s", "s", "Average time from handoff to machine start"],
    ["Last job ends", "production_end_s", "s", "Time of the last manufacturing completion"]
  ];
  $("metrics").innerHTML = values.map(([name, key, unit, hint]) => {
    const [a,b] = runs.map(r => key === "late" ? (r.elapsed_s==null?null:r.late.length) : r[key]);
    const known = a != null && b != null && runs.every(r => r.status === "simulated");
    const delta = known ? b - a : null;
    const sign = delta < 0 ? "−" : delta > 0 ? "+" : "";
    const change = delta == null ? "—" : delta === 0 ? "Same" : sign + fmt(Math.abs(delta)) + " " + unit;
    return `<article title="${hint}">
      <div class="metric-label">${name}</div>
      <div class="value">${b == null ? '<span class="unknown">Unknown</span>' : fmt(b)+'<small>'+unit+'</small>'}</div>
      <div class="difference"><span class="before" aria-label="Baseline">A · ${a == null ? "—" : fmt(a)+" "+unit}</span>
      <span class="delta ${delta>0?"loss":delta<0?"gain":""}" aria-label="Change">${change}</span></div>
    </article>`;
  }).join("");
}

function closures(calendar, opens, end) {
  let cursor = 0;
  const gaps = [];
  for (const [a,b] of calendar || [[0,end]]) {
    const left = Math.min(end,Math.max(opens,a));
    if (cursor < left) gaps.push([cursor,left]);
    cursor = Math.max(cursor, b);
    if (cursor >= end) break;
  }
  if (cursor < end) gaps.push([cursor,end]);
  return gaps;
}

function scale(runs) {
  let end = 1;
  for (const run of runs) {
    for (const trip of run.trips) end = Math.max(end, trip.end_s);
    for (const stage of run.production) end = Math.max(end, stage.end_s);
  }
  const digits = Math.pow(10, Math.floor(Math.log10(end/5)));
  const step = [1,2,2.5,4,5,10].map(v=>Math.max(1,Math.ceil(v*digits))).find(v=>end<=5*v);
  return Math.ceil(end/step)*step;
}

function track(name, closed, bars, loss, i, max, selected) {
  const closuresHtml = closed.map(([a,b]) =>
    `<i class="closure" style="${length(a,b,max)}" title="Unavailable · ${a}–${b} s"></i>`).join("");
  const work = bars.map(({a,b,id,text,selectedIds,job}) => {
    if (b <= a) return "";
    const title = html(`${label(i)} · ${name} · ${text} · ${a}–${b} s`);
    const active = selected.i === i && selectedIds.includes(selected.id);
    return `<button class="bar-work ${job?"machine":""} ${active?"active":""}"
      style="${length(a,b,max)}" aria-label="${title}" aria-pressed="${active}" title="${title}"
      data-job="${html(active ? selected.id : id)}" data-plan="${i}">
      ${(b-a)/max >= .055 ? "<span>"+html(text)+"</span>" : ""}</button>`;
  }).join("");
  const starved = loss.map(([a,b,key]) => {
    const note = html(`${name} waiting for ${key} · ${a}–${b} s`);
    return `<button class="gap" style="${length(a,b,max)}" aria-label="${note}" title="${note}"
      data-job="${html(key)}" data-plan="${i}"></button>`;
  }).join("");
  return `<div class="lane"><span class="resource" title="${html(name)}">${html(name)}</span>
    <div class="track">${closuresHtml}${work}${starved}</div></div>`;
}

function workerBars(run, name) {
  const bars = [];
  for (const trip of run.trips) {
    let last;
    for (const segment of trip.segments) {
      if(segment.resource !== name) continue;
      if (last && last.b === segment.start_s) {
        last.b = segment.end_s;
      } else {
        last = {a:segment.start_s, b:segment.end_s, id:trip.orders[0],
          selectedIds:trip.orders, text:trip.orders.join(" + ")};
        bars.push(last);
      }
    }
  }
  return bars;
}

export function timeline(s, runs, selected) {
  const max = scale(runs);
  const labels = Array.from({length:6},(_,n)=>`<span style="left:${n*20}%">${fmt(n*max/5)}${n===5?" s":""}</span>`);
  const axis = `<div class="lane"><span class="resource axis-title">Modeled s</span><div class="axis">${labels.join("")}</div></div>`;
  const groups = runs.map((run,i) => {
    let rows = "";
    for (const [kind,count,windows] of [
      ["Picker",s.pickers??1,s.picker_windows],["Bench",s.sorters??0,s.sorter_windows]]) {
      for(let n=1;n<=count;n++) {
        const name = kind+" "+n;
        rows += track(name,closures(windows,0,max),workerBars(run,name),[],i,max,selected);
      }
    }
    for(const [center,data] of Object.entries(s.centers||{})) {
      const steps=run.production.filter(stage=>stage.center===center);
      const bars=steps.flatMap(stage=>stage.spans.map(([a,b])=>({
        a,b,id:stage.id,text:stage.id,job:true,selectedIds:[stage.id]})));
      const loss=steps.flatMap(stage=>stage.gaps.map(([a,b])=>[a,b,stage.id]));
      rows+=track(center,closures(run.center_windows[center],data.opens_s??0,max),bars,loss,i,max,selected);
    }
    return `<div class="lanes plan${i}"><div class="row-title"><b class="letter">${i?"B":"A"}</b>
      ${label(i)}<span>${run.trips.length} trip${run.trips.length===1?"":"s"}</span></div>${rows}</div>`;
  });
  $("timeline").innerHTML=axis+groups.join("");
  explain(runs[selected.i],selected);
}

export function explain(run,selected) {
  const job=run.jobs.find(j=>j.id===selected.id);
  if (!job) return;
  const stage=run.production.find(row=>row.id===job.id);
  const waits=stage?.gaps.map(([a,b])=>fmt(a)+"–"+fmt(b)+" s").join(", ");
  const target=job.center ? html(job.center) : "Machine";
  const reason = job.reason ? html(job.reason) :
    job.failed_s!=null ? `Check failed at ${seconds(job.failed_s)}. Rechecked at ${seconds(job.checked_s)}. Line wait ${seconds(job.starved_s)}.` :
    waits ? `${target} waited ${seconds(job.starved_s)} for the checked kit (${waits}).` :
    job.start_s != null ? `Handoff at ${seconds(job.handoff_s)}. ${target} started at ${seconds(job.start_s)} after ${seconds(job.queue_s)} in queue.` :
    `Handoff at ${seconds(job.handoff_s)}. Starvation unknown without a machine schedule.`;
  $("explanation").innerHTML=`<div class="note-row ${waits?"wait":""}">${icon(waits?"clock":"info",20)}
    <div><strong>${html(job.id)} · ${label(selected.i)}</strong><span>${reason}</span></div>
    <button class="inspect" id="inspect">Inspect ${icon("right",14)}</button></div>`;
}

function racks(trip,run,tint) {
  const {route}=trip;
  const stops = new Map(route.legs.filter(l=>l.picks).map(l=>[l.target,l.picks]));
  if(route.origin_picks) stops.set(0,route.origin_picks);
  const end=route.walk_m/2;
  const max=Math.max(end,1,...Object.values(run.locations).slice(0,5000));
  const x=d=>46+348*d/max;
  let bins="", signs="", detail="";
  const step=Math.max(1,Math.ceil(max/10));
  for(let d=step;d<=max;d+=step) {
    const pos=x(d);
    const width=Math.min(44,348*step/max-4);
    const active=stops.has(d);
    const fill=active?tint:"#dbe4e3";
    const stroke=active?tint:"#c3cfce";
    for(const y of [28,127]) {
      bins+=`<g transform="translate(${pos-width/2} ${y})">
        <rect x="0" y="0" width="${width}" height="30" rx="3" fill="${fill}" stroke="${stroke}" opacity="${active?(y===28?1:.24):1}"/>
        <path d="M4 6H${width-4} M4 24H${width-4} M${width/2} 7V23" stroke="${active?"#ffffff":"#f7faf9"}" stroke-width="1.6" fill="none"/>
      </g>`;
    }
    signs+=`<text x="${pos}" y="174" text-anchor="middle">${fmt(d)}</text>`;
  }
  let last=-30;
  for (const [d,n] of [...stops].sort(([a],[b])=>a-b)) {
    const px=x(d);
    detail+=`<circle cx="${px}" cy="80" r="5.5" fill="white" stroke="${tint}" stroke-width="3">
      <title>${d} m · ${n} pick${n===1?"":"s"}</title></circle>`;
    if(px-last>37 && d>0) {
      detail+=`<path d="M${px} 59v14" stroke="${tint}" stroke-width="1.6" stroke-dasharray="2,2"/>
        <text x="${px}" y="19" fill="${tint}" font-weight="700" text-anchor="middle">${fmt(d)} m</text>`;
      last=px;
    }
  }
  const path=`M46 80H${x(end)} q10 0 10 10v6q0 10 -10 10H46`;
  const arrow=end>0?`<path d="M${x(end/2)-5} 74l9 6-9 6Zm9 26-9 6 9 6Z" fill="${tint}"/>`:"";
  const svg=`${bins}${signs}
    <rect x="14" y="66" width="34" height="54" rx="6" fill="#233e3b"/>
    <path d="m20 88 11-5 11 5-11 5Z M20 88v10l11 5 11-5V88M31 93v10" fill="none" stroke="white" stroke-width="1.4"/>
    <text x="31" y="139" font-weight="600" text-anchor="middle">Bench</text>
    <path d="${path}" fill="none" stroke="${tint}" stroke-width="3" stroke-linejoin="round"/>
    ${arrow}${detail}<text x="375" y="193" text-anchor="middle">Meters</text>`;
  return {svg,path};
}

function networkMap(network,trip,tint) {
  const points=Object.values(network.nodes);
  const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
  const xmin=Math.min(...xs),ymin=Math.min(...ys);
  const dx=Math.max(...xs)-xmin,dy=Math.max(...ys)-ymin;
  const project=([x,y])=>[dx?48+(x-xmin)*326/dx:211,dy?158-(y-ymin)*114/dy:100];
  const point=key=>project(network.nodes[key]);
  const stops=new Set(trip.route.legs.filter(l=>l.picks).map(l=>l.target));
  const path="M"+trip.route.path.map(k=>point(k).join(" ")).join(" L");
  const base=network.edges.map(([a,b])=>`<path d="M${point(a).join(" ")}L${point(b).join(" ")}"/>`).join("");
  const used=new Set(trip.route.legs.map(leg=>JSON.stringify([leg.origin,leg.target])));
  const directions=[...used].map(key=>{
    const [a,b]=JSON.parse(key);
    const [x,y]=point(a),[xx,yy]=point(b);
    const width=Math.hypot(xx-x,yy-y);
    const offset=used.has(JSON.stringify([b,a]))?3.3:0;
    const angle=Math.atan2(yy-y,xx-x)*180/Math.PI;
    const head=width>32?`<path transform="translate(${width*.56} ${offset})" d="M-5 -4.5L5 0l-10 4.5Z" fill="${tint}"/>`:"";
    return `<g class="route-edge" transform="translate(${x} ${y}) rotate(${angle})">
      <path d="M0 ${offset}H${width}" stroke="${tint}" stroke-width="2.8"/>${head}
    </g>`;
  }).join("");
  const distances=network.edges.map(([a,b,meters,oneWay])=>{
    const [x,y]=point(a),[xx,yy]=point(b);
    if(Math.hypot(xx-x,yy-y)<62 || points.length>24)return "";
    const horizontal=Math.abs(yy-y)<Math.abs(xx-x);
    const tx=(x+xx)/2+(horizontal?0:(x<211?28:-28));
    const ty=(y+yy)/2+(horizontal?(y>100?-13:21):4);
    const arrow=oneWay?(horizontal?(x<xx?" →":" ←"):(y<yy?" ↓":" ↑")):"";
    return `<text x="${tx}" y="${ty}" text-anchor="middle" class="map-label">${fmt(meters)} m${arrow}</text>`;
  }).join("");
  const nodes=Object.keys(network.nodes).map(key=>{
    const [x,y]=point(key);
    const depot=key===network.depot;
    const visited=depot||stops.has(key);
    const marker=depot?`<rect x="-8" y="-8" width="16" height="16" rx="3" fill="#233e3b"/>`:
      `<circle r="${visited?7:4}" fill="white" stroke="${visited?tint:"#879e9b"}" stroke-width="3"/>`;
    return `<g transform="translate(${x} ${y})">${marker}<title>${html(key)}</title>
      <text class="map-label" x="${x>210?-12:12}" text-anchor="${x>210?"end":"start"}" y="${y<55?-13:y>148?22:4}" font-weight="${visited?700:500}">${depot?"Bench · ":""}${html(key.slice(0,14))}</text></g>`;
  }).join("");
  return {path,svg:`<g stroke="#dce6e4" stroke-width="14" stroke-linecap="round">${base}</g>
    ${directions}${distances}${nodes}`};
}

export function route(s,run,selected) {
  const i=selected.i;
  document.querySelectorAll("[data-map]").forEach(el=>el.setAttribute("aria-pressed",+el.dataset.map===i));
  const job=run.jobs.find(j=>j.id===selected.id);
  const trip=job?.trip && run.trips[job.trip-1];
  if (!trip) {
    $("route").innerHTML=`<p class="blank">${html(job?.reason||"No trip for this job.")}</p>`;
    return;
  }
  const network=s.layouts[run.layout].network;
  const tint=COLORS[i];
  const {svg,path}=network ? networkMap(network,trip,tint) : racks(trip,run,tint);
  const description=html(trip.route.path.join(" → "));
  const amount=trip.load.max_picks;
  const num=trip.trip;
  $("route").innerHTML=`<div class="route-nav">
    <button class="icon" data-step="-1" aria-label="Previous trip" ${num===1?"disabled":""}>${icon("left")}</button>
    <div>Trip ${num} <span>of ${run.trips.length}</span> <b>·</b> <strong title="${list(trip.orders)}">${list(trip.orders)}</strong></div>
    <button class="icon" data-step="1" aria-label="Next trip" ${num===run.trips.length?"disabled":""}>${icon("right")}</button>
  </div>
  <div class="map-canvas">
    <svg viewBox="0 0 430 202" role="img" aria-label="Trip ${num}. Route through ${description}">
      <title>${html(run.layout)} · ${description}</title>
      <defs><pattern id="dots" width="14" height="14" patternUnits="userSpaceOnUse">
      <circle cx="7" cy="7" r=".8" fill="#d2dfdd"/></pattern></defs>
      <rect width="100%" height="100%" fill="url(#dots)"/>${svg}
      <circle cx="0" cy="0" r="6" stroke="#203f3a" stroke-width="2.5" fill="#ddfb87" visibility="hidden" id="cursor">
        <animateMotion id="travel" path="${path}" dur="3.5s" begin="indefinite" calcMode="paced" repeatCount="1"/>
      </circle>
    </svg>
  </div>
  <div class="route-summary"><div><strong>${fmt(trip.walk_m)} m</strong>
    <span>·</span>${amount} pick${amount===1?"":"s"}<span>·</span>${seconds(trip.end_s-trip.start_s)}</div>
    <button class="quiet" id="play" ${!trip.route.walk_m?"disabled":""}>${icon("play",15)} Replay</button>
  </div>
  <div class="route-meta">${network?`<div class="path-list" title="${description}">${description}</div>`:""}${html(run.layout)} · ${html(trip.route.solver)} · ${html(trip.route.status)}
  ${trip.corrections.length?" · Initial route shown. Total includes repicks.":""}</div>`;
  const motion=$("travel"), cursor=$("cursor"), play=$("play");
  let playing=false;
  function stop() {
    playing=false;
    cursor.setAttribute("visibility","hidden");
    play.innerHTML=icon("play",15)+" Replay";
  }
  motion.addEventListener("endEvent",stop);
  play.onclick=()=>{
    if (playing) {
      motion.endElement();
      stop();
    } else {
      cursor.setAttribute("visibility","visible");
      playing=true;
      play.innerHTML=icon("stop",15)+" Stop";
      motion.beginElement();
    }
  };
}
