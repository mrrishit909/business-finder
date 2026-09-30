/* Business Finder - city page interactions (table, dashboard, map) */
const SLUG = window.CITY_SLUG;
const $ = (s, r = document) => r.querySelector(s);
const esc = s => (s ?? "").toString().replace(/[&<>"]/g, c =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

const STATUS_COLOR = {
  "likely active": "#1a7f4b", "unknown": "#c99a06", "likely closed": "#b3261e",
};

/* ---------- tabs ---------- */
const tabs = document.querySelectorAll(".tabs button");
let mapReady = false, dashReady = false;
tabs.forEach(btn => btn.addEventListener("click", () => {
  tabs.forEach(b => b.classList.toggle("on", b === btn));
  document.querySelectorAll(".tab").forEach(t =>
    t.classList.toggle("on", t.id === "tab-" + btn.dataset.tab));
  if (btn.dataset.tab === "map" && !mapReady) { mapReady = true; initMap(); }
  if (btn.dataset.tab === "dash" && !dashReady) { dashReady = true; initDash(); }
}));

/* ---------- table ---------- */
const state = { q: "", group: "", status: "", zip: "", all: 0,
                sort: "name", desc: 0, offset: 0, limit: 50 };

function bindFilter(el, key, evt = "input") {
  el.addEventListener(evt, () => {
    state[key] = el.type === "checkbox" ? (el.checked ? 1 : 0) : el.value.trim();
    state.offset = 0;
    loadTable();
  });
}
bindFilter($("#f-q"), "q");
bindFilter($("#f-group"), "group", "change");
bindFilter($("#f-status"), "status", "change");
bindFilter($("#f-zip"), "zip");
bindFilter($("#f-all"), "all", "change");

document.querySelectorAll("th[data-sort]").forEach(th =>
  th.addEventListener("click", () => {
    const col = th.dataset.sort;
    state.desc = state.sort === col ? (state.desc ? 0 : 1) : 0;
    state.sort = col;
    state.offset = 0;
    loadTable();
  }));

$("#p-prev").addEventListener("click", () => {
  state.offset = Math.max(0, state.offset - state.limit); loadTable();
});
$("#p-next").addEventListener("click", () => {
  state.offset += state.limit; loadTable();
});

async function loadTable() {
  const qs = new URLSearchParams(state).toString();
  const r = await fetch(`/api/city/${SLUG}/businesses?${qs}`);
  const d = await r.json();

  $("#t-body").innerHTML = d.rows.map(b => `
    <tr>
      <td class="wrap-cell">${esc(b.name) || '<span class="muted">(unnamed)</span>'}
        ${b.website ? ` · <a href="${esc(b.website)}" target="_blank" rel="noopener">site</a>` : ""}</td>
      <td>${esc(b.category)} <span class="muted small">${esc(b.category_group)}</span></td>
      <td>${esc(b.zip)}${b.in_city ? "" : ' <span class="muted">*</span>'}</td>
      <td class="wrap-cell">${esc(b.address) || '<span class="muted">—</span>'}</td>
      <td>${esc(b.phone) || '<span class="muted">—</span>'}</td>
      <td><span class="pill ${cls(b.status)}">${esc(b.status)}</span>
        <div class="muted small">${esc(b.status_reason || "")}</div></td>
      <td class="muted">${esc(b.osm_last_edited || "—")}</td>
    </tr>`).join("");

  const from = d.total ? d.offset + 1 : 0;
  const to = Math.min(d.offset + d.limit, d.total);
  $("#t-count").textContent = `${d.total.toLocaleString()} match`;
  $("#p-info").textContent = `${from}–${to} of ${d.total.toLocaleString()}`;
  $("#p-prev").disabled = d.offset === 0;
  $("#p-next").disabled = to >= d.total;
}
const cls = s => s === "likely active" ? "active" : s === "likely closed" ? "closed" : "unknown";

/* fill the category dropdown from the stats endpoint, then load the table */
fetch(`/api/city/${SLUG}/stats`).then(r => r.json()).then(s => {
  window._stats = s;
  $("#f-group").insertAdjacentHTML("beforeend",
    s.groups.map(g => `<option value="${esc(g.g)}">${esc(g.g)} (${g.n})</option>`).join(""));
  loadTable();
});

/* ---------- dashboard ---------- */
function initDash() {
  const s = window._stats;
  const ink = getComputedStyle(document.body).getPropertyValue("--ink-soft").trim();
  Chart.defaults.color = ink;
  Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;

  new Chart($("#c-groups"), {
    type: "bar",
    data: { labels: s.groups.map(g => g.g),
      datasets: [{ label: "businesses", data: s.groups.map(g => g.n),
        backgroundColor: "#2f6feb" }] },
    options: { indexAxis: "y", plugins: { legend: { display: false } },
      scales: { x: { beginAtZero: true } } },
  });

  const st = s.summary.by_status;
  new Chart($("#c-status"), {
    type: "doughnut",
    data: { labels: Object.keys(st),
      datasets: [{ data: Object.values(st),
        backgroundColor: ["#1a7f4b", "#c99a06", "#b3261e"] }] },
    options: { plugins: { legend: { position: "bottom" } } },
  });

  const z = s.by_zip.filter(x => x.per_sqmi != null).sort((a, b) => b.per_sqmi - a.per_sqmi);
  new Chart($("#c-zip"), {
    type: "bar",
    data: { labels: z.map(x => x.zip),
      datasets: [{ label: "per sq mi", data: z.map(x => x.per_sqmi),
        backgroundColor: "#4f8bff" }] },
    options: { plugins: { legend: { display: false } },
      scales: { y: { beginAtZero: true } } },
  });

  $("#d-closed").innerHTML = s.closed.map(c => `
    <tr><td>${esc(c.name) || "(unnamed)"}</td><td>${esc(c.zip)}</td>
        <td class="muted">${esc(c.status_reason || "")}</td></tr>`).join("")
    || `<tr><td colspan="3" class="muted">none flagged</td></tr>`;

  $("#d-stale").innerHTML = s.stale.map(c => `
    <tr><td>${esc(c.name)}</td><td>${esc(c.zip)}</td>
        <td class="muted">${esc(c.osm_last_edited)}</td></tr>`).join("");
}

/* ---------- map ---------- */
async function initMap() {
  const map = L.map("map");
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19, attribution: "© OpenStreetMap contributors",
  }).addTo(map);

  const pts = await (await fetch(`/api/city/${SLUG}/map`)).json();
  const cluster = L.markerClusterGroup({ chunkedLoading: true });
  const bounds = [];
  for (const p of pts) {
    if (p.lat == null || p.lon == null) continue;
    bounds.push([p.lat, p.lon]);
    cluster.addLayer(L.circleMarker([p.lat, p.lon], {
      radius: 5, weight: 1, color: "#fff",
      fillColor: STATUS_COLOR[p.status] || "#888", fillOpacity: 0.9,
    }).bindPopup(
      `<b>${esc(p.name) || "(unnamed)"}</b><br>${esc(p.category_group)}<br>` +
      `${esc(p.zip)} · ${esc(p.status)}`));
  }
  map.addLayer(cluster);
  if (bounds.length) map.fitBounds(bounds, { padding: [30, 30] });
  else map.setView([39.8, -98.6], 4);
}
