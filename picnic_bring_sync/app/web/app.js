"use strict";

// Alle URLs relativ, damit Ingress (/api/hassio_ingress/<token>/) funktioniert.
const api = async (path, options = {}) => {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
    body: options.body ? JSON.stringify(options.body) : undefined,
  });
  let data = {};
  try { data = await res.json(); } catch { /* leere oder keine JSON-Antwort */ }
  if (!res.ok) throw new Error(data.error || `Fehler ${res.status}`);
  return data;
};

const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const ICON_PIN = '<svg class="pin" viewBox="0 0 24 24"><title>Gespeicherte Zuordnung</title><path d="M16 12V4h1V2H7v2h1v8l-2 2v2h5.2v6h1.6v-6H18v-2l-2-2z"/></svg>';
const ICON_OK = '<svg viewBox="0 0 24 24"><path d="M9 16.17 4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/></svg>';
const ICON_WARN = '<svg viewBox="0 0 24 24"><path d="M11 15h2v2h-2zm0-8h2v6h-2zm1-5C6.47 2 2 6.5 2 12a10 10 0 1 0 10-10z"/></svg>';
const ICON_ERR = '<svg viewBox="0 0 24 24"><path d="M19 6.41 17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>';

const STATUS_TEXT = {
  done: "übertragen",
  not_found: "nicht gefunden",
  partial: "teilweise",
  not_checked: "nicht abgehakt",
  error: "Fehler",
};

const state = {
  items: [],
  deselected: new Set(), // abgewählte UIDs (nur für diese Sitzung)
  quantities: new Map(), // geänderte Mengen pro UID
  lastResults: new Map(), // Ergebnis des letzten Syncs pro UID
  config: null,
  maxQuantity: 10,
  picnicAvailable: true,
};

/* ---------- Hilfen ---------- */
let toastTimer;
// Die Live-Region bleibt im DOM (nur unsichtbar), damit Screenreader neue Meldungen ansagen.
function toast(msg) {
  const el = $("#toast");
  el.textContent = msg;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    el.classList.remove("show");
    el.textContent = "";
  }, 2500);
}

function fmtDate(iso) {
  if (!iso) return "";
  return new Date(iso).toLocaleString("de-DE", { dateStyle: "medium", timeStyle: "short" });
}

/* ---------- Tabs ---------- */
document.querySelectorAll(".tab").forEach((btn) => {
  btn.addEventListener("click", () => showTab(btn.dataset.tab));
});
function showTab(name) {
  document.querySelectorAll(".tab").forEach((b) => {
    const active = b.dataset.tab === name;
    b.classList.toggle("active", active);
    b.setAttribute("aria-selected", String(active));
  });
  document.querySelectorAll(".panel").forEach((p) => { p.hidden = p.id !== `tab-${name}`; });
  if (name === "mappings") loadMappings();
  if (name === "history") loadHistory();
}

/* ---------- Einkaufsliste ---------- */
let loadSeq = 0;
async function loadItems() {
  const seq = ++loadSeq;
  $("#loading").hidden = false;
  $("#empty").hidden = true;
  $("#list-error").hidden = true;
  try {
    const data = await api("api/items");
    if (seq !== loadSeq) return; // eine neuere Anfrage läuft bereits
    state.config = data.config;
    state.maxQuantity = data.config.max_quantity;
    const c = data.config;
    $("#route").textContent = `Bring: ${c.bring_name || c.bring_entity} → ${c.picnic_name || c.picnic_entity}`;
    if (data.error) {
      showConfigError(data.error, data.todo_lists || []);
      state.items = [];
      state.picnicAvailable = true;
    } else {
      state.items = data.items;
      state.picnicAvailable = data.picnic_available !== false;
    }
  } catch (err) {
    if (seq !== loadSeq) return;
    state.items = [];
    const box = $("#list-error");
    box.textContent = `Liste konnte nicht geladen werden: ${err.message}`;
    box.hidden = false;
  }
  // Mengen für Artikel, die es nicht mehr gibt, vergessen
  const uids = new Set(state.items.map((i) => i.uid));
  for (const uid of [...state.quantities.keys()]) if (!uids.has(uid)) state.quantities.delete(uid);
  $("#loading").hidden = true;
  $("#picnic-warning").hidden = state.picnicAvailable;
  renderItems();
}

