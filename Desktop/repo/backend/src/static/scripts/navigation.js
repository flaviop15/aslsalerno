const PAST_FREEZE_DAYS = 5;

// Table columns per tab.
const UPCOMING_COLUMNS = [
  { key: "_name",              label: "Paziente",        type: "string" },
  { key: "scheduledDate",      label: "Orario",          type: "date"   },
  { key: "executionUnit",      label: "Agenda",          type: "string" },
  { key: "productDescription", label: "Prestazione",     type: "string" },
  { key: "exemptionCode",      label: "Esenzione",       type: "string" },
  { key: "_payed",             label: "Pagamento",       type: "string" },
  { key: "no_show",            label: "Rischio no-show", type: "number" },
  { key: "_status",            label: "Stato",           type: "string" },
];

const PAST_COLUMNS = [
  { key: "_name",              label: "Paziente",        type: "string" },
  { key: "scheduledDate",      label: "Data visita",     type: "date"   },
  { key: "executionUnit",      label: "Agenda",          type: "string" },
  { key: "productDescription", label: "Prestazione",     type: "string" },
  { key: "exemptionCode",      label: "Esenzione",       type: "string" },
  { key: "_payed",             label: "Pagamento",       type: "string" },
  { key: "no_show",            label: "Rischio no-show", type: "number" },
  { key: "_outcome",           label: "Esito",           type: "string" },
];

const SEARCH_FIELDS = ["productDescription"];

const state = {
  appointments: [],
  activeTab: "upcoming",      // "upcoming" | "past"
  search: "",
  sortKey: "scheduledDate",
  sortDir: "desc",
  threshold: 40,
  outcomeFilter: null,        // null | "erogato" | "non_erogato" (past tab only)
  contactedFilter: null,      // null | "da_contattare" | "contattati" (upcoming tab only)
  ospedaleFilter: null,       // null | string
  sezioneFilter: null,        // null | string
  sottosezioneFilter: null,   // null | string
  shownFilter: null,          // null | "shown" | "no_show"
  openAppointment: null,      // quick-contact modal
  detailAppointment: null,    // detail record modal
  smartIds: null,   // composite "id|scheduledDate" keys
  smartSql: null,
  smartError: null,
  smartLoading: false,
  smartMode: "show",  // "show" = keep matched rows; "hide" = exclude matched rows
};

const keyOf = (a) => `${a.id}|${a.scheduledDate}`;

// ---------- time helpers ----------

function startOfToday() {
  const d = new Date();
  d.setHours(0, 0, 0, 0);
  return d;
}

function isUpcoming(a) {
  const when = new Date(a.scheduledDate);
  if (Number.isNaN(when.getTime())) return true;
  return when >= startOfToday();
}

function isPast(a) {
  return !isUpcoming(a);
}

function isFrozen(a) {
  const when = new Date(a.scheduledDate);
  if (Number.isNaN(when.getTime())) return false;
  const cutoff = new Date();
  cutoff.setDate(cutoff.getDate() - PAST_FREEZE_DAYS);
  cutoff.setHours(0, 0, 0, 0);
  return when < cutoff;
}

function isHighRisk(a) {
  return a.no_show >= state.threshold;
}

function isFlagged(a) {
  return isHighRisk(a) && isUpcoming(a);
}

// ---------- elements ----------

const els = {
  totalCount:    document.getElementById("total-count"),
  stat2Card:     document.getElementById("stat2-card"),
  stat2Value:    document.getElementById("stat2-value"),
  stat2Label:    document.getElementById("stat2-label"),
  stat3Card:     document.getElementById("stat3-card"),
  stat3Value:    document.getElementById("stat3-value"),
  stat3Label:    document.getElementById("stat3-label"),
  visible:       document.getElementById("visible-count"),
  stateMsg:      document.getElementById("state-message"),
  wrapper:       document.getElementById("table-wrapper"),
  head:          document.getElementById("table-head"),
  body:          document.getElementById("table-body"),
  searchInput:   document.getElementById("search-input"),
  searchHint:    document.getElementById("search-hint"),
  smartInput:    document.getElementById("smart-input"),
  smartSend:     document.getElementById("smart-send"),
  resetBtn:      document.getElementById("reset-btn"),
  threshold:     document.getElementById("threshold"),
  thresholdValue: document.getElementById("threshold-value"),
  thresholdCount: document.getElementById("threshold-count"),
  thresholdBar:  document.getElementById("threshold-bar"),
  tabUpcoming:   document.getElementById("tab-upcoming"),
  tabPast:       document.getElementById("tab-past"),
  tabUpcomingCount: document.getElementById("tab-upcoming-count"),
  tabPastCount:  document.getElementById("tab-past-count"),
  // Quick-contact modal
  modalOverlay:  document.getElementById("modal-overlay"),
  modalClose:    document.getElementById("modal-close"),
  modalPatient:  document.getElementById("modal-patient"),
  modalCall:     document.getElementById("modal-call"),
  modalContacted: document.getElementById("modal-contacted"),
  // Detail modal
  detailOverlay:       document.getElementById("detail-overlay"),
  detailClose:         document.getElementById("detail-close"),
  detailPatientName:   document.getElementById("detail-patient-name"),
  detailFrozen:        document.getElementById("detail-frozen"),
  detailPatientFields: document.getElementById("detail-patient-fields"),
  detailApptFields:    document.getElementById("detail-appointment-fields"),
  detailNotes:         document.getElementById("detail-notes"),
  detailAiWrap:        document.getElementById("detail-ai-wrap"),
  detailAiBtn:         document.getElementById("ai-suggest-btn"),
  aiSuggestions:       document.getElementById("ai-suggestions"),
  detailUpcomingActions: document.getElementById("detail-upcoming-actions"),
  detailContacted:     document.getElementById("detail-contacted"),
  detailOutcomeSection: document.getElementById("detail-outcome-section"),
  outcomeErogato:      document.getElementById("outcome-erogato"),
  outcomeNonErogato:   document.getElementById("outcome-non-erogato"),
  outcomeReasonSection: document.getElementById("outcome-reason-section"),
  detailOutcomeReason:  document.getElementById("detail-outcome-reason"),
  detailSave:          document.getElementById("detail-save"),
  detailHistoryList:   document.getElementById("detail-history-list"),
  detailHistorySection: document.getElementById("detail-history-section"),
  // Agenda hierarchy filters
  ospedaleFilter:      document.getElementById("ospedale-filter"),
  sezioneFilter:       document.getElementById("sezione-filter"),
  sottosezioneFilter:  document.getElementById("sottosezione-filter"),
  shownFilter1:        document.getElementById("shown-filter-1"),
  shownFilter2:        document.getElementById("shown-filter-2"),
  shownFilter3:        document.getElementById("shown-filter-3"),
};

// ---------- formatting ----------

function formatDate(value, withTime) {
  if (!value) return "—";
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return value;
  const opts = { day: "2-digit", month: "2-digit", year: "numeric" };
  if (withTime) { opts.hour = "2-digit"; opts.minute = "2-digit"; }
  return d.toLocaleString("it-IT", opts);
}

