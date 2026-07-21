// Dashboard: past appointments analysis + upcoming no-show risk.
// Two tabs: "Appuntamenti passati" and "Prossimi appuntamenti".

const KEYS = ["contacted", "pending"];
const COLORS = { contacted: "#0458AC", pending: "#FFB400" };
const LABELS = { contacted: "Contattati", pending: "Non contattati" };
const MOTIVATION_COLORS = ["#0458AC", "#FFB400", "#64748b", "#0f172a"];

// ---------- state ----------
let ALL_ROWS = [];
let UPCOMING_ROWS = [];
let CHART_DATA = [];
let activeTab = "past";
let outcomeFilter = null;
let prestazioneFilter = null;
let agendaGroupFilter = null;  // clicked bar in agenda breakdown
let yearFilter  = null;   // number | null
let monthFilter = null;   // 0-11 | null
let dowFilter   = null;   // 0=Sun … 6=Sat | null

function applyDateFilter(rows) {
  return rows.filter((a) => {
    const d = new Date(a.scheduledDate);
    if (Number.isNaN(d.getTime())) return false;
    if (yearFilter  !== null && d.getFullYear() !== yearFilter)  return false;
    if (monthFilter !== null && d.getMonth()    !== monthFilter) return false;
    if (dowFilter   !== null && d.getDay()      !== dowFilter)   return false;
    return true;
  });
}

function populateYearFilter(past, upcoming) {
  const years = new Set();
  [...past, ...upcoming].forEach((a) => {
    const d = new Date(a.scheduledDate);
    if (!Number.isNaN(d.getTime())) years.add(d.getFullYear());
  });
  const sel = document.getElementById("year-filter");
  const prev = sel.value;
  sel.innerHTML = '<option value="">Tutti gli anni</option>';
  [...years].sort((a, b) => b - a).forEach((y) => {
    const o = document.createElement("option");
    o.value = y; o.textContent = y;
    sel.appendChild(o);
  });
  if ([...sel.options].some((o) => o.value === prev)) sel.value = prev;
}

function updateDateFilterCount(past, upcoming) {
  const total = applyDateFilter(past).length + applyDateFilter(upcoming).length;
  const el = document.getElementById("date-filter-count");
  if (yearFilter || monthFilter !== null || dowFilter !== null) {
    el.textContent = `${total} appuntamenti`;
  } else {
    el.textContent = "";
  }
}

const tooltip = document.getElementById("tooltip");

// ---------- helpers ----------
function parseAgenda(executionUnit) {
  if (!executionUnit) return { ospedale: null, sezione: null };
  const parts = executionUnit.split(" - ");
  const ospedale = parts.length >= 2 ? `${parts[0]} - ${parts[1]}` : (parts[0] || null);
  return { ospedale, sezione: parts[2] || null };
}

function patientName(a) {
  return `${a.patientLastName || ""} ${a.patientFirstName || ""}`.trim();
}