$("#picnic-reload").addEventListener("click", async (e) => {
  const btn = e.currentTarget;
  btn.disabled = true;
  btn.textContent = "Wird neu geladen …";
  try {
    const res = await api("api/picnic/reload", { method: "POST" });
    toast(res.picnic_available ? "Picnic ist wieder verbunden" : "Picnic ist weiterhin nicht erreichbar – bitte später erneut versuchen");
  } catch (err) {
    toast(`Neu laden fehlgeschlagen: ${err.message}`);
  }
  btn.disabled = false;
  btn.textContent = "Picnic-Verbindung neu laden";
  await loadItems();
});

function showConfigError(message, lists) {
  const box = $("#list-error");
  const options = lists.map((l) => `<li><code>${esc(l.entity_id)}</code> – ${esc(l.name)}</li>`).join("");
  box.innerHTML = `<b>Konfiguration prüfen:</b> ${esc(message)}
    <br>Trage die richtigen Entitäten im Reiter „Konfiguration“ der App ein und starte sie neu.
    ${options ? `<br><br>Vorhandene To-do-Listen:<ul>${options}</ul>` : ""}`;
  box.hidden = false;
}

function renderItems() {
  const list = $("#items");
  list.innerHTML = "";
  for (const item of state.items) {
    const on = !state.deselected.has(item.uid);
    const qty = state.quantities.get(item.uid) ?? item.quantity;
    const last = state.lastResults.get(item.uid);
    let badge = "";
    if (last && last.status !== "done") {
      const cls = last.status === "not_found" || last.status === "error" ? "err" : "warn";
      badge = `<span class="badge ${cls}" title="${esc(last.message)}">Letzter Sync: ${esc(STATUS_TEXT[last.status])}</span>`;
    }
    const li = document.createElement("li");
    li.className = `item${on ? "" : " off"}`;
    li.dataset.uid = item.uid;
    li.innerHTML = `
      <input type="checkbox" class="sel" ${on ? "checked" : ""} aria-label="${esc(item.summary)} übertragen">
      <div>
        <div class="name">${esc(item.summary)}</div>
        ${item.description ? `<div class="desc">${esc(item.description)}</div>` : ""}
        ${badge}
      </div>
      <div class="qty">
        <button type="button" class="minus" aria-label="Weniger ${esc(item.summary)}">−</button>
        <input type="number" min="1" max="${esc(state.maxQuantity)}" value="${esc(qty)}" aria-label="Menge für ${esc(item.summary)}">
        <button type="button" class="plus" aria-label="Mehr ${esc(item.summary)}">+</button>
      </div>
      <div class="search">
        <input type="text" maxlength="200" value="${esc(item.search)}" placeholder="${esc(item.summary)}" aria-label="Suchbegriff bei Picnic für ${esc(item.summary)}">
        ${item.mapped ? ICON_PIN : ""}
      </div>`;
    list.appendChild(li);
  }
  $("#empty").hidden = state.items.length > 0 || !$("#list-error").hidden;
  updateSelection();
}

function updateSelection() {
  const total = state.items.length;
  const selected = state.items.filter((i) => !state.deselected.has(i.uid)).length;
  const all = $("#select-all");
  all.checked = total > 0 && selected === total;
  all.indeterminate = selected > 0 && selected < total;
  all.disabled = total === 0;
  $("#selection-info").textContent = total ? `${selected} von ${total} ausgewählt` : "";
  const btn = $("#sync-btn");
  btn.disabled = selected === 0 || !state.picnicAvailable;
  btn.textContent = selected === 1 ? "1 Artikel an Picnic senden" : `${selected} Artikel an Picnic senden`;
}