function patientName(a) {
  return `${a.patientLastName || ""} ${a.patientFirstName || ""}`.trim();
}

function _exemptionLabel(code) {
  if (!code) return "Non esente";
  const c = String(code).trim().toUpperCase();

  const FULL = new Set(["C01","C02","C03","C04","C05","C06","G01","G02","L01","L02",
    "S01","S02","N01","V01","V02","T01","D01","D02","D03","D04","D05","D06","F01","X01"]);
  if (FULL.has(c)) return "Esente";

  if (c === "E01" || c === "E02" || c === "E03" || c === "E04") return "Esenzione per reddito";

  if (c === "002A" || c === "B01"  || c === "L03" || c === "L04" ||
      c === "S03"  || c === "I01"  || c === "TDL01" || c === "M99" ||
      c === "A01"  || c === "A02") return "Esenzione parziale";
  if (c.startsWith("R")) return "Esenzione parziale";
  const mNum = c.match(/^M(\d{1,2})$/);
  if (mNum && +mNum[1] >= 0 && +mNum[1] <= 52) return "Esenzione parziale";
  const pNum = c.match(/^P0([1-3])$/);
  if (pNum) return "Esenzione parziale";
  const apNum = c.match(/^AP(\d{1,2})$/);
  if (apNum && +apNum[1] >= 1 && +apNum[1] <= 12) return "Esenzione parziale";

  return "Non esente";
}

// ---------- sorting ----------

function sortValue(a, key) {
  if (key === "_name")    return patientName(a).toUpperCase();
  if (key === "_outcome") return a.outcome || "";
  if (key === "_status")  return a.contacted ? "1" : "0";
  if (key === "_payed")   return a.payed === "pagato" ? "1" : "0";
  return a[key];
}

function compareBy(a, b, col) {
  const av = sortValue(a, col.key);
  const bv = sortValue(b, col.key);
  if (col.type === "number") return Number(av) - Number(bv);
  if (col.type === "date")   return new Date(av).getTime() - new Date(bv).getTime();
  return String(av ?? "").localeCompare(String(bv ?? ""), "it", { sensitivity: "base" });
}

function handleSort(key) {
  if (state.sortKey === key) {
    state.sortDir = state.sortDir === "asc" ? "desc" : "asc";
  } else {
    state.sortKey = key;
    state.sortDir = "asc";
  }
  render();
}

// ---------- agenda hierarchy ----------

function parseAgenda(executionUnit) {
  if (!executionUnit) return { ospedale: null, sezione: null, sottosezione: null };
  const parts = executionUnit.split(" - ");
  const ospedale = parts.length >= 2 ? `${parts[0]} - ${parts[1]}` : (parts[0] || null);
  return {
    ospedale,
    sezione:      parts[2] || null,
    sottosezione: parts[3] || null,
  };
}

function populateFilterBar() {
  const tabRows = state.appointments.filter(
    state.activeTab === "upcoming" ? isUpcoming : isPast
  );

  const ospedali = [...new Set(
    tabRows.map(a => parseAgenda(a.executionUnit).ospedale).filter(Boolean)
  )].sort();

  els.ospedaleFilter.innerHTML = '<option value="">Tutti gli ospedali</option>';
  for (const o of ospedali) {
    const opt = document.createElement("option");
    opt.value = o;
    opt.textContent = o;
    opt.selected = o === state.ospedaleFilter;
    els.ospedaleFilter.appendChild(opt);
  }

  const sezioneBase = state.ospedaleFilter
    ? tabRows.filter(a => parseAgenda(a.executionUnit).ospedale === state.ospedaleFilter)
    : tabRows;
  const sezioni = [...new Set(
    sezioneBase.map(a => parseAgenda(a.executionUnit).sezione).filter(Boolean)
  )].sort();

  els.sezioneFilter.innerHTML = '<option value="">Tutte le sezioni</option>';
  els.sezioneFilter.disabled = sezioni.length === 0;
  for (const s of sezioni) {
    const opt = document.createElement("option");
    opt.value = s;
    opt.textContent = s;
    opt.selected = s === state.sezioneFilter;
    els.sezioneFilter.appendChild(opt);
  }

  const sottosezioneBase = state.sezioneFilter
    ? sezioneBase.filter(a => parseAgenda(a.executionUnit).sezione === state.sezioneFilter)
    : sezioneBase;
  const sottosezioni = [...new Set(
    sottosezioneBase.map(a => parseAgenda(a.executionUnit).sottosezione).filter(Boolean)
  )].sort();

  els.sottosezioneFilter.innerHTML = '<option value="">Tutte le sottosezioni</option>';
  els.sottosezioneFilter.disabled = sottosezioni.length === 0;
  for (const s of sottosezioni) {
    const opt = document.createElement("option");
    opt.value = s;
    opt.textContent = s;
    opt.selected = s === state.sottosezioneFilter;
    els.sottosezioneFilter.appendChild(opt);
  }

  // Enable each shown-filter only when its hierarchy level has a selection.
  els.shownFilter1.disabled = !state.ospedaleFilter;
  els.shownFilter2.disabled = !state.sezioneFilter;
  els.shownFilter3.disabled = !state.sottosezioneFilter;
  const sv = state.shownFilter || "";
  els.shownFilter1.value = sv;
  els.shownFilter2.value = sv;
  els.shownFilter3.value = sv;
}

// ---------- visible rows ----------

function getVisible() {
  let rows = state.appointments.filter(
    state.activeTab === "upcoming" ? isUpcoming : isPast
  );

  if (state.activeTab === "past" && state.outcomeFilter) {
    rows = rows.filter((a) => a.outcome === state.outcomeFilter);
  }

  if (state.activeTab === "upcoming" && state.contactedFilter) {
    if (state.contactedFilter === "da_contattare") {
      rows = rows.filter((a) => isFlagged(a) && !a.contacted);
    } else if (state.contactedFilter === "contattati") {
      rows = rows.filter((a) => a.contacted);
    }
  }

  if (state.ospedaleFilter || state.sezioneFilter || state.sottosezioneFilter) {
    rows = rows.filter((a) => {
      const { ospedale, sezione, sottosezione } = parseAgenda(a.executionUnit);
      if (state.ospedaleFilter && ospedale !== state.ospedaleFilter) return false;
      if (state.sezioneFilter && sezione !== state.sezioneFilter) return false;
      if (state.sottosezioneFilter && sottosezione !== state.sottosezioneFilter) return false;
      return true;
    });
  }

  if (state.shownFilter) {
    rows = rows.filter((a) =>
      state.shownFilter === "shown" ? Boolean(a.shown) : !a.shown
    );
  }

  if (state.smartIds !== null) {
    if (state.smartMode === "hide") {
      const hideSet = new Set(state.smartIds);
      rows = rows.filter((a) => !hideSet.has(`${a.id}|${a.scheduledDate}`));
    } else {
      const rank = new Map(state.smartIds.map((key, i) => [key, i]));
      rows = rows.filter((a) => rank.has(`${a.id}|${a.scheduledDate}`)).sort((a, b) => rank.get(`${a.id}|${a.scheduledDate}`) - rank.get(`${b.id}|${b.scheduledDate}`));
    }
  }

  const q = state.search.trim().toLowerCase();
  if (q) {
    rows = rows.filter((a) =>
      SEARCH_FIELDS.map((f) => a[f] ?? "").join(" ").toLowerCase().includes(q)
    );
  }

  if (state.sortKey) {
    const cols = state.activeTab === "upcoming" ? UPCOMING_COLUMNS : PAST_COLUMNS;
    const col = cols.find((c) => c.key === state.sortKey);
    if (col) {
      const factor = state.sortDir === "asc" ? 1 : -1;
      rows = [...rows].sort((a, b) => compareBy(a, b, col) * factor);
    }
  }

  return rows;
}