function escapeHtml(text) {
  return String(text ?? "").replace(/[&<>"']/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])
  );
}

// ---------- tab switching ----------
function switchTab(tab) {
  activeTab = tab;

  document.querySelectorAll(".tab[data-tab]").forEach((btn) => {
    const active = btn.dataset.tab === tab;
    btn.classList.toggle("tab--active", active);
    btn.setAttribute("aria-selected", active ? "true" : "false");
  });

  document.getElementById("section-past").hidden        = tab !== "past";
  document.getElementById("section-upcoming").hidden    = tab !== "upcoming";
  document.getElementById("section-proiezioni").hidden  = tab !== "proiezioni";
  document.getElementById("stats-past").hidden          = tab !== "past";
  document.getElementById("stats-upcoming").hidden      = tab !== "upcoming";
  document.getElementById("date-filter-bar").hidden     = tab === "proiezioni";

  if (tab === "past") renderPast();
  else if (tab === "upcoming") renderUpcoming();
  else if (tab === "proiezioni") prjInit();
}

document.querySelectorAll(".tab[data-tab]").forEach((btn) => {
  btn.addEventListener("click", () => switchTab(btn.dataset.tab));
});

// ---------- past: stats ----------
function updatePastStats(rows) {
  const erogati    = rows.filter((a) => a.outcome === "erogato").length;
  const nonErogati = rows.filter((a) => a.outcome === "non_erogato").length;
  const inAttesa   = rows.filter((a) => !a.outcome).length;

  document.getElementById("stat-total").textContent       = rows.length;
  document.getElementById("stat-erogati").textContent     = erogati;
  document.getElementById("stat-non-erogati").textContent = nonErogati;
  document.getElementById("stat-pending").textContent     = inAttesa;
}

// ---------- upcoming: stats ----------
function updateUpcomingStats(rows) {
  const contacted    = rows.filter((a) => a.contacted).length;
  const notContacted = rows.length - contacted;
  const riskRows     = rows.filter((a) => a.no_show != null);
  const avgRisk      = riskRows.length
    ? (riskRows.reduce((s, a) => s + Number(a.no_show), 0) / riskRows.length).toFixed(1) + "%"
    : "—";

  document.getElementById("stat-up-total").textContent         = rows.length;
  document.getElementById("stat-up-contacted").textContent     = contacted;
  document.getElementById("stat-up-not-contacted").textContent = notContacted;
  document.getElementById("stat-up-avg-risk").textContent      = avgRisk;
}

// ---------- no-show stacked bar chart ----------
function buildChartData(rows) {
  const byDay = new Map();
  for (const a of rows) {
    if (a.outcome !== "non_erogato") continue;
    const when = new Date(a.scheduledDate);
    if (Number.isNaN(when.getTime())) continue;
    const day = new Date(when.getFullYear(), when.getMonth(), when.getDate());
    const key = day.getTime();
    if (!byDay.has(key)) byDay.set(key, { date: day, contacted: 0, pending: 0 });
    const bucket = byDay.get(key);
    if (a.contacted) bucket.contacted += 1;
    else bucket.pending += 1;
  }
  return [...byDay.values()].sort((a, b) => a.date - b.date);
}

const fmtFull = d3.timeFormat("%d %b %Y");
const fmtAxis = d3.timeFormat("%d/%m");

function showTooltip(event, d) {
  const total = d.contacted + d.pending;
  tooltip.innerHTML = `
    <div class="chart-tooltip__date">${fmtFull(d.date)}</div>
    <div class="chart-tooltip__row">
      <span class="chart-tooltip__dot" style="background:${COLORS.contacted}"></span>
      ${LABELS.contacted}: <strong>${d.contacted}</strong>
    </div>
    <div class="chart-tooltip__row">
      <span class="chart-tooltip__dot" style="background:${COLORS.pending}"></span>
      ${LABELS.pending}: <strong>${d.pending}</strong>
    </div>
    <div class="chart-tooltip__row">Totale no-show: <strong>${total}</strong></div>`;
  tooltip.hidden = false;
  tooltip.style.left = `${event.clientX}px`;
  tooltip.style.top  = `${event.clientY - 12}px`;
}
function hideTooltip() { tooltip.hidden = true; }

function renderChart() {
  const container = document.getElementById("chart");
  container.innerHTML = "";

  if (CHART_DATA.length === 0) {
    container.innerHTML = '<p class="chart__empty">Nessun no-show storico disponibile.</p>';
    return;
  }

  const margin = { top: 16, right: 16, bottom: 40, left: 44 };
  const width  = container.clientWidth;
  const height = 480;
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const svg = d3.select(container).append("svg")
    .attr("viewBox", `0 0 ${width} ${height}`)
    .attr("preserveAspectRatio", "xMidYMid meet");
  const g = svg.append("g").attr("transform", `translate(${margin.left},${margin.top})`);

  const x = d3.scaleBand().domain(CHART_DATA.map((d) => d.date)).range([0, innerW]).padding(0.25);
  const yMax = d3.max(CHART_DATA, (d) => d.contacted + d.pending) || 1;
  const y = d3.scaleLinear().domain([0, yMax]).nice().range([innerH, 0]);

  g.append("g").attr("class", "grid")
    .call(d3.axisLeft(y).ticks(5).tickSize(-innerW).tickFormat(""));
  g.append("g").attr("class", "axis").call(d3.axisLeft(y).ticks(5));

  const tickEvery = Math.ceil(CHART_DATA.length / 10);
  g.append("g").attr("class", "axis").attr("transform", `translate(0,${innerH})`)
    .call(d3.axisBottom(x)
      .tickValues(CHART_DATA.filter((_, i) => i % tickEvery === 0).map((d) => d.date))
      .tickFormat(fmtAxis));

  g.append("text").attr("class", "axis-label")
    .attr("transform", "rotate(-90)").attr("x", -innerH / 2).attr("y", -34)
    .attr("text-anchor", "middle").text("No-show");

  const series = d3.stack().keys(KEYS)(CHART_DATA);
  const layer = g.selectAll(".layer").data(series).join("g")
    .attr("class", (d) => `layer layer--${d.key}`);

  layer.selectAll("rect")
    .data((d) => d.map((seg) => ({ seg, key: d.key })))
    .join("rect")
    .attr("class", (d) => `bar bar--${d.key}`)
    .attr("x", (d) => x(d.seg.data.date)).attr("width", x.bandwidth())
    .attr("y", innerH).attr("height", 0)
    .on("mousemove", (event, d) => showTooltip(event, d.seg.data))
    .on("mouseleave", hideTooltip)
    .transition().duration(600).delay((d, i) => i * 12)
    .attr("y", (d) => y(d.seg[1]))
    .attr("height", (d) => y(d.seg[0]) - y(d.seg[1]));
}

// ---------- upcoming stacked bar chart ----------
function buildUpcomingChartData(rows = UPCOMING_ROWS) {
  const byDay = new Map();
  for (const a of rows) {
    const when = new Date(a.scheduledDate);
    if (Number.isNaN(when.getTime())) continue;
    const day = new Date(when.getFullYear(), when.getMonth(), when.getDate());
    const key = day.getTime();
    if (!byDay.has(key)) byDay.set(key, { date: day, contacted: 0, pending: 0 });
    const bucket = byDay.get(key);
    if (a.contacted) bucket.contacted += 1;
    else bucket.pending += 1;
  }
  return [...byDay.values()].sort((a, b) => a.date - b.date);
}

function renderUpcomingChart(rows = UPCOMING_ROWS) {
  const container = document.getElementById("upcoming-chart");
  container.innerHTML = "";

  const data = buildUpcomingChartData(rows);
  if (data.length === 0) {
    container.innerHTML = '<p class="chart__empty">Nessun appuntamento prossimo disponibile.</p>';
    return;
  }

  const margin = { top: 16, right: 16, bottom: 40, left: 44 };
  const width  = container.clientWidth;
  const height = 380;
  const innerW = width - margin.left - margin.right;
  const innerH = height - margin.top - margin.bottom;

  const svg = d3.select(container).append("svg")
    .attr("viewBox", `0 0 ${width} ${height}`)
    .attr("preserveAspectRatio", "xMidYMid meet");
  const g = svg.append("g").attr("transform", `translate(${margin.left},${margin.top})`);

  const x = d3.scaleBand().domain(data.map((d) => d.date)).range([0, innerW]).padding(0.25);
  const yMax = d3.max(data, (d) => d.contacted + d.pending) || 1;
  const y = d3.scaleLinear().domain([0, yMax]).nice().range([innerH, 0]);

  g.append("g").attr("class", "grid")
    .call(d3.axisLeft(y).ticks(5).tickSize(-innerW).tickFormat(""));
  g.append("g").attr("class", "axis").call(d3.axisLeft(y).ticks(5).tickFormat(d3.format("d")));

  const tickEvery = Math.ceil(data.length / 10);
  g.append("g").attr("class", "axis").attr("transform", `translate(0,${innerH})`)
    .call(d3.axisBottom(x)
      .tickValues(data.filter((_, i) => i % tickEvery === 0).map((d) => d.date))
      .tickFormat(fmtAxis));

  g.append("text").attr("class", "axis-label")
    .attr("transform", "rotate(-90)").attr("x", -innerH / 2).attr("y", -34)
    .attr("text-anchor", "middle").text("Appuntamenti");

  const series = d3.stack().keys(KEYS)(data);
  const layer  = g.selectAll(".layer").data(series).join("g")
    .attr("class", (d) => `layer layer--${d.key}`);

  layer.selectAll("rect")
    .data((d) => d.map((seg) => ({ seg, key: d.key })))
    .join("rect")
    .attr("class", (d) => `bar bar--${d.key}`)
    .attr("x", (d) => x(d.seg.data.date)).attr("width", x.bandwidth())
    .attr("y", innerH).attr("height", 0)
    .on("mousemove", (event, d) => {
      const total = d.seg.data.contacted + d.seg.data.pending;
      tooltip.innerHTML = `
        <div class="chart-tooltip__date">${fmtFull(d.seg.data.date)}</div>
        <div class="chart-tooltip__row">
          <span class="chart-tooltip__dot" style="background:${COLORS.contacted}"></span>
          ${LABELS.contacted}: <strong>${d.seg.data.contacted}</strong>
        </div>
        <div class="chart-tooltip__row">
          <span class="chart-tooltip__dot" style="background:${COLORS.pending}"></span>
          ${LABELS.pending}: <strong>${d.seg.data.pending}</strong>
        </div>
        <div class="chart-tooltip__row">Totale: <strong>${total}</strong></div>`;
      tooltip.hidden = false;
      tooltip.style.left = `${event.clientX}px`;
      tooltip.style.top  = `${event.clientY - 12}px`;
    })
    .on("mouseleave", hideTooltip)
    .transition().duration(600).delay((_, i) => i * 12)
    .attr("y", (d) => y(d.seg[1]))
    .attr("height", (d) => y(d.seg[0]) - y(d.seg[1]));
}

// ---------- motivation donut ----------
function buildMotivationData(rows) {
  const counts = new Map();
  for (const a of rows) {
    if (a.outcome !== "non_erogato") continue;
    const reason = a.outcome_reason || "Non specificata";
    counts.set(reason, (counts.get(reason) || 0) + 1);
  }
  return [...counts.entries()].map(([reason, count]) => ({ reason, count }));
}

function renderMotivationChart(rows) {
  const container = document.getElementById("motivation-chart");
  const legend    = document.getElementById("motivation-legend");
  container.innerHTML = "";
  legend.innerHTML = "";

  const data = buildMotivationData(rows);
  if (data.length === 0) {
    container.innerHTML = '<p class="chart__empty">Nessuna motivazione registrata.</p>';
    return;
  }

  const total  = d3.sum(data, (d) => d.count);
  const size   = 220;
  const radius = size / 2;

  const svg = d3.select(container).append("svg")
    .attr("viewBox", `0 0 ${size} ${size}`)
    .attr("preserveAspectRatio", "xMidYMid meet");
  const g = svg.append("g").attr("transform", `translate(${radius},${radius})`);

  const pie     = d3.pie().value((d) => d.count).sort(null);
  const arc     = d3.arc().innerRadius(radius * 0.58).outerRadius(radius - 6);
  const arcHover = d3.arc().innerRadius(radius * 0.58).outerRadius(radius - 1);

  const slices = g.selectAll("path").data(pie(data)).join("path")
    .attr("fill", (_, i) => MOTIVATION_COLORS[i % MOTIVATION_COLORS.length])
    .attr("stroke", "#fff").attr("stroke-width", 3)
    .style("cursor", "pointer")
    .style("filter", "drop-shadow(0 2px 6px rgba(15, 23, 42, 0.12))")
    .each(function (d) { this._current = { startAngle: d.startAngle, endAngle: d.startAngle }; })
    .on("mousemove", function (event, d) {
      slices.style("opacity", (other) => (other === d ? 1 : 0.45));
      d3.select(this).attr("d", arcHover);
      const pct = ((d.data.count / total) * 100).toFixed(1);
      tooltip.innerHTML = `<div class="chart-tooltip__date">${d.data.reason}</div><div class="chart-tooltip__row"><strong>${d.data.count}</strong> (${pct}%)</div>`;
      tooltip.hidden = false;
      tooltip.style.left = `${event.clientX}px`;
      tooltip.style.top  = `${event.clientY - 12}px`;
    })
    .on("mouseleave", function () { slices.style("opacity", 1).attr("d", arc); hideTooltip(); });

  slices.transition().duration(700).ease(d3.easeCubicOut)
    .attrTween("d", function (d) {
      const interpolate = d3.interpolate(this._current, d);
      this._current = interpolate(1);
      return (t) => arc(interpolate(t));
    });

  g.append("text").attr("text-anchor", "middle").attr("dy", "-0.15em")
    .attr("class", "donut-center-value").text(total);
  g.append("text").attr("text-anchor", "middle").attr("dy", "1.3em")
    .attr("class", "donut-center-label").text("non erogati");

  data.forEach((d, i) => {
    const pct   = ((d.count / total) * 100).toFixed(1);
    const color = MOTIVATION_COLORS[i % MOTIVATION_COLORS.length];
    const item  = document.createElement("div");
    item.className = "legend__item legend__item--bar";
    item.innerHTML = `
      <div class="legend__item-head">
        <span class="legend__swatch" style="background:${color}"></span>
        <span class="legend__item-label">${d.reason}</span>
        <span class="legend__item-value"><strong>${d.count}</strong> (${pct}%)</span>
      </div>
      <div class="legend__proportion-track">
        <div class="legend__proportion-fill" style="width:${pct}%;background:${color}"></div>
      </div>`;
    legend.appendChild(item);
  });
}

// ---------- past breakdown ----------
function populatePastOspedaleFilter(rows) {
  const ospSelect = document.getElementById("past-breakdown-ospedale");
  const prev      = ospSelect.value;
  const ospedali  = new Set(rows.map((a) => parseAgenda(a.executionUnit).ospedale).filter(Boolean));
  ospSelect.innerHTML = '<option value="">Tutti gli ospedali</option>';
  [...ospedali].sort((a, b) => a.localeCompare(b, "it")).forEach((v) => {
    const o = document.createElement("option");
    o.value = v; o.textContent = v;
    ospSelect.appendChild(o);
  });
  if ([...ospSelect.options].some((o) => o.value === prev)) ospSelect.value = prev;
}

function renderPastBreakdown(rows) {
  populatePastOspedaleFilter(rows);

  const selOsp = document.getElementById("past-breakdown-ospedale").value;
  const groupFn    = selOsp
    ? (a) => parseAgenda(a.executionUnit).sezione || "Non specificata"
    : (a) => parseAgenda(a.executionUnit).ospedale || "Non specificata";
  const levelLabel = selOsp ? `sezioni — ${selOsp}` : "ospedale";

  document.getElementById("past-breakdown-title").textContent = `Ripartizione per ${levelLabel}`;

  const filtered2 = selOsp
    ? rows.filter((a) => parseAgenda(a.executionUnit).ospedale === selOsp)
    : rows;

  const groups = new Map();
  for (const a of filtered2) {
    const key = groupFn(a);
    if (!groups.has(key)) groups.set(key, { erogati: 0, nonErogati: 0, inAttesa: 0 });
    const g = groups.get(key);
    if (a.outcome === "erogato") g.erogati++;
    else if (a.outcome === "non_erogato") g.nonErogati++;
    else g.inAttesa++;
  }

  const tbody = document.getElementById("past-breakdown-body");
  tbody.innerHTML = "";
  if (groups.size === 0) {
    tbody.innerHTML = '<tr><td colspan="6" style="text-align:center;color:#64748b">Nessun dato.</td></tr>';
    return;
  }

  [...groups.entries()]
    .sort((a, b) => (b[1].erogati + b[1].nonErogati + b[1].inAttesa) - (a[1].erogati + a[1].nonErogati + a[1].inAttesa))
    .forEach(([name, g]) => {
      const total = g.erogati + g.nonErogati + g.inAttesa;
      const pct   = total > 0 ? ((g.nonErogati / total) * 100).toFixed(1) : "0.0";
      const tr    = document.createElement("tr");
      tr.innerHTML = `<td class="breakdown-cell--name">${name}</td>
        <td>${total}</td>
        <td class="breakdown-cell--ok">${g.erogati}</td>
        <td class="breakdown-cell--bad">${g.nonErogati}</td>
        <td class="breakdown-cell--warn">${g.inAttesa}</td>
        <td>${pct}%</td>`;
      tbody.appendChild(tr);
    });
}

// ---------- upcoming breakdown ----------
function populateUpcomingOspedaleFilter(rows) {
  const ospSelect = document.getElementById("upcoming-breakdown-ospedale");
  const prev      = ospSelect.value;
  const ospedali  = new Set(rows.map((a) => parseAgenda(a.executionUnit).ospedale).filter(Boolean));
  ospSelect.innerHTML = '<option value="">Tutti gli ospedali</option>';
  [...ospedali].sort((a, b) => a.localeCompare(b, "it")).forEach((v) => {
    const o = document.createElement("option");
    o.value = v; o.textContent = v;
    ospSelect.appendChild(o);
  });
  if ([...ospSelect.options].some((o) => o.value === prev)) ospSelect.value = prev;
}

function renderUpcomingBreakdown(rows) {
  populateUpcomingOspedaleFilter(rows);

  const selOsp     = document.getElementById("upcoming-breakdown-ospedale").value;
  const groupFn    = selOsp
    ? (a) => parseAgenda(a.executionUnit).sezione || "Non specificata"
    : (a) => parseAgenda(a.executionUnit).ospedale || "Non specificata";
  const levelLabel = selOsp ? `sezioni — ${selOsp}` : "ospedale";

  document.getElementById("upcoming-breakdown-title").textContent = `Ripartizione per ${levelLabel}`;

  const filtered2 = selOsp
    ? rows.filter((a) => parseAgenda(a.executionUnit).ospedale === selOsp)
    : rows;

  const groups = new Map();
  for (const a of filtered2) {
    const key = groupFn(a);
    if (!groups.has(key)) groups.set(key, { total: 0, contacted: 0, riskSum: 0, riskCount: 0 });
    const g = groups.get(key);
    g.total++;
    if (a.contacted) g.contacted++;
    if (a.no_show != null) { g.riskSum += Number(a.no_show); g.riskCount++; }
  }

  const tbody = document.getElementById("upcoming-breakdown-body");
  tbody.innerHTML = "";
  if (groups.size === 0) {
    tbody.innerHTML = '<tr><td colspan="5" style="text-align:center;color:#64748b">Nessun dato.</td></tr>';
    return;
  }

  [...groups.entries()]
    .sort((a, b) => b[1].total - a[1].total)
    .forEach(([name, g]) => {
      const avgRisk = g.riskCount ? (g.riskSum / g.riskCount).toFixed(1) + "%" : "—";
      const tr = document.createElement("tr");
      tr.innerHTML = `<td class="breakdown-cell--name">${name}</td>
        <td>${g.total}</td>
        <td class="breakdown-cell--ok">${g.contacted}</td>
        <td class="breakdown-cell--warn">${g.total - g.contacted}</td>
        <td>${avgRisk}</td>`;
      tbody.appendChild(tr);
    });
}

// ---------- prestazione filter + agenda breakdown ----------

function populatePrestazioneFilter(rows) {
  const select = document.getElementById("prestazione-filter");
  const prev = select.value;
  const prestazioni = [...new Set(rows.map((a) => a.productDescription).filter(Boolean))]
    .sort((a, b) => a.localeCompare(b, "it"));
  select.innerHTML = '<option value="">Tutte le prestazioni</option>';
  prestazioni.forEach((p) => {
    const opt = document.createElement("option");
    opt.value = p; opt.textContent = p;
    select.appendChild(opt);
  });
  if ([...select.options].some((o) => o.value === prev)) select.value = prev;
}

// Extract specialty keyword from executionUnit for grouping.
// Removes trailing number suffixes so "CARDIOLOGIA 1" and "CARDIOLOGIA 2" map to "CARDIOLOGIA".
function agendaGroupKey(executionUnit) {
  if (!executionUnit) return "Non specificata";
  const parts = executionUnit.split(" - ");
  const last  = parts[parts.length - 1].trim();
  return last.replace(/\s*\d+\s*$/, "").trim() || last;
}

function renderAgendaBreakdown(rows) {
  const section = document.getElementById("agenda-breakdown-section");
  if (!prestazioneFilter) { section.hidden = true; return; }
  section.hidden = false;
  document.getElementById("agenda-breakdown-subtitle").textContent =
    agendaGroupFilter ? `${prestazioneFilter} · Filtro: ${agendaGroupFilter}` : prestazioneFilter;

  const filtered = rows.filter((a) => a.productDescription === prestazioneFilter);
  const groupMap = new Map();
  for (const a of filtered) {
    const key = agendaGroupKey(a.executionUnit);
    if (!groupMap.has(key)) groupMap.set(key, 0);
    groupMap.set(key, groupMap.get(key) + 1);
  }

  const container = document.getElementById("agenda-breakdown-chart");
  container.innerHTML = "";

  if (groupMap.size === 0) {
    container.innerHTML = '<p class="chart__empty">Nessun dato per questa prestazione.</p>';
    return;
  }

  const data = [...groupMap.entries()]
    .sort((a, b) => b[1] - a[1])
    .map(([name, count]) => ({ name, count }));

  const maxNameLen = Math.max(...data.map((d) => d.name.length));
  const marginLeft = Math.min(260, Math.max(140, maxNameLen * 6.5));
  const margin = { top: 10, right: 64, bottom: 10, left: marginLeft };
  const width  = Math.max(container.clientWidth || 500, 400);
  const barH   = 22;
  const barGap = 10;
  const innerH = data.length * (barH + barGap) - barGap;
  const height  = innerH + margin.top + margin.bottom;
  const innerW  = width - margin.left - margin.right;

  const xMax = d3.max(data, (d) => d.count) || 1;
  const x = d3.scaleLinear().domain([0, xMax]).nice().range([0, innerW]);

  const svg = d3.select(container).append("svg")
    .attr("viewBox", `0 0 ${width} ${height}`)
    .attr("width", "100%");
  const g = svg.append("g").attr("transform", `translate(${margin.left},${margin.top})`);

  // Subtle vertical grid lines only (no axis labels)
  g.append("g").attr("class", "grid").attr("transform", `translate(0,${innerH})`)
    .call(d3.axisBottom(x).ticks(Math.min(xMax, 6)).tickSize(-innerH).tickFormat(""))
    .call((axis) => axis.select(".domain").remove())
    .call((axis) => axis.selectAll(".tick line").attr("stroke", "#e2e8f0"));

  data.forEach((d, i) => {
    const barY    = i * (barH + barGap);
    const isActive = agendaGroupFilter === d.name;
    const fill    = isActive ? "#0458AC" : "#64a7e8";

    // Y-axis label
    const label = d.name.length > 38 ? d.name.slice(0, 36) + "…" : d.name;
    g.append("text")
      .attr("x", -8).attr("y", barY + barH / 2 + 4)
      .attr("text-anchor", "end")
      .attr("font-size", "12px")
      .attr("fill", isActive ? "#0458AC" : "#334155")
      .attr("font-weight", isActive ? "600" : "400")
      .text(label)
      .append("title").text(d.name);

    // Bar
    const rect = g.append("rect")
      .attr("x", 0).attr("y", barY)
      .attr("height", barH).attr("width", 0)
      .attr("fill", fill).attr("rx", 4)
      .style("cursor", "pointer")
      .on("mousemove", (event) => {
        tooltip.innerHTML = `<div class="chart-tooltip__date">${escapeHtml(d.name)}</div>
          <div class="chart-tooltip__row">Pazienti: <strong>${d.count}</strong></div>
          <div class="chart-tooltip__row" style="font-size:11px;color:#94a3b8">${isActive ? "Clicca per deselezionare" : "Clicca per filtrare"}</div>`;
        tooltip.hidden = false;
        tooltip.style.left = `${event.clientX}px`;
        tooltip.style.top  = `${event.clientY - 12}px`;
      })
      .on("mouseleave", hideTooltip)
      .on("click", () => {
        hideTooltip();
        agendaGroupFilter = agendaGroupFilter === d.name ? null : d.name;
        renderAgendaBreakdown(rows);
        renderDrilldown(rows);
      });

    rect.transition().duration(500).delay(i * 30).attr("width", x(d.count));

    // Value label
    g.append("text")
      .attr("x", x(d.count) + 6).attr("y", barY + barH / 2 + 4)
      .attr("font-size", "12px").attr("fill", "#475569")
      .text(d.count);
  });

}

// ---------- drilldown (past) — always visible ----------
function toggleOutcomeFilter(value) {
  outcomeFilter = outcomeFilter === value ? null : value;
  document.getElementById("stat-erogati-card").classList.toggle("is-selected", outcomeFilter === "erogato");
  document.getElementById("stat-non-erogati-card").classList.toggle("is-selected", outcomeFilter === "non_erogato");
  document.getElementById("motivation-filter").value = "";
  renderDrilldown(applyDateFilter(ALL_ROWS));
}

function populateMotivationFilter(matches) {
  const counts = new Map();
  for (const a of matches) {
    const reason = a.outcome_reason || "Non specificata";
    counts.set(reason, (counts.get(reason) || 0) + 1);
  }
  const motFilter = document.getElementById("motivation-filter");
  motFilter.innerHTML = '<option value="">Tutte le motivazioni</option>';
  [...counts.keys()].sort((a, b) => a.localeCompare(b, "it")).forEach((r) => {
    const opt = document.createElement("option");
    opt.value = r;
    opt.textContent = `${r} (${counts.get(r)})`;
    motFilter.appendChild(opt);
  });
}

const ESITO_LABELS = { erogato: "Erogato", non_erogato: "Non erogato" };
const ESITO_CLASSES = { erogato: "esito--ok", non_erogato: "esito--bad" };

function renderDrilldown(rows) {
  const motFilterWrap = document.getElementById("motivation-filter-wrap");
  const motFilter     = document.getElementById("motivation-filter");

  populatePrestazioneFilter(rows);

  let matches;
  let titleText;

  if (!outcomeFilter) {
    matches   = [...rows].sort((a, b) => new Date(b.scheduledDate) - new Date(a.scheduledDate));
    titleText = "Tutti gli appuntamenti";
    motFilterWrap.hidden = true;
  } else {
    matches = rows.filter((a) => a.outcome === outcomeFilter)
      .sort((a, b) => new Date(b.scheduledDate) - new Date(a.scheduledDate));
    titleText = outcomeFilter === "erogato" ? "Appuntamenti erogati" : "Appuntamenti non erogati";

    if (outcomeFilter === "non_erogato") {
      motFilterWrap.hidden = false;
      const prevSel = motFilter.value;
      populateMotivationFilter(matches);
      if ([...motFilter.options].some((o) => o.value === prevSel)) motFilter.value = prevSel;
      if (motFilter.value) {
        matches = matches.filter((a) => (a.outcome_reason || "Non specificata") === motFilter.value);
      }
    } else {
      motFilterWrap.hidden = true;
    }
  }

  if (prestazioneFilter) {
    matches = matches.filter((a) => a.productDescription === prestazioneFilter);
    titleText += ` — ${prestazioneFilter}`;
  }

  if (agendaGroupFilter) {
    matches = matches.filter((a) => agendaGroupKey(a.executionUnit) === agendaGroupFilter);
    titleText += ` · ${agendaGroupFilter}`;
  }

  document.getElementById("drilldown-title").textContent = titleText;
  document.getElementById("drilldown-count").textContent = `${matches.length} risultati`;

  const tbody = document.getElementById("drilldown-body");
  tbody.innerHTML = "";

  if (matches.length === 0) {
    tbody.innerHTML = '<tr class="drilldown-table__empty-row"><td colspan="7">Nessun risultato.</td></tr>';
    renderAgendaBreakdown(rows);
    return;
  }

  for (const a of matches) {
    const tr = document.createElement("tr");
    tr.className = "drilldown-table__row--clickable";
    tr.dataset.id      = a.id;
    tr.dataset.patient = patientName(a);

    const name   = escapeHtml(patientName(a));
    const date   = new Date(a.scheduledDate).toLocaleDateString("it-IT");
    const esito  = a.outcome ? ESITO_LABELS[a.outcome] || a.outcome : "In attesa";
    const esitoCls = a.outcome ? (ESITO_CLASSES[a.outcome] || "") : "esito--warn";
    const motiv   = a.outcome_reason || "—";
    const esitoCup = a.noteCup || "—";

    tr.innerHTML = `
      <td>${name}</td>
      <td>${date}</td>
      <td>${escapeHtml(a.executionUnit || "—")}</td>
      <td>${escapeHtml(a.productDescription || "—")}</td>
      <td><span class="esito-badge ${esitoCls}">${esito}</span></td>
      <td>${escapeHtml(esitoCup)}</td>
      <td>${escapeHtml(motiv)}</td>`;
    tbody.appendChild(tr);
  }

  renderAgendaBreakdown(rows);
}

// ---------- no-show risk table (upcoming) ----------
function renderNoShowRiskTable(rows = UPCOMING_ROWS) {
  rows = [...rows].sort((a, b) => {
    const ra = a.no_show != null ? Number(a.no_show) : -1;
    const rb = b.no_show != null ? Number(b.no_show) : -1;
    return rb - ra;
  });

  const tbody = document.getElementById("risk-table-body");
  tbody.innerHTML = "";

  if (rows.length === 0) {
    tbody.innerHTML = '<tr class="drilldown-table__empty-row"><td colspan="6">Nessun appuntamento prossimo.</td></tr>';
    return;
  }

  for (const a of rows) {
    const risk = a.no_show != null ? Number(a.no_show) : null;
    const riskDisplay = risk != null ? `${risk.toFixed(1)}%` : "—";
    const riskClass   = risk == null ? "" : risk >= 60 ? "risk--high" : risk >= 30 ? "risk--medium" : "risk--low";
    const { ospedale } = parseAgenda(a.executionUnit);
    const contacted   = a.contacted ? "Sì" : "No";
    const date        = new Date(a.scheduledDate).toLocaleString("it-IT", {
      day: "2-digit", month: "2-digit", year: "numeric",
      hour: "2-digit", minute: "2-digit",
    });

    const tr = document.createElement("tr");
    tr.className = "drilldown-table__row--clickable";
    tr.dataset.id      = a.id;
    tr.dataset.patient = patientName(a);
    tr.innerHTML = `
      <td class="risk-cell--name">${escapeHtml(patientName(a))}</td>
      <td>${date}</td>
      <td>${escapeHtml(a.productDescription || "—")}</td>
      <td>${escapeHtml(ospedale || "—")}</td>
      <td>${contacted}</td>
      <td><span class="risk-badge ${riskClass}">${riskDisplay}</span></td>`;
    tbody.appendChild(tr);
  }
}

// ---------- past orchestration ----------
function renderPast() {
  const rows = applyDateFilter(ALL_ROWS);
  updatePastStats(rows);
  CHART_DATA = buildChartData(rows);
  renderChart();
  renderMotivationChart(rows);
  renderPastBreakdown(rows);
  renderDrilldown(rows);
}

// ---------- upcoming orchestration ----------
function renderUpcoming() {
  const rows = applyDateFilter(UPCOMING_ROWS);
  updateUpcomingStats(rows);
  renderUpcomingChart(rows);
  renderNoShowRiskTable(rows);
  renderUpcomingBreakdown(rows);
}

// ---------- audit history modal ----------
const AUDIT_FIELD_LABELS = {
  contacted: "Contattato", shown: "Presente", notes: "Note",
  outcome: "Esito", outcome_reason: "Motivazione",
  patientFirstName: "Nome", patientLastName: "Cognome",
  patientCode: "Codice fiscale", patientBirthDate: "Data di nascita",
  patientSex: "Sesso", patientPhone: "Telefono", patientEmail: "Email",
  productDescription: "Prestazione", executionUnit: "Unità erogatrice",
  attendingDoctor: "Medico curante", exemptionCode: "Codice esenzione",
  bookingStatus: "Stato prenotazione", payed: "Ticket pagato",
  prescriptionAmount: "Importo ticket", no_show: "Rischio no-show",
  alternativePhone: "Recapito alternativo per televisita",
  alternativePhoneRef: "Riferente recapito alternativo",
};

const _PAYED_AUDIT_LABELS = { pagato: "Pagato", non_pagato: "Non pagato", pagato_senza_ricevuta: "Pagato senza ricevuta", da_verificare: "Da verificare" };

function formatAuditValue(field, value) {
  if (value === null || value === undefined || value === "") return null;
  if (field === "contacted" || field === "shown") {
    return value === true || value === 1 || value === "true" ? "Contattato" : "Non contattato";
  }
  if (field === "payed") return _PAYED_AUDIT_LABELS[value] || String(value);
  if (field === "no_show") return `${Number(value).toFixed(1)}%`;
  return String(value);
}

const auditOverlay  = document.getElementById("audit-overlay");
const auditClose    = document.getElementById("audit-close");
const auditPatient  = document.getElementById("audit-modal-patient");
const auditList     = document.getElementById("audit-modal-list");

async function openAuditModal(appointmentId, patientNameStr) {
  auditPatient.textContent = patientNameStr || "";
  auditList.innerHTML = '<p class="audit-modal__loading">Caricamento…</p>';
  auditOverlay.hidden = false;
  document.body.style.overflow = "hidden";

  try {
    const res = await fetch(`/db/audit?appointment_id=${appointmentId}`);
    if (!res.ok) throw new Error();
    const entries = await res.json();

    if (entries.length === 0) {
      auditList.innerHTML = '<p class="audit-modal__empty">Nessuna modifica registrata.</p>';
      return;
    }

    const AUDITABLE = new Set(["contacted", "notes", "no_show", "payed", "alternativePhone", "alternativePhoneRef"]);

    // Sort oldest→newest to reconstruct running state, then reverse for display
    const sorted = [...entries].sort((a, b) => a.id - b.id);
    const runningState = {}; // last known value per field

    const processed = sorted.map((entry) => {
      let raw = {};
      try { raw = typeof entry.changes === "string" ? JSON.parse(entry.changes) : entry.changes; } catch (_) {}

      const resolved = {};
      for (const [field, value] of Object.entries(raw)) {
        if (!AUDITABLE.has(field)) continue;
        const isNewFormat = typeof value === "object" && value !== null && "old" in value && "new" in value;
        if (isNewFormat) {
          resolved[field] = { old: value.old, new: value.new };
          runningState[field] = value.new;
        } else {
          resolved[field] = { old: runningState[field] ?? null, new: value };
          runningState[field] = value;
        }
      }
      return { ...entry, resolved };
    });

    processed.reverse(); // newest first

    auditList.innerHTML = processed.map((entry) => {
      const ts = new Date(entry.ts);
      const dateStr = ts.toLocaleString("it-IT", {
        day: "2-digit", month: "2-digit", year: "numeric",
        hour: "2-digit", minute: "2-digit",
      });
      const operator = entry.operator.includes("@")
        ? entry.operator.split("@")[0].replace(/\./g, " ")
        : entry.operator;

      const tableRows = [];
      let noteBlock = "";

      for (const [field, { old: oldVal, new: newVal }] of Object.entries(entry.resolved)) {
        if (field === "notes") {
          const oldNote = (oldVal || "").trim();
          const newNote = (newVal || "").trim();
          if (oldNote !== newNote && (oldNote || newNote)) {
            noteBlock = `<div class="audit-notes">
              <div class="audit-notes__label">Note</div>
              ${oldNote ? `<div class="audit-notes__old">${escapeHtml(oldNote)}</div>` : ""}
              ${newNote ? `<div class="audit-notes__new">${escapeHtml(newNote)}</div>` : ""}
            </div>`;
          }
          continue;
        }

        const label  = AUDIT_FIELD_LABELS[field] || field;
        const oldFmt = formatAuditValue(field, oldVal) ?? "—";
        const newFmt = formatAuditValue(field, newVal) ?? "—";
        if (oldFmt === newFmt) continue;

        tableRows.push(`<tr>
          <td class="audit-diff__field">${escapeHtml(label)}</td>
          <td class="audit-diff__old">${escapeHtml(oldFmt)}</td>
          <td class="audit-diff__new">${escapeHtml(newFmt)}</td>
        </tr>`);
      }

      if (!tableRows.length && !noteBlock) return "";

      const tableHtml = tableRows.length ? `
        <table class="audit-diff">
          <thead>
            <tr>
              <th class="audit-diff__field-col">Campo</th>
              <th class="audit-diff__old-col">Prima</th>
              <th class="audit-diff__new-col">Dopo</th>
            </tr>
          </thead>
          <tbody>${tableRows.join("")}</tbody>
        </table>` : "";

      return `<div class="audit-entry">
        <div class="audit-entry__header">
          <span class="audit-entry__who">${escapeHtml(operator)}</span>
          <span class="audit-entry__when">${dateStr}</span>
        </div>
        ${tableHtml}${noteBlock}
      </div>`;
    }).filter(Boolean).join("");
  } catch (_) {
    auditList.innerHTML = '<p class="audit-modal__empty">Impossibile caricare la cronologia.</p>';
  }
}

function closeAuditModal() {
  auditOverlay.hidden = true;
  document.body.style.overflow = "";
}

auditClose.addEventListener("click", closeAuditModal);
auditOverlay.addEventListener("click", (e) => { if (e.target === auditOverlay) closeAuditModal(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !auditOverlay.hidden) closeAuditModal(); });

document.getElementById("drilldown-body").addEventListener("click", (e) => {
  const tr = e.target.closest("tr[data-id]");
  if (!tr) return;
  openAuditModal(tr.dataset.id, tr.dataset.patient);
});

document.getElementById("risk-table-body").addEventListener("click", (e) => {
  const tr = e.target.closest("tr[data-id]");
  if (!tr) return;
  openAuditModal(tr.dataset.id, tr.dataset.patient);
});

// ---------- init ----------
async function init() {
  try {
    const [past, upcoming] = await Promise.all([
      fetch("/db/appointments?past=true").then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); }),
      fetch("/db/appointments?upcoming=true").then((r) => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.json(); }),
    ]);
    ALL_ROWS      = past;
    UPCOMING_ROWS = upcoming;
    populateYearFilter(past, upcoming);
  } catch (err) {
    document.getElementById("chart").innerHTML = `<p class="chart__empty">Impossibile caricare i dati: ${err.message}</p>`;
    return;
  }

  renderPast();
  renderUpcoming();
}