function clampQty(v) {
  const n = parseInt(v, 10);
  if (Number.isNaN(n) || n < 1) return 1;
  return Math.min(n, state.maxQuantity);
}

$("#items").addEventListener("click", (e) => {
  const li = e.target.closest(".item");
  if (!li) return;
  const uid = li.dataset.uid;
  if (e.target.matches(".minus, .plus")) {
    const input = li.querySelector(".qty input");
    const value = clampQty(input.value) + (e.target.matches(".plus") ? 1 : -1);
    input.value = clampQty(value);
    state.quantities.set(uid, clampQty(value));
  }
});

$("#items").addEventListener("change", async (e) => {
  const li = e.target.closest(".item");
  if (!li) return;
  const uid = li.dataset.uid;
  const item = state.items.find((i) => i.uid === uid);
  if (e.target.matches(".sel")) {
    if (e.target.checked) state.deselected.delete(uid); else state.deselected.add(uid);
    li.classList.toggle("off", !e.target.checked);
    updateSelection();
  } else if (e.target.matches(".qty input")) {
    e.target.value = clampQty(e.target.value);
    state.quantities.set(uid, clampQty(e.target.value));
  } else if (e.target.matches(".search input")) {
    await saveSearch(item, e.target, li);
  }
});

async function saveSearch(item, input, li) {
  let value = input.value.trim();
  if (!value) value = item.summary;
  input.value = value;
  const isMapping = value.toLowerCase() !== item.summary.toLowerCase();
  if (value === item.search && isMapping === item.mapped) return;
  try {
    await api("api/mappings", { method: "POST", body: { bring: item.summary, search: value } });
    item.search = value;
    item.mapped = isMapping;
    const wrap = li.querySelector(".search");
    wrap.querySelector(".pin")?.remove();
    if (isMapping) wrap.insertAdjacentHTML("beforeend", ICON_PIN);
    wrap.classList.add("saved");
    setTimeout(() => wrap.classList.remove("saved"), 1200);
    toast(isMapping ? `Zuordnung gespeichert: ${item.summary} → ${value}` : `Zuordnung für „${item.summary}“ entfernt`);
  } catch (err) {
    toast(`Speichern fehlgeschlagen: ${err.message}`);
  }
}

$("#select-all").addEventListener("change", (e) => {
  if (e.target.checked) state.deselected.clear();
  else state.items.forEach((i) => state.deselected.add(i.uid));
  renderItems();
});
$("#reload").addEventListener("click", loadItems);

/* ---------- Sync ---------- */
$("#sync-btn").addEventListener("click", async () => {
  // Offene Eingaben (Suchbegriff) zuerst übernehmen
  if (document.activeElement?.matches(".search input")) document.activeElement.blur();
  const items = state.items
    .filter((i) => !state.deselected.has(i.uid))
    .map((i) => ({
      uid: i.uid,
      summary: i.summary,
      search: document.querySelector(`.item[data-uid="${CSS.escape(i.uid)}"] .search input`)?.value.trim() || i.search,
      quantity: state.quantities.get(i.uid) ?? i.quantity,
    }));
  if (!items.length) return;
  openProgress(items.length);
  try {
    await api("api/sync", { method: "POST", body: { items } });
  } catch (err) {
    showResult({ results: [], summary: { total: 0, done: 0 }, error: err.message });
    return;
  }
  startPolling();
});

let polling = false;

function setProgress(done, total) {
  const pct = total ? Math.round((done / total) * 100) : 0;
  $("#bar-fill").style.width = `${pct}%`;
  const bar = $("#bar");
  bar.setAttribute("aria-valuenow", String(pct));
  $("#progress-count").textContent = `${done} von ${total}`;
}