// ---------- render head ----------

function renderHead() {
  els.head.innerHTML = "";
  const cols = state.activeTab === "upcoming" ? UPCOMING_COLUMNS : PAST_COLUMNS;
  for (const col of cols) {
    const isActive = state.sortKey === col.key;
    const arrow = isActive ? (state.sortDir === "asc" ? "▲" : "▼") : "↕";
    const th = document.createElement("th");
    th.setAttribute("aria-sort", isActive ? (state.sortDir === "asc" ? "ascending" : "descending") : "none");
    const btn = document.createElement("button");
    btn.type = "button";
    btn.className = `sort-header${isActive ? " is-active" : ""}`;
    btn.innerHTML = `${col.label}<span class="sort-header__arrow" aria-hidden="true">${arrow}</span>`;
    btn.addEventListener("click", () => handleSort(col.key));
    th.appendChild(btn);
    els.head.appendChild(th);
  }
}

// ---------- render body ----------

function renderCell(td, a, col) {
  switch (col.key) {
    case "_name": {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "row-name-btn";
      btn.textContent = patientName(a);
      btn.addEventListener("click", (e) => { e.stopPropagation(); openDetail(a); });
      td.appendChild(btn);
      break;
    }
    case "scheduledDate":
      td.textContent = formatDate(a.scheduledDate, state.activeTab === "upcoming");
      break;
    case "no_show": {
      const span = document.createElement("span");
      const val = Number(a.no_show);
      const tier = val >= 60 ? "high" : val >= 30 ? "mid" : "low";
      span.className = `no-show__value no-show__value--${tier}`;
      span.textContent = `${val.toFixed(1)}%`;
      td.appendChild(span);
      break;
    }
    case "_status": {
      td.className = "flag-cell";
      if (a.contacted) {
        const badge = document.createElement("span");
        badge.className = "badge badge--contacted";
        badge.textContent = "✓ Contattato";
        td.appendChild(badge);
      } else if (isFlagged(a)) {
        const flagBtn = document.createElement("button");
        flagBtn.type = "button";
        flagBtn.className = "flag";
        flagBtn.textContent = "⚑";
        flagBtn.title = `No-show ${Number(a.no_show).toFixed(1)}% ≥ soglia ${state.threshold}%`;
        flagBtn.addEventListener("click", (e) => { e.stopPropagation(); openModal(a); });
        td.appendChild(flagBtn);
      }
      break;
    }
    case "_payed": {
      const _PAYED_TABLE = { pagato: "Pagato", non_pagato: "Non pagato", pagato_senza_ricevuta: "Pagato senza ricevuta", da_verificare: "Da verificare" };
      td.textContent = _PAYED_TABLE[a.payed] || "—";
      break;
    }
    case "exemptionCode": {
      td.textContent = _exemptionLabel(a.exemptionCode);
      break;
    }
    case "_outcome": {
      let badge;
      if (a.outcome === "erogato") {
        badge = document.createElement("span");
        badge.className = "outcome-badge outcome-badge--erogato";
        badge.textContent = "✓ Erogato";
      } else if (a.outcome === "non_erogato") {
        badge = document.createElement("span");
        badge.className = "outcome-badge outcome-badge--non-erogato";
        badge.textContent = "✗ Non erogato";
      } else {
        badge = document.createElement("span");
        badge.className = "outcome-badge outcome-badge--pending";
        badge.textContent = "— In attesa";
      }
      td.appendChild(badge);
      if (a.outcome === "non_erogato" && a.outcome_reason) {
        const rtag = document.createElement("span");
        rtag.className = "outcome-reason-tag";
        rtag.textContent = a.outcome_reason;
        td.appendChild(rtag);
      }
      if (isFrozen(a)) {
        const lock = document.createElement("span");
        lock.className = "frozen-tag";
        lock.title = "Archiviato (oltre 5 giorni)";
        lock.textContent = "🔒";
        td.appendChild(lock);
      }
      break;
    }
    default:
      td.textContent = a[col.key] ?? "—";
  }
}

function renderBody(rows) {
  els.body.innerHTML = "";
  const cols = state.activeTab === "upcoming" ? UPCOMING_COLUMNS : PAST_COLUMNS;
  for (const a of rows) {
    const tr = document.createElement("tr");
    if (state.activeTab === "upcoming") {
      if (isFlagged(a) && !a.contacted) tr.className = "is-flagged";
    } else {
      const classes = [];
      if (isHighRisk(a)) classes.push("is-flagged");
      if (isFrozen(a)) classes.push("is-frozen");
      tr.className = classes.join(" ");
    }
    tr.style.cursor = "pointer";
    tr.addEventListener("click", () => openDetail(a));
    for (const col of cols) {
      const td = document.createElement("td");
      renderCell(td, a, col);
      tr.appendChild(td);
    }
    els.body.appendChild(tr);
  }
}

// ---------- stats ----------

function renderStats(rows) {
  els.totalCount.textContent = rows.length;
  if (state.activeTab === "upcoming") {
    const flagged = rows.filter((a) => isFlagged(a) && !a.contacted).length;
    els.stat2Value.textContent = flagged;
    els.stat2Label.textContent = "Da contattare";
    els.stat3Value.textContent = rows.filter((a) => a.contacted).length;
    els.stat3Label.textContent = "Contattati";
    els.thresholdBar.hidden = false;
    els.thresholdValue.textContent = `${state.threshold}%`;
    els.thresholdCount.textContent = `${flagged} da contattare`;

    els.stat2Card.className = `stat stat--warn stat--clickable${state.contactedFilter === "da_contattare" ? " is-selected" : ""}`;
    els.stat3Card.className = `stat stat--ok stat--clickable${state.contactedFilter === "contattati" ? " is-selected" : ""}`;
  } else {
    const highRisk = rows.filter((a) => isHighRisk(a)).length;
    els.stat2Value.textContent = rows.filter((a) => a.outcome === "erogato").length;
    els.stat2Label.textContent = "Erogati";
    els.stat3Value.textContent = rows.filter((a) => a.outcome === "non_erogato").length;
    els.stat3Label.textContent = "Non erogati";
    els.thresholdBar.hidden = false;
    els.thresholdValue.textContent = `${state.threshold}%`;
    els.thresholdCount.textContent = `${highRisk} a rischio elevato`;

    els.stat2Card.className = `stat stat--ok stat--clickable${state.outcomeFilter === "erogato" ? " is-selected" : ""}`;
    els.stat3Card.className = `stat stat--bad stat--clickable${state.outcomeFilter === "non_erogato" ? " is-selected" : ""}`;
  }
}

