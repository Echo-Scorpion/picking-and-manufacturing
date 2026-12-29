// Only escaped data crosses the small HTML template boundary.
export const $ = id => document.getElementById(id);
export const html = value => String(value).replace(/[&<>"']/g, x =>
  ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"})[x]);
export const fmt = x => x == null ? "—" : Number(x.toFixed(2)).toLocaleString("en");
export const seconds = x => x == null ? "Unknown" : fmt(x) + " s";
export const label = i => i ? "Proposal" : "Baseline";
export const clean = x => JSON.stringify(x, null, 2);
export const list = ids => ids.length ? ids.map(html).join(", ") : "None";
export const copy = x => structuredClone(x);
export function opts(items, value) {
  return items.map(item => {
    const [key, name] = Array.isArray(item) ? item : [item, item];
    return `<option value="${html(key)}"${key === value ? " selected" : ""}>${html(name)}</option>`;
  }).join("");
}

const icons = {
  upload: "M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4M12 15V4m-5 5 5-5 5 5",
  download: "M4 15v4a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-4M12 4v11m-5-5 5 5 5-5",
  tune: "M3 7h8m4 0h6M3 17h4m4 0h10M15 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M11 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  layers: "M3 7l9-4 9 4-9 4-9-4Zm0 5 9 4 9-4M3 17l9 4 9-4",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0m-2 5 6 6",
  play: "M7 4v16l12-8Z",
  clock: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 7v5l3 2",
  chart: "M3 4v16h18M7 14l4-4 3 2 6-8",
  info: "M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0M12 11v5m0-8v.3",
  close: "M6 6l12 12M6 18 18 6",
  right: "M9 5l7 7-7 7",
  left: "M15 5l-7 7 7 7",
  arrow: "M4 12h15m-6-6 6 6-6 6",
  point: "M19 10c0 5-7 11-7 11s-7-6-7-11a7 7 0 1 1 14 0Zm-5 0a2 2 0 1 1-4 0 2 2 0 1 1 4 0",
  check: "M5 12l5 5L20 7",
  plus: "M5 12h14M12 5v14",
  box: "M3 7l9-4 9 4v10l-9 4-9-4V7Zm0 0 9 4 9-4m-9 4v10m-4.5-16 9 4",
  warning: "M11 4a1.2 1.2 0 0 1 2 0l9 15a1 1 0 0 1-1 1H3a1 1 0 0 1-1-1L11 4ZM12 9v4m0 3v.1",
  repeat: "M4 11a8 8 0 1 1 1 5M4 5v6h6",
  stop: "M6 6h12v12H6Z"
};
export function icon(name, px=17) {
  return `<svg aria-hidden="true" width="${px}" height="${px}" viewBox="0 0 24 24"
    fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round"
    stroke-linejoin="round"><path d="${icons[name]}"/></svg>`;
}
export function initIcons() {
  for (const el of document.querySelectorAll("[data-icon]"))
    el.insertAdjacentHTML("afterbegin", icon(el.dataset.icon));
}

export function table(headers, rows, caption="") {
  return `<table><caption class="sr-only">${html(caption)}</caption><thead><tr>${
    headers.map(h => "<th scope='col'>" + html(h) + "</th>").join("")
  }</tr></thead><tbody>${rows.map(r => "<tr>" + r.map(x => "<td>" + x + "</td>").join("") + "</tr>").join("")}</tbody></table>`;
}
export function save(name, data) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([clean(data)], {type:"application/json"}));
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 1000);
}
export async function api(operation, body, signal) {
  const url = "/api/" + operation;
  const request = body === undefined ? {signal} : {
    method:"POST", headers:{"Content-Type": "application/json"}, body:JSON.stringify(body), signal
  };
  let response;
  try {
    response = await fetch(url, request);
  } catch (e) {
    if (signal?.aborted) throw e;
    throw new Error("The local planner did not respond. Check the server and retry.");
  }
  const result = await response.json();
  if (!response.ok) throw new Error(result.error || "Request failed.");
  return result;
}
export function notice(target, message="") {
  $(target).textContent = message;
  $(target).hidden = !message;
}
export function focusError(id, err) {
  notice(id, err.message);
  $(id).scrollIntoView({block:"nearest"});
}
export const parse = raw => api("parse", {raw});