function openProgress(total) {
  document.body.setAttribute("aria-busy", "true");
  $("#overlay").hidden = false;
  $("#progress-view").hidden = false;
  $("#result-view").hidden = true;
  $("#progress-text").textContent = "Starte …";
  setProgress(0, total);
  $("#dlg-title").focus();
}

function startPolling() {
  if (polling) return;
  polling = true;
  poll();
}

async function poll() {
  let status;
  try {
    status = await api("api/sync");
  } catch (err) {
    $("#progress-text").textContent = `Verbindung unterbrochen, versuche erneut … (${err.message})`;
    setTimeout(poll, 1500);
    return;
  }
  setProgress(status.done, status.total);
  if (status.current) $("#progress-text").textContent = `„${status.current}“ wird in den Warenkorb gelegt …`;
  if (status.running) {
    setTimeout(poll, 400);
  } else {
    polling = false;
    setProgress(status.total, status.total);
    setTimeout(() => showResult(status), 350);
  }
}

function showResult(status) {
  state.lastResults = new Map((status.results || []).map((r) => [r.uid, r]));
  const s = status.summary || {};
  const total = s.total || 0;
  const done = s.done || 0;
  const problems = (status.results || []).filter((r) => r.status !== "done");
  const icon = $("#result-icon");
  let kind = "ok";
  if (status.error && done === 0) kind = "err";
  else if (problems.length || status.error) kind = done === 0 ? "err" : "warn";
  icon.className = `result-icon ${kind}`;
  icon.innerHTML = { ok: ICON_OK, warn: ICON_WARN, err: ICON_ERR }[kind];

  if (kind === "ok") {
    $("#result-title").textContent = "Alles im Warenkorb";
    $("#result-text").textContent = `${done} ${done === 1 ? "Artikel liegt" : "Artikel liegen"} jetzt bei Picnic und ${done === 1 ? "ist" : "sind"} in Bring abgehakt.`;
  } else if (kind === "warn") {
    $("#result-title").textContent = `${done} von ${total} übertragen`;
    $("#result-text").textContent = "Diese Artikel bleiben auf der Bring-Liste:";
  } else {
    $("#result-title").textContent = "Nichts übertragen";
    $("#result-text").textContent = status.error || "Kein Artikel konnte in den Warenkorb gelegt werden.";
  }

  $("#result-problems").innerHTML = problems.map((r) => `
    <li>
      <b>${esc(r.summary)} <span class="st-${esc(r.status)}">· ${esc(STATUS_TEXT[r.status])}</span></b>
      ${esc(r.message)}
      ${r.status === "not_found" ? `<br><button type="button" data-fix="${esc(r.uid)}">Suchbegriff anpassen</button>` : ""}
    </li>`).join("");
  if (status.error && kind !== "err") {
    $("#result-problems").insertAdjacentHTML("beforeend", `<li><b>Abbruch</b>${esc(status.error)}</li>`);
  }

  $("#progress-view").hidden = true;
  $("#result-view").hidden = false;
  $("#overlay").hidden = false;
  document.body.removeAttribute("aria-busy");
  $("#result-close").focus();
}

$("#result-problems").addEventListener("click", async (e) => {
  const uid = e.target.dataset.fix;
  if (!uid) return;
  await closeResult();
  const input = document.querySelector(`.item[data-uid="${CSS.escape(uid)}"] .search input`);
  if (input) {
    input.scrollIntoView({ block: "center", behavior: "smooth" });
    input.focus();
    input.select();
  }
});

async function closeResult() {
  $("#overlay").hidden = true;
  $("#sync-btn").focus();
  showTab("list");
  await loadItems();
}
$("#result-close").addEventListener("click", closeResult);

/* ---------- Zuordnungen ---------- */
async function loadMappings() {
  try {
    const { mappings } = await api("api/mappings");
    renderMappings(mappings);
  } catch (err) {
    toast(`Zuordnungen konnten nicht geladen werden: ${err.message}`);
  }
}