function toggleOutcomeFilter(value) {
  if (state.activeTab !== "past") return;
  state.outcomeFilter = state.outcomeFilter === value ? null : value;
  render();
}

function toggleContactedFilter(value) {
  if (state.activeTab !== "upcoming") return;
  state.contactedFilter = state.contactedFilter === value ? null : value;
  render();
}

// ---------- render ----------

function render() {
  populateFilterBar();
  const rows = getVisible();
  renderHead();
  renderBody(rows);
  renderStats(rows);

  els.visible.textContent = `${rows.length} appuntamenti`;
  els.tabUpcoming.classList.toggle("tab--active", state.activeTab === "upcoming");
  els.tabPast.classList.toggle("tab--active", state.activeTab === "past");
  els.tabUpcoming.setAttribute("aria-selected", state.activeTab === "upcoming");
  els.tabPast.setAttribute("aria-selected", state.activeTab === "past");

  const upcomingTotal = state.appointments.filter(isUpcoming).length;
  const pastTotal = state.appointments.filter(isPast).length;
  els.tabUpcomingCount.textContent = `${upcomingTotal} in programma`;
  els.tabPastCount.textContent = `${pastTotal} archiviati`;

  const empty = rows.length === 0;
  els.wrapper.hidden = empty;
  els.stateMsg.hidden = !empty;
  if (empty) els.stateMsg.textContent = "Nessun appuntamento trovato.";
}

// ---------- quick-contact modal ----------

function openModal(a) {
  state.openAppointment = a;
  els.modalPatient.textContent = `${patientName(a)} — ${Number(a.no_show).toFixed(1)}%`;
  els.modalCall.href = `tel:${a.patientPhone}`;
  els.modalCall.textContent = `📞 Chiama ${a.patientPhone}`;
  els.modalOverlay.hidden = false;
}

function closeModal() {
  state.openAppointment = null;
  els.modalOverlay.hidden = true;
}

async function markContacted() {
  const a = state.openAppointment;
  closeModal();
  if (!a) return;
  a.contacted = 1;
  render();
  // Auto-save immediately so operator doesn't need an extra step.
  await fetch("/db/appointments/status", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify([{ id: a.id, scheduledDate: a.scheduledDate, contacted: true, shown: Boolean(a.shown) }]),
  });
}

// ---------- detail record modal ----------

function detailField(label, value) {
  const el = document.createElement("div");
  el.className = "detail-field";
  el.innerHTML = `<span class="detail-field__label">${label}</span><span class="detail-field__value">${value || "—"}</span>`;
  return el;
}

function detailSelectField(label, id, value, options) {
  const el = document.createElement("div");
  el.className = "detail-field";
  const labelEl = document.createElement("span");
  labelEl.className = "detail-field__label";
  labelEl.textContent = label;
  const select = document.createElement("select");
  select.id = id;
  select.className = "detail-field__select";
  for (const [val, text] of options) {
    const opt = document.createElement("option");
    opt.value = val;
    opt.textContent = text;
    opt.selected = String(value ?? "") === val;
    select.appendChild(opt);
  }
  el.appendChild(labelEl);
  el.appendChild(select);
  return el;
}

function detailEditableField(label, id, value, type, { callBtn = false, disabled = false } = {}) {
  const el = document.createElement("div");
  el.className = "detail-field";
  const labelEl = document.createElement("span");
  labelEl.className = "detail-field__label";
  labelEl.textContent = label;
  const input = document.createElement("input");
  input.type = type || "text";
  input.id = id;
  input.className = "detail-field__input";
  input.value = value || "";
  input.disabled = disabled;
  el.appendChild(labelEl);

  if (callBtn) {
    const group = document.createElement("div");
    group.className = "detail-field__input-group";
    group.appendChild(input);
    const a = document.createElement("a");
    a.className = "detail-call-btn";
    a.title = "Chiama paziente";
    a.href = `tel:${value || ""}`;
    a.innerHTML = `<svg viewBox="0 0 24 24" width="16" height="16" fill="none" aria-hidden="true"><path d="M6.6 10.8a15.2 15.2 0 006.6 6.6l2.2-2.2a1 1 0 011.1-.24 11.5 11.5 0 003.6.72 1 1 0 011 1V21a1 1 0 01-1 1A17 17 0 013 5a1 1 0 011-1h3.5a1 1 0 011 1c0 1.25.2 2.45.54 3.58a1 1 0 01-.25 1.1L6.6 10.8z" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>`;
    // Keep the href in sync when the input changes.
    input.addEventListener("input", () => { a.href = `tel:${input.value}`; });
    group.appendChild(a);
    el.appendChild(group);
  } else {
    el.appendChild(input);
  }

  return el;
}