// ---------- date filter event listeners ----------
function onDateFilterChange() {
  yearFilter  = parseInt(document.getElementById("year-filter").value)  || null;
  monthFilter = document.getElementById("month-filter").value !== "" ? parseInt(document.getElementById("month-filter").value) : null;
  dowFilter   = document.getElementById("dow-filter").value   !== "" ? parseInt(document.getElementById("dow-filter").value)   : null;
  agendaGroupFilter = null;
  updateDateFilterCount(ALL_ROWS, UPCOMING_ROWS);
  if (activeTab === "past") renderPast();
  else renderUpcoming();
}

document.getElementById("year-filter").addEventListener("change",  onDateFilterChange);
document.getElementById("month-filter").addEventListener("change", onDateFilterChange);
document.getElementById("dow-filter").addEventListener("change",   onDateFilterChange);
document.getElementById("date-filter-reset").addEventListener("click", () => {
  document.getElementById("year-filter").value  = "";
  document.getElementById("month-filter").value = "";
  document.getElementById("dow-filter").value   = "";
  yearFilter = monthFilter = dowFilter = null;
  agendaGroupFilter = null;
  document.getElementById("date-filter-count").textContent = "";
  if (activeTab === "past") renderPast();
  else renderUpcoming();
});

// ---------- event listeners ----------
document.getElementById("stat-erogati-card").addEventListener("click", () => toggleOutcomeFilter("erogato"));
document.getElementById("stat-non-erogati-card").addEventListener("click", () => toggleOutcomeFilter("non_erogato"));
document.getElementById("motivation-filter").addEventListener("change", () => renderDrilldown(applyDateFilter(ALL_ROWS)));
document.getElementById("prestazione-filter").addEventListener("change", (e) => {
  prestazioneFilter = e.target.value || null;
  agendaGroupFilter = null;
  renderDrilldown(applyDateFilter(ALL_ROWS));
});

document.getElementById("past-breakdown-ospedale").addEventListener("change", () => renderPastBreakdown(applyDateFilter(ALL_ROWS)));
document.getElementById("upcoming-breakdown-ospedale").addEventListener("change", () => renderUpcomingBreakdown(applyDateFilter(UPCOMING_ROWS)));

let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => {
    if (activeTab === "past") renderChart();
    else renderUpcomingChart(applyDateFilter(UPCOMING_ROWS));
  }, 150);
});

init();