function renderMappings(mappings) {
  $("#mappings").innerHTML = mappings.map((m) => `
    <li class="row">
      <div class="grow"><b>${esc(m.bring)}</b> <span class="to">→</span> ${esc(m.search)}</div>
      <button class="del" data-bring="${esc(m.bring)}">Löschen</button>
    </li>`).join("");
  $("#mappings-empty").hidden = mappings.length > 0;
}

$("#mappings").addEventListener("click", async (e) => {
  const bring = e.target.dataset.bring;
  if (!bring) return;
  try {
    const { mappings } = await api(`api/mappings?bring=${encodeURIComponent(bring)}`, { method: "DELETE" });
    renderMappings(mappings);
    syncItemMapping(bring, null);
    toast(`Zuordnung für „${bring}“ gelöscht`);
  } catch (err) {
    toast(`Löschen fehlgeschlagen: ${err.message}`);
  }
});

$("#mapping-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const bring = $("#map-bring").value.trim();
  const search = $("#map-search").value.trim();
  if (!bring || !search) return;
  try {
    const { mappings } = await api("api/mappings", { method: "POST", body: { bring, search } });
    renderMappings(mappings);
    syncItemMapping(bring, search);
    $("#map-bring").value = "";
    $("#map-search").value = "";
    $("#map-bring").focus();
    toast("Zuordnung gespeichert");
  } catch (err) {
    toast(`Speichern fehlgeschlagen: ${err.message}`);
  }
});

// Liste im Hintergrund aktuell halten, wenn Zuordnungen im anderen Reiter geändert werden
function syncItemMapping(bring, search) {
  const key = bring.trim().toLowerCase();
  for (const item of state.items) {
    if (item.summary.trim().toLowerCase() === key) {
      item.search = search || item.summary;
      item.mapped = Boolean(search) && search.toLowerCase() !== key;
    }
  }
  renderItems();
}

/* ---------- Verlauf ---------- */
async function loadHistory() {
  try {
    const { history } = await api("api/history");
    $("#history").innerHTML = history.map((h) => {
      const s = h.summary || {};
      let dot = "ok";
      if (h.error || s.done === 0) dot = "err";
      else if (s.done < s.total) dot = "warn";
      const rows = (h.results || []).map((r) => `
        <li><span class="st-${esc(r.status)}">${r.status === "done" ? "✓" : "✗"}</span>
          ${esc(r.summary)}${r.quantity > 1 ? ` ×${esc(r.quantity)}` : ""}
          ${r.search.toLowerCase() !== r.summary.toLowerCase() ? `<span class="muted"> (Suche: ${esc(r.search)})</span>` : ""}
          ${r.status !== "done" ? `<span class="muted"> – ${esc(r.message)}</span>` : ""}
        </li>`).join("");
      return `
        <li class="hist"><details>
          <summary>
            <span class="dot ${dot}"></span>
            <span class="grow">${esc(fmtDate(h.started))}</span>
            <span class="muted">${esc(s.done ?? 0)} von ${esc(s.total ?? 0)} übertragen</span>
          </summary>
          <ul>${rows}${h.error ? `<li class="st-error">Abbruch: ${esc(h.error)}</li>` : ""}</ul>
        </details></li>`;
    }).join("");
    $("#history-empty").hidden = history.length > 0;
  } catch (err) {
    toast(`Verlauf konnte nicht geladen werden: ${err.message}`);
  }
}

/* ---------- Start ---------- */
(async function init() {
  // Läuft noch ein Sync (z. B. Seite neu geladen)? Dann Fortschritt anzeigen.
  try {
    const status = await api("api/sync");
    if (status.running) {
      openProgress(status.total);
      startPolling();
    } else if (status.results?.length) {
      state.lastResults = new Map(status.results.map((r) => [r.uid, r]));
    }
  } catch { /* Status nicht abrufbar: Liste trotzdem laden */ }
  await loadItems();
})();