function openDetail(a) {
  state.detailAppointment = a;
  const frozen = isFrozen(a);
  const past = isPast(a);

  els.detailPatientName.textContent = patientName(a);
  els.detailFrozen.hidden = !frozen;

  // Patient fields — all editable when not frozen.
  els.detailPatientFields.innerHTML = "";
  if (frozen) {
    [
      ["Cognome",              a.patientLastName],
      ["Nome",                 a.patientFirstName],
      ["Codice fiscale",       a.patientCode],
      ["Data di nascita",      formatDate(a.patientBirthDate, false)],
      ["Sesso",                a.patientSex],
      ["Comune di residenza",  a.comuneResidenza],
    ].forEach(([lbl, val]) => els.detailPatientFields.appendChild(detailField(lbl, val)));
    els.detailPatientFields.appendChild(detailEditableField("Telefono Prenotazione", "detail-phone", a.patientPhone, "tel", { callBtn: true, disabled: true }));
    els.detailPatientFields.appendChild(detailEditableField("Telefono", "detail-telefono", a.telefono, "tel", { callBtn: true, disabled: true }));
    els.detailPatientFields.appendChild(detailField("Email", a.patientEmail));
  } else {
    els.detailPatientFields.appendChild(detailField("Cognome", a.patientLastName));
    els.detailPatientFields.appendChild(detailField("Nome", a.patientFirstName));
    els.detailPatientFields.appendChild(detailField("Codice fiscale", a.patientCode));
    els.detailPatientFields.appendChild(detailField("Data di nascita", formatDate(a.patientBirthDate, false)));
    els.detailPatientFields.appendChild(detailField("Sesso", a.patientSex));
    els.detailPatientFields.appendChild(detailField("Comune di residenza", a.comuneResidenza));
    els.detailPatientFields.appendChild(detailEditableField("Telefono Prenotazione", "detail-phone", a.patientPhone, "tel", { callBtn: true, disabled: true }));
    els.detailPatientFields.appendChild(detailEditableField("Telefono", "detail-telefono", a.telefono, "tel", { callBtn: true }));
    els.detailPatientFields.appendChild(detailField("Email", a.patientEmail));
  }

  // Appointment fields — all editable when not frozen.
  // scheduledDate is the record primary key and cannot be changed.
  els.detailApptFields.innerHTML = "";
  els.detailApptFields.appendChild(detailField("Data/ora", formatDate(a.scheduledDate, true)));

  if (frozen) {
    [
      ["Agenda",                      a.executionUnit],
      ["Prestazione",                  a.productDescription],
      ["Medico curante",               a.attendingDoctor],
      ["Postazione",                           a.postazione],
      ["Recapito alternativo per televisita",  a.alternativePhone],
      ["Referente recapito alternativo",        a.alternativePhoneRef],
      ["Stato prenotazione",           a.bookingStatus],
      ["Esenzione",                    _exemptionLabel(a.exemptionCode)],
      ["Stato Pagamento",              { pagato: "Pagato", non_pagato: "Non pagato", pagato_senza_ricevuta: "Pagato senza ricevuta", da_verificare: "Da verificare" }[a.payed] || "—"],
      ["Rischio no-show",              `${Number(a.no_show ?? 0).toFixed(1)}%`],
      ["Note CUP",                     a.noteCup],
      ["Annotazioni",                  a.annotazioni],
      ["Esito visita ASL",             a.visitOutcomeAsl],
      ["Esito visita CUP",             a.visitOutcomeCup],
    ].forEach(([lbl, val]) => els.detailApptFields.appendChild(detailField(lbl, val)));
  } else {
    els.detailApptFields.appendChild(detailField("Agenda", a.executionUnit));
    els.detailApptFields.appendChild(detailField("Prestazione", a.productDescription));
    els.detailApptFields.appendChild(detailField("Medico curante", a.attendingDoctor));
    els.detailApptFields.appendChild(detailEditableField("Postazione", "detail-postazione", a.postazione, "text"));
    els.detailApptFields.appendChild(detailEditableField("Recapito alternativo per televisita", "detail-alt-phone", a.alternativePhone, "tel", { callBtn: true }));
    els.detailApptFields.appendChild(detailEditableField("Referente recapito alternativo", "detail-alt-phone-ref", a.alternativePhoneRef, "text"));
    els.detailApptFields.appendChild(detailField("Stato prenotazione", a.bookingStatus));
    els.detailApptFields.appendChild(detailField("Esenzione", _exemptionLabel(a.exemptionCode)));
    els.detailApptFields.appendChild(detailField("Stato Pagamento", { pagato: "Pagato", non_pagato: "Non pagato", pagato_senza_ricevuta: "Pagato senza ricevuta", da_verificare: "Da verificare" }[a.payed] || "—"));
    els.detailApptFields.appendChild(detailField("Rischio no-show", `${Number(a.no_show ?? 0).toFixed(1)}%`));
    els.detailApptFields.appendChild(detailField("Note CUP", a.noteCup));
    els.detailApptFields.appendChild(detailEditableField("Esito visita ASL", "detail-visit-outcome-asl", a.visitOutcomeAsl, "text"));
    els.detailApptFields.appendChild(detailEditableField("Annotazioni", "detail-annotazioni", a.annotazioni, "text"));
    if (past) {
      els.detailApptFields.appendChild(detailField("Esito visita CUP", a.visitOutcomeCup));
    }
  }

  // Notes
  els.detailNotes.value = a.notes || "";
  els.detailNotes.disabled = frozen;

  // AI suggest section: shown for all non-frozen records.
  els.detailAiWrap.hidden = frozen;
  els.aiSuggestions.hidden = true;
  els.aiSuggestions.innerHTML = "";
  els.detailAiBtn.disabled = false;
  els.detailAiBtn.textContent = "✨ Analizza note con AI";

  // Contacted toggle: only for upcoming appointments (not relevant once the visit is past).
  els.detailUpcomingActions.hidden = past;
  els.detailContacted.checked = Boolean(a.contacted);
  els.detailContacted.disabled = frozen;

  if (past) {
    els.detailOutcomeSection.hidden = false;
    els.outcomeErogato.classList.toggle("is-active", a.outcome === "erogato");
    els.outcomeNonErogato.classList.toggle("is-active", a.outcome === "non_erogato");
    els.outcomeReasonSection.hidden = a.outcome !== "non_erogato";
    els.detailOutcomeReason.value = a.outcome_reason || "";
    els.detailOutcomeReason.classList.remove("is-invalid");
    els.outcomeErogato.disabled = frozen;
    els.outcomeNonErogato.disabled = frozen;
    els.detailOutcomeReason.disabled = frozen;
  } else {
    els.detailOutcomeSection.hidden = true;
  }

  els.detailSave.hidden = frozen;
  els.detailSave.disabled = false;
  els.detailSave.textContent = "Salva";
  els.detailOverlay.hidden = false;

  // Show audit history for all appointments
  els.detailHistorySection.hidden = false;
  loadDetailHistory(a);
}

const _DETAIL_PAYED_LABELS = { pagato: "Pagato", non_pagato: "Non pagato", pagato_senza_ricevuta: "Pagato senza ricevuta", da_verificare: "Da verificare" };
const _DETAIL_AUDITABLE = new Set(["contacted", "notes", "no_show", "payed"]);

function formatDetailAuditValue(field, value) {
  if (value === null || value === undefined || value === "") return null;
  if (field === "contacted") return (value === true || value === 1 || value === "true") ? "Contattato" : "Non contattato";
  if (field === "payed") return _DETAIL_PAYED_LABELS[value] || String(value);
  if (field === "no_show") return `${Number(value).toFixed(1)}%`;
  return String(value);
}

async function loadDetailHistory(a) {
  const container = document.getElementById("detail-history-list");
  if (!container) return;
  container.innerHTML = '<p class="detail-history__loading">Caricamento…</p>';

  try {
    const res = await fetch(`/db/audit?appointment_id=${a.id}`);
    if (!res.ok) throw new Error();
    const entries = await res.json();

    if (entries.length === 0) {
      container.innerHTML = '<p class="detail-history__empty">Nessuna modifica registrata.</p>';
      return;
    }

    const sorted = [...entries].sort((e1, e2) => e1.id - e2.id);
    const runningState = {};
    const processed = sorted.map((entry) => {
      let raw = {};
      try { raw = typeof entry.changes === "string" ? JSON.parse(entry.changes) : entry.changes; } catch (_) {}
      const resolved = {};
      for (const [field, value] of Object.entries(raw)) {
        if (!_DETAIL_AUDITABLE.has(field)) continue;
        const isNewFmt = typeof value === "object" && value !== null && "old" in value && "new" in value;
        if (isNewFmt) {
          resolved[field] = { old: value.old, new: value.new };
          runningState[field] = value.new;
        } else {
          resolved[field] = { old: runningState[field] ?? null, new: value };
          runningState[field] = value;
        }
      }
      return { ...entry, resolved };
    });
    processed.reverse();

    const _FIELD_LABELS = { contacted: "Contattato", notes: "Note", no_show: "Rischio no-show", payed: "Ticket pagato" };

    container.innerHTML = processed.map((entry) => {
      const ts = new Date(entry.ts).toLocaleString("it-IT", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
      const rows = Object.entries(entry.resolved).filter(([, v]) => {
        if (v.field === "notes") return true;
        const oldFmt = formatDetailAuditValue(v.field ?? "", v.old);
        const newFmt = formatDetailAuditValue(v.field ?? "", v.new);
        return oldFmt !== newFmt;
      });

      const changes = Object.entries(entry.resolved).map(([field, v]) => {
        if (field === "notes") {
          const oldNote = v.old ? `<span class="detail-history__note detail-history__note--old">${escapeHtml(String(v.old))}</span>` : "";
          const newNote = v.new ? `<span class="detail-history__note detail-history__note--new">${escapeHtml(String(v.new))}</span>` : "";
          if (!oldNote && !newNote) return "";
          return `<div class="detail-history__notes-block">${oldNote}${newNote}</div>`;
        }
        const oldFmt = formatDetailAuditValue(field, v.old);
        const newFmt = formatDetailAuditValue(field, v.new);
        if (!newFmt || oldFmt === newFmt) return "";
        const oldStr = oldFmt ? `<span class="detail-history__old">${escapeHtml(oldFmt)}</span> → ` : "";
        return `<div class="detail-history__change"><span class="detail-history__field">${_FIELD_LABELS[field] || field}</span>: ${oldStr}<span class="detail-history__new">${escapeHtml(newFmt)}</span></div>`;
      }).filter(Boolean).join("");

      if (!changes) return "";

      return `<div class="detail-history__entry">
        <div class="detail-history__meta"><span class="detail-history__operator">${escapeHtml(entry.operator)}</span><span class="detail-history__ts">${ts}</span></div>
        ${changes}
      </div>`;
    }).filter(Boolean).join("") || '<p class="detail-history__empty">Nessuna modifica rilevante.</p>';

  } catch (_) {
    container.innerHTML = '<p class="detail-history__empty">Impossibile caricare la cronologia.</p>';
  }
}

function closeDetail() {
  state.detailAppointment = null;
  els.detailOverlay.hidden = true;
}

function setOutcome(value) {
  const a = state.detailAppointment;
  if (!a || isFrozen(a)) return;
  a.outcome = a.outcome === value ? null : value;
  if (a.outcome !== "non_erogato") a.outcome_reason = null;
  els.outcomeErogato.classList.toggle("is-active", a.outcome === "erogato");
  els.outcomeNonErogato.classList.toggle("is-active", a.outcome === "non_erogato");
  els.outcomeReasonSection.hidden = a.outcome !== "non_erogato";
  els.detailOutcomeReason.value = a.outcome_reason || "";
  els.detailOutcomeReason.classList.remove("is-invalid");
}

async function saveDetail() {
  const a = state.detailAppointment;
  if (!a) return;

  const past = isPast(a);

  // Motivazione is compulsory whenever the outcome is "non erogato".
  if (past && a.outcome === "non_erogato" && !els.detailOutcomeReason.value) {
    els.detailOutcomeReason.classList.add("is-invalid");
    els.detailOutcomeReason.focus();
    els.detailSave.textContent = "⚠ Seleziona una motivazione";
    setTimeout(() => { els.detailSave.textContent = "Salva"; }, 2000);
    return;
  }

  // Read editable inputs — these elements only exist when not frozen.
  function inputVal(id) {
    const el = document.getElementById(id);
    return el ? el.value.trim() || null : null;
  }
  function selectVal(id) {
    const el = document.getElementById(id);
    return el ? el.value || null : null;
  }

  const payload = {
    id: a.id,
    scheduledDate: a.scheduledDate,
    contacted: els.detailContacted.checked,
    shown: Boolean(a.shown),
    notes: els.detailNotes.value.trim() || null,
    outcome: past ? (a.outcome || null) : null,
    outcome_reason: past && a.outcome === "non_erogato" ? (a.outcome_reason || null) : null,
    // Patient fields
    patientLastName:  inputVal("detail-lastname")  ?? a.patientLastName,
    patientFirstName: inputVal("detail-firstname") ?? a.patientFirstName,
    patientCode:      inputVal("detail-code")      ?? a.patientCode,
    patientBirthDate: inputVal("detail-birthdate") ?? a.patientBirthDate,
    patientSex:       selectVal("detail-sex")      ?? a.patientSex,
    patientPhone:     inputVal("detail-phone")     ?? a.patientPhone,
    patientEmail:     inputVal("detail-email")     ?? a.patientEmail,
    // Appointment fields
    productDescription: inputVal("detail-product")         ?? a.productDescription,
    executionUnit:      inputVal("detail-unit")            ?? a.executionUnit,
    attendingDoctor:    inputVal("detail-doctor")          ?? a.attendingDoctor,
    exemptionCode:      inputVal("detail-exemption")       ?? a.exemptionCode,
    bookingStatus:      selectVal("detail-booking-status") ?? a.bookingStatus,
    payed:              (() => { const el = document.getElementById("detail-payed"); return el ? (el.value || null) : (a.payed || null); })(),
    prescriptionAmount: a.prescriptionAmount,
    no_show:            a.no_show ?? null,
    // Contact fields
    postazione:          inputVal("detail-postazione")         ?? a.postazione,
    alternativePhone:    inputVal("detail-alt-phone")           ?? a.alternativePhone,
    alternativePhoneRef: inputVal("detail-alt-phone-ref")       ?? a.alternativePhoneRef,
    telefono:            inputVal("detail-telefono")            ?? a.telefono,
    visitOutcomeAsl:     inputVal("detail-visit-outcome-asl")   ?? a.visitOutcomeAsl,
    annotazioni:         inputVal("detail-annotazioni")         ?? a.annotazioni,
  };

  els.detailSave.disabled = true;
  els.detailSave.textContent = "Salvataggio…";

  try {
    const res = await fetch("/db/appointments/record", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) {
      const body = await res.json().catch(() => ({}));
      const msg = Array.isArray(body.detail)
        ? body.detail.map(e => e.msg || JSON.stringify(e)).join("; ")
        : body.detail || `HTTP ${res.status}`;
      throw new Error(msg);
    }

    // Sync local state
    Object.assign(a, {
      contacted:          payload.contacted ? 1 : 0,
      notes:              payload.notes,
      outcome:            payload.outcome,
      outcome_reason:     payload.outcome_reason,
      patientLastName:    payload.patientLastName,
      patientFirstName:   payload.patientFirstName,
      patientCode:        payload.patientCode,
      patientBirthDate:   payload.patientBirthDate,
      patientSex:         payload.patientSex,
      patientPhone:       payload.patientPhone,
      patientEmail:       payload.patientEmail,
      productDescription: payload.productDescription,
      executionUnit:      payload.executionUnit,
      attendingDoctor:    payload.attendingDoctor,
      exemptionCode:      payload.exemptionCode,
      bookingStatus:      payload.bookingStatus,
      payed:              payload.payed,
      prescriptionAmount: payload.prescriptionAmount,
      postazione:          payload.postazione,
      alternativePhone:    payload.alternativePhone,
      alternativePhoneRef: payload.alternativePhoneRef,
      visitOutcomeAsl:     payload.visitOutcomeAsl,
      annotazioni:         payload.annotazioni,
    });

    // Clear notes — the saved note is now in history
    els.detailNotes.value = "";
    a.notes = null;

    els.detailSave.textContent = "✓ Salvato";
    render();
    setTimeout(closeDetail, 400);
  } catch (err) {
    els.detailSave.textContent = `⚠ ${err.message}`;
    els.detailSave.disabled = false;
    console.error(err);
  }
}

// ---------- AI suggest from notes ----------

const _PAYED_DISPLAY = { pagato: "Pagato", non_pagato: "Non pagato", pagato_senza_ricevuta: "Pagato senza ricevuta", da_verificare: "Da verificare" };

function formatSuggestedValue(field, val) {
  if (field === "payed") return _PAYED_DISPLAY[val] || val;
  if (field === "contacted") return val === "true" ? "Sì" : "No";
  if (field === "no_show") return `${val}%`;
  return val;
}

const FIELD_INPUT_MAP = {
  patientPhone: (val) => {
    const el = document.getElementById("detail-phone");
    if (el) { el.value = val; el.dispatchEvent(new Event("input")); }
  },
  patientEmail: (val) => {
    const el = document.getElementById("detail-email");
    if (el) { el.value = val; el.dispatchEvent(new Event("input")); }
  },
  payed: (val) => {
    const el = document.getElementById("detail-payed");
    if (el) el.value = val;
  },
  contacted: (val) => {
    const el = document.getElementById("detail-contacted");
    if (el) el.checked = val === "true";
    const a = state.detailAppointment;
    if (a) a.contacted = val === "true" ? 1 : 0;
  },
  no_show: (val) => {
    const a = state.detailAppointment;
    if (a) { a.no_show = parseFloat(val); render(); }
  },
  alternativePhone: (val) => {
    const el = document.getElementById("detail-alt-phone");
    if (el) { el.value = val; el.dispatchEvent(new Event("input")); }
  },
  alternativePhoneRef: (val) => {
    const el = document.getElementById("detail-alt-phone-ref");
    if (el) el.value = val;
  },
  visitOutcomeAsl: (val) => {
    const el = document.getElementById("detail-visit-outcome-asl");
    if (el) el.value = val;
  },
};

function renderAiSuggestions(suggestions) {
  els.aiSuggestions.innerHTML = "";
  if (suggestions.length === 0) {
    els.aiSuggestions.innerHTML = '<p class="ai-suggestions__empty">Nessun aggiornamento rilevato nelle note.</p>';
    els.aiSuggestions.hidden = false;
    return;
  }

  for (const s of suggestions) {
    const card = document.createElement("div");
    card.className = "ai-suggestion-card";
    const displayVal = formatSuggestedValue(s.field, s.suggested);
    card.innerHTML = `
      <div class="ai-suggestion-card__head">
        <span class="ai-suggestion-card__label">${s.label}</span>
        <span class="ai-suggestion-card__arrow">→</span>
        <span class="ai-suggestion-card__value">${displayVal}</span>
      </div>
      <div class="ai-suggestion-card__current">Valore attuale: <em>${s.current}</em></div>
      <div class="ai-suggestion-card__actions">
        <button type="button" class="ai-accept-btn">✓ Accetta</button>
        <button type="button" class="ai-reject-btn">✗ Ignora</button>
      </div>`;

    card.querySelector(".ai-accept-btn").addEventListener("click", () => {
      const handler = FIELD_INPUT_MAP[s.field];
      if (handler) handler(s.suggested);
      card.classList.add("ai-suggestion-card--accepted");
      card.querySelector(".ai-suggestion-card__actions").innerHTML = '<span class="ai-suggestion-card__done">✓ Applicato</span>';
    });

    card.querySelector(".ai-reject-btn").addEventListener("click", () => {
      card.remove();
      if (els.aiSuggestions.querySelectorAll(".ai-suggestion-card").length === 0) {
        els.aiSuggestions.innerHTML = '<p class="ai-suggestions__empty">Nessun aggiornamento rilevato nelle note.</p>';
      }
    });

    els.aiSuggestions.appendChild(card);
  }
  els.aiSuggestions.hidden = false;
}

async function runAiSuggest() {
  const a = state.detailAppointment;
  if (!a) return;
  const notes = els.detailNotes.value.trim();
  if (!notes) {
    els.aiSuggestions.innerHTML = '<p class="ai-suggestions__empty">Aggiungi delle note prima di analizzare.</p>';
    els.aiSuggestions.hidden = false;
    return;
  }

  els.detailAiBtn.disabled = true;
  els.detailAiBtn.textContent = "✨ Analisi in corso…";

  try {
    const res = await fetch("/ai/suggest", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ notes, appointment: a }),
    });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const { suggestions } = await res.json();
    renderAiSuggestions(suggestions);
  } catch (err) {
    els.aiSuggestions.innerHTML = `<p class="ai-suggestions__empty ai-suggestions__empty--error">⚠ ${err.message}</p>`;
    els.aiSuggestions.hidden = false;
  } finally {
    els.detailAiBtn.disabled = false;
    els.detailAiBtn.textContent = "✨ Analizza note con AI";
  }
}

// ---------- smart search ----------

function escapeHtml(text) {
  return text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function renderHint() {
  const hint = els.searchHint;
  if (!hint) return;
  hint.classList.remove("app__search-hint--error");
  if (state.smartLoading) {
    hint.textContent = "✨ Interpretazione della richiesta…";
  } else if (state.smartError) {
    hint.classList.add("app__search-hint--error");
    hint.textContent = `⚠ ${state.smartError}`;
  } else if (state.smartSql) {
    const verb = state.smartMode === "hide" ? "Nascosto con" : "Filtrato con";
    hint.innerHTML = `✨ ${verb} <code class="app__search-sql">${escapeHtml(state.smartSql)}</code>`;
  } else {
    hint.textContent = "";
  }
}

function clearSmartSearch() {
  state.smartIds = null;
  state.smartSql = null;
  state.smartError = null;
  state.smartMode = "show";
  renderHint();
  render();
}

function resetFilters() {
  state.search = "";
  state.outcomeFilter = null;
  state.contactedFilter = null;
  state.ospedaleFilter = null;
  state.sezioneFilter = null;
  state.sottosezioneFilter = null;
  state.shownFilter = null;
  state.sortKey = "scheduledDate";
  state.sortDir = "desc";
  state.smartIds = null;
  state.smartSql = null;
  state.smartError = null;
  state.smartMode = "show";
  els.searchInput.value = "";
  els.smartInput.value = "";
  renderHint();
  render();
}

async function runSmartSearch() {
  const raw = els.smartInput.value.trim();
  if (!raw || state.smartLoading) return;

  // Detect "nascondi" prefix → invert the filter (hide matched rows).
  const hidePattern = /^nascondi\S*\s*/i;
  const isHide = hidePattern.test(raw);
  const query = raw.replace(hidePattern, "").trim() || raw;

  state.smartMode = isHide ? "hide" : "show";
  state.smartLoading = true;
  state.smartError = null;
  els.smartSend.disabled = true;
  renderHint();
  try {
    const res = await fetch("/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query }),
    });
    const payload = await res.json();
    if (!res.ok) throw new Error(payload.detail || "Ricerca non riuscita");
    state.smartIds = payload.keys;
    state.smartSql = payload.sql;
    state.sortKey = null;
    render();
  } catch (err) {
    state.smartError = err.message;
    state.smartIds = null;
    state.smartSql = null;
  } finally {
    state.smartLoading = false;
    els.smartSend.disabled = false;
    renderHint();
  }
}

// ---------- wiring ----------

els.tabUpcoming.addEventListener("click", () => {
  state.activeTab = "upcoming";
  state.sortKey = "scheduledDate";
  state.sortDir = "desc";
  state.outcomeFilter = null;
  state.contactedFilter = null;
  state.ospedaleFilter = null;
  state.sezioneFilter = null;
  state.sottosezioneFilter = null;
  state.shownFilter = null;
  render();
});

els.tabPast.addEventListener("click", () => {
  state.activeTab = "past";
  state.sortKey = "scheduledDate";
  state.sortDir = "desc";
  state.outcomeFilter = null;
  state.contactedFilter = null;
  state.ospedaleFilter = null;
  state.sezioneFilter = null;
  state.sottosezioneFilter = null;
  state.shownFilter = null;
  render();
});

els.stat2Card.addEventListener("click", () => {
  if (state.activeTab === "upcoming") toggleContactedFilter("da_contattare");
  else toggleOutcomeFilter("erogato");
});
els.stat3Card.addEventListener("click", () => {
  if (state.activeTab === "upcoming") toggleContactedFilter("contattati");
  else toggleOutcomeFilter("non_erogato");
});

els.searchInput.addEventListener("input", (e) => { state.search = e.target.value; render(); });
els.threshold.addEventListener("input", (e) => { state.threshold = Number(e.target.value); render(); });
els.resetBtn.addEventListener("click", resetFilters);

els.ospedaleFilter.addEventListener("change", (e) => {
  state.ospedaleFilter = e.target.value || null;
  state.sezioneFilter = null;
  state.sottosezioneFilter = null;
  render();
});
els.sezioneFilter.addEventListener("change", (e) => {
  state.sezioneFilter = e.target.value || null;
  state.sottosezioneFilter = null;
  render();
});
els.sottosezioneFilter.addEventListener("change", (e) => {
  state.sottosezioneFilter = e.target.value || null;
  render();
});
[els.shownFilter1, els.shownFilter2, els.shownFilter3].forEach((el) => {
  el.addEventListener("change", (e) => {
    state.shownFilter = e.target.value || null;
    render();
  });
});

// Quick-contact modal
els.modalContacted.addEventListener("click", markContacted);
els.modalClose.addEventListener("click", closeModal);
els.modalOverlay.addEventListener("click", (e) => { if (e.target === els.modalOverlay) closeModal(); });

// Detail modal
els.detailClose.addEventListener("click", closeDetail);
els.detailOverlay.addEventListener("click", (e) => { if (e.target === els.detailOverlay) closeDetail(); });
els.detailSave.addEventListener("click", saveDetail);
els.detailAiBtn.addEventListener("click", runAiSuggest);
els.outcomeErogato.addEventListener("click", () => setOutcome("erogato"));
els.outcomeNonErogato.addEventListener("click", () => setOutcome("non_erogato"));
els.detailOutcomeReason.addEventListener("change", (e) => {
  if (state.detailAppointment) state.detailAppointment.outcome_reason = e.target.value || null;
});

// Smart search
els.smartSend.addEventListener("click", runSmartSearch);
els.smartInput.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); runSmartSearch(); }
});
els.smartInput.addEventListener("input", () => {
  if (els.smartInput.value.trim() === "" && state.smartIds !== null) clearSmartSearch();
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") {
    if (!els.detailOverlay.hidden) closeDetail();
    else if (!els.modalOverlay.hidden) closeModal();
  }
});

// ---------- load ----------

async function load() {
  try {
    const res = await fetch("/db/appointments");
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    state.appointments = await res.json();
    render();
  } catch (err) {
    els.wrapper.hidden = true;
    els.stateMsg.hidden = false;
    els.stateMsg.classList.add("app__state--error");
    els.stateMsg.textContent = `Impossibile caricare gli appuntamenti: ${err.message}`;
  }
}

// ---------- change password modal ----------

(function () {
  const overlay  = document.getElementById('pwd-overlay');
  const trigger  = document.getElementById('change-pwd-trigger');
  const closeBtn = document.getElementById('pwd-close');
  const form     = document.getElementById('pwd-form');
  const oldInput = document.getElementById('pwd-old');
  const newInput = document.getElementById('pwd-new');
  const cfmInput = document.getElementById('pwd-confirm');
  const errEl    = document.getElementById('pwd-error');
  const okEl     = document.getElementById('pwd-success');
  const submitBtn = document.getElementById('pwd-submit');

  function openModal() {
    form.reset();
    errEl.hidden = true;
    okEl.hidden = true;
    overlay.hidden = false;
    oldInput.focus();
  }

  function closeModal() {
    overlay.hidden = true;
  }

  trigger.addEventListener('click', openModal);
  closeBtn.addEventListener('click', closeModal);
  overlay.addEventListener('click', e => { if (e.target === overlay) closeModal(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !overlay.hidden) closeModal(); });

  form.addEventListener('submit', async e => {
    e.preventDefault();
    errEl.hidden = true;
    okEl.hidden = true;

    if (newInput.value !== cfmInput.value) {
      errEl.textContent = 'Le nuove password non coincidono';
      errEl.hidden = false;
      return;
    }
    if (newInput.value.length < 8) {
      errEl.textContent = 'La nuova password deve contenere almeno 8 caratteri';
      errEl.hidden = false;
      return;
    }

    submitBtn.disabled = true;
    submitBtn.textContent = 'Aggiornamento…';

    try {
      const res = await fetch('/change-password', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ old_password: oldInput.value, new_password: newInput.value }),
      });
      if (res.ok) {
        form.reset();
        okEl.hidden = false;
        setTimeout(closeModal, 1500);
      } else {
        const data = await res.json().catch(() => ({}));
        errEl.textContent = data.detail || 'Errore durante l\'aggiornamento';
        errEl.hidden = false;
      }
    } catch {
      errEl.textContent = 'Errore di rete';
      errEl.hidden = false;
    } finally {
      submitBtn.disabled = false;
      submitBtn.textContent = 'Aggiorna password';
    }
  });
})();

load();
