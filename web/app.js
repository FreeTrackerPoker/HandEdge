/* Interface du tracker : filtres globaux, dashboard (indicateurs, courbe, détail, derniers tournois). */
(function () {
  "use strict";
  const $ = (s) => document.querySelector(s);
  const A = window.Agg;
  const IS_MAC = /Mac/.test(navigator.platform || navigator.userAgent);
  if (!IS_MAC) document.documentElement.classList.add("not-mac");   // ex. replayer plein écran : un peu plus de marge (police plus haute)
  const CMD = IS_MAC ? "Cmd" : "Ctrl";            // raccourcis : Cmd sur Mac, Ctrl sous Windows
  const NARROW = matchMedia("(max-width: 1500px)");   // écran de portable : intitulés de filtres courts

  // ---------------- formats ----------------
  const eurFmt = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR" });
  const eurFmt0 = new Intl.NumberFormat("fr-FR", { style: "currency", currency: "EUR", maximumFractionDigits: 0 });
  const numFmt = new Intl.NumberFormat("fr-FR");
  const eur = (x) => eurFmt.format(x);
  const seur = (x) => (x > 0 ? "+" : x < 0 ? "−" : "") + eurFmt.format(Math.abs(x));
  const pct = (x, d = 1) => (x === null || x === undefined ? "—" : (x * 100).toFixed(d).replace(".", ",") + " %");
  const spct = (x) => (x === null ? "—" : (x > 0 ? "+" : x < 0 ? "−" : "") + pct(Math.abs(x)));
  const sbb = (x) => (x > 0 ? "+" : x < 0 ? "−" : "") + numFmt.format(Math.round(Math.abs(x))) + " BB";
  const cls = (x) => (x > 0 ? "up" : x < 0 ? "down" : "");
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
  const MONTHS_LONG = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
  const local = (t) => A.utc(t.start) || new Date(t.date + "T12:00:00");
  const dateTxt = (d) => `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
  const shortDate = (d) => (d.getFullYear() === new Date().getFullYear() ? `${d.getDate()} ${MONTHS[d.getMonth()]}` : dateTxt(d));
  const timeTxt = (d) => `${String(d.getHours()).padStart(2, "0")}h${String(d.getMinutes()).padStart(2, "0")}`;
  const buyinTxt = (b) => (b ? eur(b).replace(",00", "") : "Gratuit");
  /* Montant dans la devise de la partie : euros, dollars… ou jetons sans valeur (freeroll en points, argent fictif) */
  const curFmts = {};
  const money = (x, cur) => {
    if (cur === undefined || cur === "EUR") return eur(x);
    if (!cur) return `${numFmt.format(x)} <span class="dim">(fictif)</span>`;
    curFmts[cur] = curFmts[cur] || new Intl.NumberFormat("fr-FR", { style: "currency", currency: cur });
    return curFmts[cur].format(x);
  };
  const buyinOf = (t) => (t.buyin ? money(t.buyin, t.currency).replace(",00", "") : "Gratuit");
  const ROOM_LABELS = { winamax: "Winamax", pokerstars: "PokerStars" };
  const ROOM_SHORT = { winamax: "WM", pokerstars: "PS" };
  const roomLabel = (r) => ROOM_LABELS[r] || r;
  const multiRoom = () => state.data && new Set(state.data.tournaments.map((t) => t.room)).size > 1;
  const kindShort = { sng: "SnG", mtt: "MTT", cash: "Cash" };
  /* types et vitesses de tournoi tels que les salles les écrivent -> français ("" = rien à afficher) */
  const TYPE_FR = { knockout: "KO", sitngo: "", normal: "", madtilt: "Expresso", flight: "flight", doubleornothing: "Double or Nothing" };
  const SPEED_FR = { normal: "vitesse normale", semiturbo: "semi-turbo", turbo: "turbo", hyper: "hyper-turbo", "super-turbo": "super-turbo", nitro: "nitro" };

  // ---------------- état ----------------
  const saved = JSON.parse(localStorage.getItem("tracker.filters") || "{}");
  const state = {
    data: null,
    f: Object.assign({ period: "all", room: "", kind: "", name: "", buyin: "", from: "", to: "" }, saved),
    curve: localStorage.getItem("tracker.curve") || "eur",
    group: localStorage.getItem("tracker.group") || "name",
    sort: { key: "count", asc: false },
    view: ((v) => (!v || v === "replayer" || v === "sources" ? "dashboard" : v))(localStorage.getItem("tracker.view")),   // Sources : pas au lancement
    current: "dashboard",
    detail: null,
    tdCurve: localStorage.getItem("tracker.tdcurve") || "bb",
    tdOrder: localStorage.getItem("tracker.tdorder") || "asc",        // fiche tournoi : mains de la plus ancienne (asc) ou la plus récente d'abord
    cal: localStorage.getItem("tracker.cal") || "last",
    tl: { sort: { key: "date", asc: false }, search: "", limit: 150 },
    ss: { sort: { key: "date", asc: false }, limit: 60, open: null },
    cg: { sort: { key: "date", asc: false }, limit: 100, curve: localStorage.getItem("tracker.cgcurve") || "eur" },
  };
  // filtres passés dans l'adresse (#kind=mtt&period=365&curve=bb) : pratique pour garder une vue en favori
  for (const [k, v] of new URLSearchParams(location.hash.slice(1))) {
    if (k in state.f) state.f[k] = v;
    else if (k === "curve" || k === "group" || k === "view") state[k] = v;
  }
  if (state.view === "replayer") state.view = "hands";
  const save = () => {
    localStorage.setItem("tracker.filters", JSON.stringify(state.f));
    localStorage.setItem("tracker.curve", state.curve);
    localStorage.setItem("tracker.group", state.group);
  };

  // ---------------- filtres ----------------
  function setupFilters() {
    const seg = $("#f-period");
    seg.innerHTML = A.PERIODS.map(([v, l]) => `<button data-v="${v}">${l}</button>`).join("");
    seg.addEventListener("click", (e) => {
      const v = e.target.dataset.v;
      if (!v) return;
      state.f.period = v;
      update();
    });
    for (const id of ["room", "kind", "name", "buyin"]) {
      $("#f-" + id).addEventListener("change", (e) => {
        state.f[id] = e.target.value;
        if (id === "room" || id === "kind") { state.f.name = ""; state.f.buyin = ""; }
        if (id === "name") state.f.buyin = "";
        update();
      });
    }
    for (const id of ["from", "to"]) $("#f-" + id).addEventListener("change", (e) => { state.f[id] = e.target.value; update(); });
    $("#f-reset").addEventListener("click", () => {
      state.f = { period: "all", room: "", kind: "", name: "", buyin: "", from: "", to: "" };
      update();
    });
    NARROW.addEventListener("change", () => { if (state.data) update(); });   // fenêtre redimensionnée
    $("#curve-mode").addEventListener("click", (e) => { if (e.target.dataset.v) { state.curve = e.target.dataset.v; update(); } });
    $("#group-mode").addEventListener("click", (e) => {
      if (e.target.dataset.v) { state.group = e.target.dataset.v; state.sort = { key: "count", asc: false }; update(); }
    });
  }

  function options(sel, list, value, allLabel) {
    sel.innerHTML = `<option value="">${allLabel}</option>` +
      list.map(([v, l]) => `<option value="${esc(v)}"${String(v) === String(value) ? " selected" : ""}>${esc(l)}</option>`).join("");
    sel.classList.toggle("set", value !== "" && value !== undefined);
  }

  function renderFilters() {
    const ts = state.data.tournaments, f = state.f;
    for (const b of $("#f-period").children) b.classList.toggle("on", b.dataset.v === f.period);
    $("#f-dates").hidden = f.period !== "custom";
    $("#f-from").value = f.from; $("#f-to").value = f.to;
    $("#f-from").classList.toggle("set", !!f.from); $("#f-to").classList.toggle("set", !!f.to);
    const count = (list, key) => { const m = new Map(); list.forEach((t) => m.set(key(t), (m.get(key(t)) || 0) + 1)); return m; };
    const roomsHere = [...count(ts, (t) => t.room || "winamax")];
    options($("#f-room"), roomsHere.map(([r, c]) => [r, `${roomLabel(r)}  (${c})`]), f.room, NARROW.matches ? "Salles" : "Toutes les salles");
    $("#f-room").hidden = roomsHere.length < 2 && !f.room;
    const byRoom = ts.filter((t) => !f.room || t.room === f.room);
    const tourn = state.current === "tournaments";                    // page Tournois : sans le cash game
    const kinds = ["sng", "mtt", "cash"].filter((k) => byRoom.some((t) => t.kind === k) && !(tourn && k === "cash"));
    const kindHere = state.current === "cash" ? "cash" : tourn && f.kind === "cash" ? "" : f.kind;   // page Cash game : type forcément cash
    options($("#f-kind"), kinds.map((k) => [k, A.KINDS[k]]), kindHere, NARROW.matches ? "Types" : "Tous les types");
    const byKind = byRoom.filter((t) => (!kindHere || t.kind === kindHere) && !(tourn && t.kind === "cash"));
    const names = [...count(byKind, (t) => t.name)].sort((a, b) => b[1] - a[1]);
    options($("#f-name"), names.map(([n, c]) => [n, `${n}  (${c})`]), f.name, NARROW.matches ? "Formats" : "Tous les formats");
    const byName = byKind.filter((t) => !f.name || t.name === f.name);
    const buyins = [...count(byName.filter((t) => t.kind !== "cash"), (t) => t.buyin)].sort((a, b) => a[0] - b[0]);
    options($("#f-buyin"), buyins.map(([b, c]) => [b, `${buyinTxt(b)}  (${c})`]), f.buyin, NARROW.matches ? "Buy-ins" : "Tous les buy-ins");
    $("#f-buyin").hidden = kindHere === "cash";
    $("#f-kind").hidden = state.current === "cash";
    $("#f-reset").hidden = f.period === "all" && !f.room && !f.kind && !f.name && f.buyin === "";
  }

  // ---------------- dashboard ----------------
  /* sous le profit : « dont cash … » si on mélange tournois et cash, sinon le nombre de jours joués */
  function profitHint(s, days) {
    return s.cash && s.n ? `dont cash ${seur(s.cashProfit)}` : `${numFmt.format(days)} jours joués`;
  }
  function renderKpis(s, list) {
    const days = new Set(list.map((t) => A.ymd(local(t)))).size;
    const tiles = [
      { lbl: "Profit", val: `<span class="${cls(s.profit)}">${seur(s.profit)}</span>`, hint: profitHint(s, days), main: true },
      { lbl: "ROI", val: `<span class="${cls(s.roi)}">${spct(s.roi)}</span>`, hint: s.n ? `buy-in moyen ${eur(s.avgBuyin)}` : "—" },
      { lbl: "Tournois", val: numFmt.format(s.n) + (s.cash ? `<span class="muted" style="font-size:14px"> + ${s.cash} cash</span>` : ""), hint: `${numFmt.format(s.hands)} mains` + (s.reentries ? ` · ${s.reentries} ré-entrée${s.reentries > 1 ? "s" : ""}` : "") },
      { lbl: "ITM", val: pct(s.itmRate), hint: "&nbsp;" },
      { lbl: "Profit / tournoi", val: s.n ? `<span class="${cls(s.avgProfit)}">${seur(s.avgProfit)}</span>` : "—", hint: s.bb100 !== null ? `${s.bb100 >= 0 ? "+" : "−"}${Math.abs(s.bb100).toFixed(1).replace(".", ",")} BB/100 mains` : "—" },
    ];
    $("#kpis").innerHTML = tiles.map((t) => `<div class="kpi${t.main ? " main" : ""}"><div class="lbl">${t.lbl}</div><div class="val">${t.val}</div><div class="hint">${t.hint}</div></div>`).join("");
  }

  function dateTicks(pts, n, toDate) {
    const out = [];
    const first = pts[0].x, last = pts[pts.length - 1].x;
    for (let k = 0; k < n; k++) {
      const target = first + ((last - first) * (k + 0.5)) / n;
      const p = pts.reduce((a, b) => (Math.abs(b.x - target) < Math.abs(a.x - target) ? b : a));
      if (!p.t && p.t !== 0) continue;
      const d = toDate(p);
      const label = `${MONTHS[d.getMonth()]} ${String(d.getFullYear()).slice(2)}`;
      if (!out.length || out[out.length - 1].label !== label) out.push({ x: p.x, label });
    }
    return out;
  }

  function renderCurve(list) {
    for (const b of $("#curve-mode").children) b.classList.toggle("on", b.dataset.v === state.curve);
    const host = $("#curve");
    if (state.curve === "eur" || state.curve === "eurk") {
      const rk = state.curve === "eurk";
      const pts = A.profitCurve(list, rk);
      $("#curve-title").textContent = rk ? "Profit cumulé, avec et sans rake" : "Profit cumulé";
      if (rk) {
        const last = pts[pts.length - 1];
        $("#curve-sub").innerHTML = `${numFmt.format(list.length)} parties · <span class="legend"><span><i></i>réel ${seur(last.y)}</span>` +
          `<span><i class="rk"></i>sans rake ${seur(last.y2)}</span><span>rake payé ${seur(last.y - last.y2)}</span></span>`;
      } else {
        $("#curve-sub").textContent = `${numFmt.format(list.length)} parties dans l'ordre chronologique · clique sur la courbe pour ouvrir un tournoi`;
      }
      Charts.lineChart(host, pts, {
        fill: true,
        y2: rk,
        y2Class: "rk",
        fmtY: (v) => eurFmt0.format(v),
        onClick: (p) => p.t && openTournament(p.t.id),
        xTicks: (p, n) => dateTicks(p, n, (q) => local(q.t)),
        tooltip: (p) => {
          if (!p.t) return `<div class="t">Départ</div>`;
          const t = p.t, d = local(t), pr = A.profitOf(t);
          const res = t.kind === "cash" ? `${t.hands} mains` : t.place ? `${t.place}e / ${t.players}${fieldTxt(t) ? ` (${fieldTxt(t)})` : ""}` : "";
          return `<div class="t">${esc(t.name)}</div>
            <div class="r">${dateTxt(d)} · ${timeTxt(d)}<span>#${p.x}</span></div>
            ${t.kind !== "cash" ? `<div class="r">Buy-in<b>${buyinOf(t)}</b></div>` : ""}
            ${res ? `<div class="r">Résultat<b>${res}</b></div>` : ""}
            <div class="r">Partie<b class="${A.offMoney(t) ? "" : cls(pr)}">${A.offMoney(t) ? "—" : seur(pr)}</b></div>
            <div class="r">Cumul<b class="${cls(p.y)}">${seur(p.y)}</b></div>` +
            (p.y2 !== undefined ? `<div class="r">Sans rake<b style="color:#fbbf24">${seur(p.y2)}</b></div>` : "");
        },
      });
    } else {
      const byId = state.data.tournaments;
      const evReady = state.ev && state.ev.ready && state.ev.version === state.data.version;
      const pts = A.bbCurve(state.data.series, list.map((t) => t.id), undefined, evReady ? state.ev.adj : null);
      $("#curve-title").textContent = "Gains en big blinds";
      $("#curve-sub").innerHTML = `${numFmt.format(pts.hands || 0)} mains · <span class="legend"><span><i></i>réel ${bbTxt(pts.total || 0)}</span>` +
        (evReady ? `<span><i class="ev"></i>all-in EV ${bbTxt(pts.total2 || 0)}</span><span>chance ${bbTxt((pts.total || 0) - (pts.total2 || 0))}</span>` : `<span class="dim">all-in EV : ${evWaitText()}</span>`) + "</span>";
      Charts.lineChart(host, pts, {
        fill: true,
        fmtY: (v) => numFmt.format(v),
        y2: evReady,
        xTicks: (p, n) => dateTicks(p, n, (q) => local(byId[q.t])),
        tooltip: (p) => {
          if (p.t === null) return `<div class="t">Départ</div>`;
          const t = byId[p.t], d = local(t);
          return `<div class="t">Main n° ${numFmt.format(p.x)}</div>
            <div class="r">${esc(t.name)}<span></span></div>
            <div class="r">${dateTxt(d)}<span></span></div>
            <div class="r">Cumul<b class="${cls(p.y)}">${sbb(p.y)}</b></div>` + (p.y2 !== undefined ? `<div class="r">All-in EV<b style="color:#c4b5fd">${sbb(p.y2)}</b></div>` : "");
        },
      });
    }
  }

  // ---------------- colonnes des tableaux : choix et ordre (bouton « Colonnes », gardé dans le navigateur) ----------------
  // Colonne : {k, t (titre), l (à gauche), lock (toujours affichée, en tête), opt (en plus : masquée au départ),
  //            v (valeur de tri), h (HTML de la cellule), c (classe de la cellule)}. Tableaux : COL_SETS[id du <table>].
  const COL_SETS = {};
  const COL_RENDER = {};      // tableau hors des pages de liste (fiche tournoi) : fonction qui le redessine
  const colCfg = (() => {
    let c = {};
    try { c = JSON.parse(localStorage.getItem("tracker.cols") || "{}") || {}; } catch { c = {}; }
    for (const id of Object.keys(c)) if (Array.isArray(c[id])) c[id] = { hide: c[id] };      // ancien format : colonnes masquées
    return c;
  })();
  const colShown = (id, c) => { const g = colCfg[id] || {}; return !!c.lock || ((g.hide || []).includes(c.k) ? false : (g.show || []).includes(c.k) ? true : !c.opt); };
  function colsOrdered(id) {
    const ord = (colCfg[id] || {}).order || [];
    const rank = (c, i) => (c.lock ? i - 1e6 : ord.includes(c.k) ? ord.indexOf(c.k) : 1e3 + i);     // nouvelles colonnes : à la fin
    return COL_SETS[id].map((c, i) => [c, rank(c, i)]).sort((a, b) => a[1] - b[1]).map((x) => x[0]);
  }
  const colsShown = (id) => colsOrdered(id).filter((c) => colShown(id, c));
  const colCells = (cols, x, ...more) => cols.map((c) => {
    const k = [c.l ? "l" : "", c.c ? c.c(x) : ""].filter(Boolean).join(" ");
    return `<td${k ? ` class="${k}"` : ""}>${c.h(x, ...more)}</td>`;
  }).join("");
  function openColMenu(btn) {
    const id = btn.dataset.table, old = $("#col-menu");
    if (old) { old.remove(); if (old.dataset.table === id) return; }
    const menu = document.createElement("div");
    menu.id = "col-menu"; menu.dataset.table = id;
    const fill = () => {
      menu.innerHTML = `<div class="col-menu-t">Coche pour afficher · glisse ou utilise les flèches pour l'ordre</div>` +
        colsOrdered(id).filter((c) => !c.lock).map((c) => `<div class="col-it" draggable="true" data-k="${c.k}"><span class="grip" title="Glisser">⠿</span>
          <label><input type="checkbox"${colShown(id, c) ? " checked" : ""}> ${c.t}</label>
          <span class="mv"><button data-d="-1" title="Monter">▲</button><button data-d="1" title="Descendre">▼</button></span></div>`).join("") +
        `<button class="col-reset">Revenir aux colonnes par défaut</button>`;
    };
    const commit = () => {
      const its = [...menu.querySelectorAll(".col-it")], on = new Set(its.filter((x) => x.querySelector("input").checked).map((x) => x.dataset.k));
      colCfg[id] = { order: its.map((x) => x.dataset.k),
        hide: COL_SETS[id].filter((c) => !c.opt && !c.lock && !on.has(c.k)).map((c) => c.k),
        show: COL_SETS[id].filter((c) => c.opt && on.has(c.k)).map((c) => c.k) };
      localStorage.setItem("tracker.cols", JSON.stringify(colCfg));
      (COL_RENDER[id] || update)();
    };
    fill();
    document.body.appendChild(menu);
    const r = btn.getBoundingClientRect();
    menu.style.top = `${Math.min(r.bottom + 6, window.innerHeight - menu.offsetHeight - 8)}px`;
    menu.style.left = `${Math.max(8, Math.min(r.left, window.innerWidth - menu.offsetWidth - 8))}px`;
    menu.addEventListener("change", commit);
    menu.addEventListener("click", (e) => {
      const b = e.target.closest("button");
      if (!b) return;
      if (b.classList.contains("col-reset")) {
        delete colCfg[id]; localStorage.setItem("tracker.cols", JSON.stringify(colCfg)); fill(); (COL_RENDER[id] || update)(); return;
      }
      const it = b.closest(".col-it"), sib = b.dataset.d === "-1" ? it.previousElementSibling : it.nextElementSibling;
      if (!sib || !sib.classList.contains("col-it")) return;
      if (b.dataset.d === "-1") sib.before(it); else sib.after(it);
      commit();
    });
    let drag = null;
    menu.addEventListener("dragstart", (e) => { drag = e.target.closest(".col-it"); if (!drag) return; drag.classList.add("drag"); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", drag.dataset.k); });
    menu.addEventListener("dragover", (e) => {
      const it = e.target.closest(".col-it");
      if (!drag || !it) return;
      e.preventDefault();
      if (it === drag) return;
      const rr = it.getBoundingClientRect();
      if (e.clientY < rr.top + rr.height / 2) it.before(drag); else it.after(drag);
    });
    menu.addEventListener("drop", (e) => e.preventDefault());
    menu.addEventListener("dragend", () => { if (!drag) return; drag.classList.remove("drag"); drag = null; commit(); });
  }
  document.querySelectorAll(".col-btn").forEach((b) => b.addEventListener("click", (e) => { e.stopPropagation(); openColMenu(b); }));
  document.addEventListener("click", (e) => { const m = $("#col-menu"); if (m && e.target.isConnected && !m.contains(e.target)) m.remove(); });   // isConnected : bouton remplacé par le menu lui-même (réinitialiser)
  window.addEventListener("scroll", (e) => { const m = $("#col-menu"); if (m && !m.contains(e.target)) m.remove(); }, true);

  const GROUPS = {
    name: { key: (t) => t.name, label: (k) => k, title: "Format" },
    buyin: { key: (t) => (t.kind === "cash" ? -1 : t.buyin), label: (k) => (k === -1 ? "Cash game" : buyinTxt(k)), title: "Buy-in", filter: "buyin" },
    kind: { key: (t) => t.kind, label: (k) => A.KINDS[k], title: "Type", filter: "kind" },
    year: { key: (t) => t.date.slice(0, 4), label: (k) => k, title: "Année", order: -1 },
    month: { key: (t) => t.date.slice(0, 7), label: (k) => `${MONTHS_LONG[Number(k.slice(5)) - 1]} ${k.slice(0, 4)}`, title: "Mois", order: -1 },
  };
  const bb100Txt = (x) => (x === null || x === undefined ? "—" : `<span class="${cls(x)}">${x >= 0 ? "+" : "−"}${Math.abs(x).toFixed(1).replace(".", ",")}</span>`);
  const COLS = [
    { k: "count", t: "Parties", v: (g) => g.n + g.cash, h: (g) => numFmt.format(g.n + g.cash) },
    { k: "buyin", t: "Buy-ins", v: (g) => g.buyin, h: (g) => (g.n ? eur(g.buyin) : "—") },
    { k: "prize", t: "Gains", v: (g) => g.prize, h: (g) => (g.n ? eur(g.prize) : "—") },
    { k: "bounty", t: "Bounties", v: (g) => g.bounty, h: (g) => (g.bounty ? eur(g.bounty) : "—") },
    { k: "profit", t: "Profit", v: (g) => g.profit, h: (g, maxAbs) => (maxAbs ? `<span class="bar" style="width:${Math.round((40 * Math.abs(g.profit)) / maxAbs)}px;background:var(--${g.profit >= 0 ? "up" : "down"})"></span>` : "") + `<span class="${cls(g.profit)}">${seur(g.profit)}</span>` },
    { k: "roi", t: "ROI", v: (g) => (g.roi === null ? -1e9 : g.roi), h: (g) => `<span class="${cls(g.roi)}">${spct(g.roi)}</span>` },
    { k: "itm", t: "ITM", v: (g) => g.itmRate ?? -1, h: (g) => pct(g.itmRate, 0) },
    { k: "place", t: "Place moy.", v: (g) => -(g.avgPlace ?? 1e9), h: (g) => (g.avgPlace ? g.avgPlace.toFixed(1).replace(".", ",") : "—") },
    // colonnes en plus, masquées au départ
    { k: "hands", t: "Mains", opt: 1, v: (g) => g.hands, h: (g) => numFmt.format(g.hands) },
    { k: "avgBuyin", t: "Buy-in moyen", opt: 1, v: (g) => g.avgBuyin ?? -1, h: (g) => (g.avgBuyin ? eur(g.avgBuyin) : "—") },
    { k: "avgProfit", t: "Profit / tournoi", opt: 1, v: (g) => g.avgProfit ?? -1e9, h: (g) => (g.avgProfit === null ? "—" : `<span class="${cls(g.avgProfit)}">${seur(g.avgProfit)}</span>`) },
    { k: "reentries", t: "Ré-entrées", opt: 1, v: (g) => g.reentries, h: (g) => (g.reentries ? numFmt.format(g.reentries) : "—") },
    { k: "netbb", t: "BB gagnées", opt: 1, v: (g) => g.netBB, h: (g) => `<span class="${cls(g.netBB)}">${bbTxt(g.netBB)}</span>` },
    { k: "bb100", t: "BB / 100 mains", opt: 1, v: (g) => g.bb100 ?? -1e9, h: (g) => bb100Txt(g.bb100) },
  ];
  COL_SETS.groups = COLS;

  function renderGroups(list, total) {
    for (const b of $("#group-mode").children) b.classList.toggle("on", b.dataset.v === state.group);
    const G = GROUPS[state.group];
    let rows = A.groupBy(list, G.key, G.label);
    const col = COLS.find((c) => c.k === state.sort.key) || COLS[0];
    if (G.order && state.sort.key === "count" && !state.sort.touched) rows.sort((a, b) => (a.key < b.key ? 1 : -1));
    else rows.sort((a, b) => (col.v(a) - col.v(b)) * (state.sort.asc ? 1 : -1));
    const maxAbs = Math.max(1e-9, ...rows.map((r) => Math.abs(r.profit)));
    const cols = colsShown("groups");
    const head = `<thead><tr><th>${G.title}</th>${cols.map((c) => `<th data-k="${c.k}" class="${state.sort.key === c.k && (state.sort.touched || !G.order) ? "sorted" + (state.sort.asc ? " asc" : "") : ""}">${c.t}</th>`).join("")}</tr></thead>`;
    const body = rows.map((r) => `<tr data-k="${esc(r.key)}"><td>${esc(r.label)}</td>${cols.map((c) => `<td>${c.h(r, maxAbs)}</td>`).join("")}</tr>`).join("");
    const foot = rows.length > 1 ? `<tfoot><tr><td>Total</td>${cols.map((c) => `<td>${c.h(total)}</td>`).join("")}</tr></tfoot>` : "";
    const tbl = $("#groups");
    tbl.innerHTML = head + `<tbody>${body}</tbody>` + foot;
    tbl.querySelectorAll("th[data-k]").forEach((th) => th.addEventListener("click", () => {
      const k = th.dataset.k;
      state.sort = { key: k, asc: state.sort.key === k && state.sort.touched ? !state.sort.asc : false, touched: true };
      renderGroups(list, total);
    }));
    tbl.querySelectorAll("tbody tr").forEach((tr) => tr.addEventListener("click", () => {
      const k = tr.dataset.k, row = rows.find((r) => String(r.key) === k);
      navigate(() => {
        if (state.group === "name") state.f.name = k;
        else if (state.group === "buyin") { if (k === "-1") state.f.kind = "cash"; else state.f.buyin = k; }
        else if (state.group === "kind") { state.f.kind = k; state.f.name = ""; state.f.buyin = ""; }
        else { state.f.period = "custom"; state.f.from = k.length === 4 ? `${k}-01-01` : `${k}-01`; state.f.to = k.length === 4 ? `${k}-12-31` : `${k}-31`; }
        update();
      });
      toast(`Filtré sur <b>${esc(row ? row.label : k)}</b>`, () => history.back());
    }));
  }

  function renderRecent(list) {
    const last = list.slice(-7).reverse();
    const unknown = list.filter(noSummary).length;
    $("#recent").innerHTML = last.map((t) => {
      const d = local(t), pr = A.profitOf(t);
      const res = t.kind === "cash" ? `${t.hands} mains` : t.place ? `${t.place}e / ${t.players}` : "";
      const badge = statusBadge(t);
      return `<div class="recent" data-id="${t.id}"><div class="ico ${t.kind}">${kindShort[t.kind]}</div>
        <div class="mid"><div class="nm"><span class="t">${esc(t.name)}</span>${badge}</div>
        <div class="meta">${shortDate(d)} · ${timeTxt(d)}${t.kind !== "cash" ? " · " + buyinOf(t) : ""}${res ? " · " + res : ""}</div></div>
        <div class="amt ${A.offMoney(t) ? "muted" : cls(pr)}">${A.offMoney(t) ? "—" : seur(pr)}</div></div>`;
    }).join("") || `<div class="muted">Aucune partie pour ces filtres.</div>`;
    const foreignN = list.filter(A.foreign).length;
    if (unknown) $("#recent").innerHTML += `<div class="note">${unknown} tournoi${unknown > 1 ? "s" : ""} sans résumé : résultat inconnu, ni buy-in ni gain comptés dans le profit, le ROI et l'ITM.</div>`;
    if (foreignN) $("#recent").innerHTML += `<div class="note">${foreignN} partie${foreignN > 1 ? "s" : ""} dans une autre devise que l'euro ou sans argent réel : affichée${foreignN > 1 ? "s" : ""} mais pas comptée${foreignN > 1 ? "s" : ""} dans les totaux en euros.</div>`;
    $("#recent").querySelectorAll("[data-id]").forEach((r) => r.addEventListener("click", () => openTournament(Number(r.dataset.id))));
  }

  function update() {
    save();
    remember();
    if (!state.data) return;           // données pas encore arrivées (ex. EV all-in prête avant elles) : load() affichera
    renderFilters();
    if (renderWelcome()) return;
    const list = A.filterTournaments(state.data.tournaments, state.f);
    if (state.current === "tournaments") return renderTournaments(tournamentsOnly());
    if (state.current === "sessions") return renderSessions(list);
    if (state.current === "cash") return renderCash();
    if (state.current === "calendar") return renderCalendar(list);
    if (state.current === "hands") return renderHands(list);
    if (state.current === "stats") return renderStats(list);
    if (VIEWS[state.current]) return VIEWS[state.current].render(list);
    if (state.current !== "dashboard") return;
    const s = A.summarize(list);
    renderKpis(s, list);
    renderCurve(list);
    renderGroups(list, s);
    renderRecent(list);
  }

  // ---------------- navigation ----------------
  const TITLES = { dashboard: "Dashboard", tournaments: "Tournois", cash: "Cash game", sessions: "Sessions", calendar: "Calendrier", hands: "Mains", stats: "Stats", tournament: "", sources: "Sources des mains" };
  /* Édition (standard, ou étendue par des modules optionnels : voir extensions.py). Un module (ex. extras/web/pushfold.js) ajoute ses pages avec
     Tracker.addView(nom, { title, render(list), standalone, onStart(hash) }) après avoir inséré son lien de menu
     (#nav a[data-view=nom]) et sa section (#view-nom) ; il trouve les outils de la page dans Tracker.ui.
     standalone : page sans filtres ni données (render() sans argument). */
  const ED = window.TrackerEdition || { edition: "standard", features: [], scripts: [] };
  const VIEWS = {};
  window.Tracker = Object.assign({}, ED, {
    has: (f) => ED.features.includes(f),
    addView(name, v) {
      VIEWS[name] = v;
      TITLES[name] = v.title;
      const a = document.querySelector(`#nav a[data-view="${name}"]`);
      if (a) bindNav(a);
    },
  });
  document.body.dataset.edition = ED.edition;
  /* scripts des modules : chargés après app.js ; la première page n'est ouverte qu'une fois tous lus */
  const extReady = Promise.all(ED.scripts.map((src) => new Promise((resolve) => {
    const s = document.createElement("script");
    s.src = src;
    s.onload = s.onerror = resolve;
    document.body.appendChild(s);
  })));
  const navOrder = () => [...document.querySelectorAll("#nav a[data-view]")].map((a) => a.dataset.view);
  function go(view, push) {
    if (!(view in TITLES)) view = "dashboard";                  // page d'un module absent (ex. lien d'une autre édition)
    const ext = VIEWS[view];
    if (view !== "tournament") state.view = view;
    state.current = view;
    localStorage.setItem("tracker.view", state.view);
    for (const a of document.querySelectorAll("#nav a[data-view]")) a.classList.toggle("active", a.dataset.view === state.view);
    for (const v of document.querySelectorAll(".view")) v.hidden = v.id !== "view-" + view;
    $("#filters").hidden = view === "tournament" || !!(ext && ext.standalone);
    $("#title-text").textContent = TITLES[view] || "";
    if (push !== false) window.scrollTo(0, 0);
    if (ext && ext.standalone) return ext.render();
    if (view !== "tournament") return update();
  }

  /* Historique façon navigateur : chaque page (vue, fiche tournoi, main rejouée) est une entrée, avec ses filtres
     et sa position de défilement. Retour = Échap, Cmd+←, bouton « précédent » de la souris ou la flèche du titre. */
  const hist = { idx: 0, titles: [], pending: false, applying: false, ready: false };
  history.scrollRestoration = "manual";                         // c'est nous qui restaurons le défilement
  try { hist.titles = JSON.parse(sessionStorage.getItem("tracker.hist") || "[]"); } catch (e) { hist.titles = []; }
  function routeNow() {
    const r = { view: state.current, nav: state.view, f: Object.assign({}, state.f) };
    if (state.current === "tournament" && state.detail) r.t = state.detail.t.id;
    if (drawerOpen()) r.rp = [state.rp.t, state.rp.n];
    return r;
  }
  const routeHash = (r) => (r.view === "tournament" ? `#t=${r.t}` : `#view=${r.view}`) + (r.rp ? `&rp=${r.rp[0]}.${r.rp[1]}` : "");
  const routeTitle = (r) => {
    const page = r.view === "tournament" ? ((state.data && state.data.tournaments[r.t]) || {}).name || "Tournoi" : TITLES[r.view] || "";
    return r.rp ? `${page} · main ${r.rp[1]}` : page;
  };
  function remember() {                       // met à jour l'entrée courante (filtres, défilement)
    if (!hist.ready || hist.pending || hist.applying || !state.data) return;
    const r = routeNow();
    r.idx = hist.idx; r.scroll = window.scrollY;
    history.replaceState(r, "", routeHash(r));
    hist.titles[hist.idx] = routeTitle(r);
    sessionStorage.setItem("tracker.hist", JSON.stringify(hist.titles));
  }
  /* navigate(fn) : fn change de page (et éventuellement de filtres) ; on garde l'ancienne page dans l'historique. */
  function navigate(fn, replace, keepDrawer) {
    if (hist.applying) return fn();
    remember();
    hist.pending = true;
    let out;
    try { if (!keepDrawer) closeDrawer(); out = fn(); } finally { hist.pending = false; }
    const r = routeNow();
    if (!replace) hist.idx++;
    r.idx = hist.idx; r.scroll = 0;
    history[replace ? "replaceState" : "pushState"](r, "", routeHash(r));
    hist.titles = hist.titles.slice(0, hist.idx);
    hist.titles[hist.idx] = routeTitle(r);
    sessionStorage.setItem("tracker.hist", JSON.stringify(hist.titles));
    renderBack();
    return out;
  }
  const navTo = (view) => {
    if (view === state.current && !drawerOpen()) { window.scrollTo({ top: 0, behavior: "smooth" }); return; }
    navigate(() => go(view));
  };
  /* Rejoue une entrée d'historique. Renvoie true si la page sous le panneau n'a pas changé (on ne touche pas au défilement). */
  function applyRoute(r) {
    hist.applying = true;
    let p, p2, same;
    try {
      let view = r.view || "dashboard";
      if (view === "replayer") view = r.nav && r.nav !== "replayer" ? r.nav : "hands";     // ancienne page Replayer
      same = view === state.current && (!r.f || JSON.stringify(r.f) === JSON.stringify(state.f)) &&
        (view !== "tournament" || (state.detail && state.detail.t.id === r.t));
      if (!same) {
        if (r.f) state.f = Object.assign({}, r.f);
        if (r.nav && r.nav !== "replayer") state.view = r.nav;
        p = view === "tournament" && r.t !== undefined ? openTournament(r.t) : go(view, false);
      }
      const rp = state.rp;
      if (r.rp) p2 = drawerOpen() && rp.t === r.rp[0] && rp.n === r.rp[1] ? null : openReplayer(r.rp[0], r.rp[1]);
      else closeDrawer();
    } finally { hist.applying = false; }
    renderBack();
    return Promise.all([p, p2]).then(() => same);
  }
  window.addEventListener("popstate", (e) => {
    const r = e.state;
    if (!r || !state.data) return;
    hist.idx = r.idx || 0;
    hideToast();
    applyRoute(r).then((same) => { if (!same) requestAnimationFrame(() => window.scrollTo(0, r.scroll || 0)); });
  });
  /* Flèche du titre : page précédente, en sautant les entrées « même page + main ouverte dans le panneau ». */
  const pageOf = (title) => (title || "").replace(/ · main \d+$/, "");
  function backTarget() {
    const here = pageOf(hist.titles[hist.idx] || routeTitle(routeNow()));
    let j = hist.idx - 1;
    while (j >= 0 && pageOf(hist.titles[j]) === here) j--;
    return j;
  }
  function renderBack() {
    const b = $("#back"), j = backTarget(), prev = j >= 0 ? pageOf(hist.titles[j]) : "";
    b.hidden = j < 0;
    $("#back-label").textContent = prev || "Retour";
    b.title = `Revenir à « ${prev || "la page précédente"} » (${CMD}+←)`;
  }
  let scrollTimer = null;
  window.addEventListener("scroll", () => { clearTimeout(scrollTimer); scrollTimer = setTimeout(remember, 250); }, { passive: true });

  /* lien du menu : clic + touche 1 à 9 selon sa place (les pages des modules s'ajoutent à la fin du menu) */
  function bindNav(a) {
    a.addEventListener("click", () => navTo(a.dataset.view));
    const k = navOrder().indexOf(a.dataset.view) + 1;
    if (k && k <= 9) { a.insertAdjacentHTML("beforeend", `<kbd>${k}</kbd>`); a.title = `${a.textContent.trim()} (touche ${k})`; }
  }
  document.querySelectorAll("#nav a[data-view]").forEach(bindNav);
  $("#back").addEventListener("click", () => { const j = backTarget(); if (j >= 0) history.go(j - hist.idx); });

  /* Plein écran : le replayer ne défile pas ; la molette au-dessus de la table (ou de tout ce qui ne défile pas) fait
     défiler la colonne de droite affichée (liste « Mains » ou journal « Actions »). Panneau normal : la page défile. */
  $("#drawer").addEventListener("wheel", (e) => {
    if (!state.rp.wide || e.ctrlKey) return;                               // Ctrl + molette : zoom, on n'y touche pas
    for (let el = e.target; el && el !== e.currentTarget; el = el.parentElement) {
      const cs = getComputedStyle(el);
      if (/(auto|scroll)/.test(cs.overflowY) && el.scrollHeight > el.clientHeight + 1) return;   // déjà sur une zone qui défile
    }
    const box = [$("#rp-list"), $("#rp-log")].find((x) => x && !x.hidden && x.offsetParent && x.scrollHeight > x.clientHeight + 1);
    if (!box) return;
    box.scrollTop += e.deltaMode === 1 ? e.deltaY * 18 : e.deltaY;
    e.preventDefault();
  }, { passive: false });

  // barres de défilement de la page, du replayer et du menu : visibles seulement pendant le défilement (voir app.css)
  document.addEventListener("scroll", (e) => {
    const el = e.target === document ? document.documentElement : e.target;
    if (!el.classList || !(el === document.documentElement || el.classList.contains("drawer") || el.classList.contains("sidebar"))) return;
    el.classList.add("scrolling");
    clearTimeout(el.sbTimer);
    el.sbTimer = setTimeout(() => el.classList.remove("scrolling"), 900);
  }, { capture: true, passive: true });

  // ---------------- clavier, souris, notifications ----------------
  const typing = () => ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName);
  const SEARCH_OF = { tournaments: "#tl-search", hands: "#hf-range" };
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (!$("#modal").hidden) $("#modal").hidden = true;
      else if (!$("#help").hidden) $("#help").hidden = true;
      else if (typing()) document.activeElement.blur();
      else if (drawerOpen()) closeDrawerNav();
      else if (hist.idx > 0) history.back();
      return;
    }
    if (typing() || e.altKey) return;
    if ((e.metaKey || e.ctrlKey) && (e.key === "ArrowLeft" || e.key === "ArrowRight")) {
      e.preventDefault();
      if (e.key === "ArrowLeft") { if (hist.idx > 0) history.back(); } else history.forward();
      return;
    }
    if (e.metaKey || e.ctrlKey) return;
    if (/^[1-9]$/.test(e.key) && $("#modal").hidden && navOrder()[Number(e.key) - 1]) { navTo(navOrder()[Number(e.key) - 1]); e.preventDefault(); }
    else if (e.key === "/" && SEARCH_OF[state.current]) { e.preventDefault(); $(SEARCH_OF[state.current]).focus(); $(SEARCH_OF[state.current]).select(); }
    else if (e.key === "?") { $("#help").hidden = !$("#help").hidden; e.preventDefault(); }
  });
  // boutons « précédent / suivant » de la souris
  window.addEventListener("mouseup", (e) => {
    if (e.button === 3) { e.preventDefault(); if (hist.idx > 0) history.back(); }
    else if (e.button === 4) { e.preventDefault(); history.forward(); }
  });
  $("#help-btn").addEventListener("click", () => { $("#help").hidden = false; });
  /* Windows / Linux : les raccourcis Cmd du Mac sont des raccourcis Ctrl */
  if (!IS_MAC) document.querySelectorAll("#help kbd").forEach((k) => { if (k.textContent === "⌘") k.textContent = "Ctrl"; });

  // ---------------- sources des mains (salles, dossiers ajoutés) ----------------
  async function renderSources() {
    const r = await (await fetch("/api/sources")).json();
    $("#src-list").innerHTML = r.sources.map((x) => `<div class="src-row"><div class="room">${esc(x.label)}</div>
      <div><div class="path" title="${esc(x.folder)}">${esc(x.folder.replace(/^\/Users\/[^/]+/, "~"))}</div><div class="auto">${x.added ? "ajouté à la main" : "trouvé automatiquement"}</div></div>
      <div class="cnt">${numFmt.format(x.files)} ${x.files > 1 ? "parties" : "partie"} · ${numFmt.format(x.hands)} mains</div>
      <div>${x.added ? `<button class="ghost" data-rm="${esc(x.folder)}" title="Ne plus suivre ce dossier (les fichiers ne sont pas touchés)">Retirer</button>` : ""}</div></div>`).join("")
      || `<div class="muted">Aucune source pour l'instant.</div>`;
    $("#src-list").querySelectorAll("[data-rm]").forEach((b) => b.addEventListener("click", async () => {
      await fetch("/api/sources", { method: "POST", body: JSON.stringify({ remove: b.dataset.rm }) });
      $("#src-msg").innerHTML = `<span class="muted">Dossier retiré.</span>`;
      renderSources(); setTimeout(poll, 1500);
    }));
    if (r.refreshing && state.current === "sources") setTimeout(renderSources, 2000);   // import en cours : on suit les compteurs
  }
  async function addSource(path, msg = $("#src-msg"), input = $("#src-path")) {
    if (!path.trim()) return;
    msg.innerHTML = `<span class="muted">Recherche d'historiques…</span>`;
    const r = await (await fetch("/api/sources", { method: "POST", body: JSON.stringify({ add: path }) })).json();
    if (r.error) { msg.innerHTML = `<span class="down">${esc(r.error)}</span>`; return; }
    input.value = "";
    msg.innerHTML = `<span class="up">${r.folders > 1 ? `${r.folders} dossiers ${esc(r.room)} ajoutés` : `Dossier ${esc(r.room)} ajouté`} : import des mains en cours…</span>`;
    if (state.current === "sources") setTimeout(renderSources, 800);
    setTimeout(poll, 3000);
  }
  /* Sélecteur de dossier de l'app (Qt) : le résultat va à l'écran d'accueil s'il est affiché, sinon aux sources */
  /* « Choisir un dossier… » : le sélecteur du système est ouvert par l'app de bureau (voir FolderPicker) */
  const canPick = !!(window.TrackerEdition && window.TrackerEdition.pick_folder);
  let picking = false;
  async function pickFolder(msg, input) {
    if (picking) return;                                   // fenêtre déjà ouverte : pas de deuxième demande
    picking = true;
    document.querySelectorAll("#wl-pick, #src-pick").forEach((b) => (b.disabled = true));
    msg.innerHTML = `<span class="muted">Fenêtre de sélection ouverte… (si tu ne la vois pas, elle est peut-être derrière la fenêtre de HandEdge)</span>`;
    try {
      const r = await (await fetch("/api/pick-folder")).json();
      if (r.busy) msg.innerHTML = `<span class="muted">La fenêtre de sélection est déjà ouverte.</span>`;
      else if (r.path) { input.value = r.path; addSource(r.path, msg, input); }
      else msg.textContent = "";
    } catch (e) { msg.innerHTML = `<span class="down">Impossible d'ouvrir le sélecteur de dossier : colle le chemin dans le champ.</span>`; }
    picking = false;
    document.querySelectorAll("#wl-pick, #src-pick").forEach((b) => (b.disabled = false));
  }
  $("#src-pick").hidden = !canPick;

  // ---------------- mises à jour et diagnostic ----------------
  /* Lien vers l'extérieur : dans l'app, la fenêtre l'envoie au navigateur du système (voir Page dans tracker_app.py) */
  const openExternal = (url) => { if (window.TrackerEdition && window.TrackerEdition.pick_folder) location.href = url; else window.open(url, "_blank"); };
  let upd = null;
  function renderUpdate() {
    const v = (upd && upd.current) || (window.TrackerEdition || {}).version || "";
    const box = $("#update-box");
    const show = upd && upd.newer && localStorage.getItem("tracker.update.dismissed") !== upd.latest.version;
    box.hidden = !show;
    if (show) {
      box.innerHTML = `<button class="x" title="Masquer jusqu'à la prochaine version">✕</button>
        <b title="Tu as la version ${esc(upd.current)}">Version ${esc(upd.latest.version)} disponible</b>
        <div class="row"><button class="btn primary" id="upd-get">Télécharger</button><a href="#" id="upd-notes">Nouveautés</a></div>`;
      $("#upd-get").addEventListener("click", () => openExternal(upd.latest.download || upd.latest.page));
      $("#upd-notes").addEventListener("click", (e) => { e.preventDefault(); openExternal(upd.latest.page); });
      box.querySelector(".x").addEventListener("click", () => { localStorage.setItem("tracker.update.dismissed", upd.latest.version); renderUpdate(); });
    }
    // encadré fermé (✕) : la nouvelle version reste signalée discrètement à côté du numéro (clic = rouvrir l'encadré)
    const hidden = upd && upd.newer && !show;
    $("#ver").innerHTML = esc(`v${v}`) + (hidden ? ` · <span class="upd-avail">${esc(upd.latest.version)} disponible</span>`
      : upd && upd.checked && !upd.error && !upd.newer ? " · à jour" : "");
    $("#ver").title = hidden ? `Version ${upd.latest.version} disponible : cliquer pour afficher le téléchargement` : "Vérifier s'il existe une nouvelle version";
  }
  async function loadUpdate(force) {
    try { upd = await (await fetch(force ? "/api/update/check" : "/api/update", force ? { method: "POST" } : {})).json(); } catch (e) { upd = null; }
    renderUpdate();
    return upd;
  }
  $("#ver").addEventListener("click", async () => {
    if (upd && upd.newer && localStorage.getItem("tracker.update.dismissed") === upd.latest.version) {
      localStorage.removeItem("tracker.update.dismissed");            // rouvre l'encadré « Version … disponible »
      return renderUpdate();
    }
    $("#ver").textContent = "Vérification…";
    const u = await loadUpdate(true);
    if (!u || u.error) toast("Impossible de vérifier les mises à jour (pas de connexion internet ?)");
    else if (!u.newer) toast(`Tu as la dernière version (${esc(u.current)}).`);
  });
  renderUpdate();
  setTimeout(() => loadUpdate(false), 6000);               // le serveur vérifie quelques secondes après le démarrage
  setInterval(() => loadUpdate(false), 3600 * 1000);

  async function copyText(text) {
    if (window.TrackerEdition && window.TrackerEdition.copy) {            // app de bureau : copie faite par Qt
      try { const r = await fetch("/api/copy", { method: "POST", body: JSON.stringify({ text }) }); if (r.ok) return true; } catch (e) { /* repli */ }
    }
    try { await navigator.clipboard.writeText(text); return true; } catch (e) { /* repli ci-dessous */ }
    const ta = document.createElement("textarea");
    ta.value = text; ta.style.position = "fixed"; ta.style.opacity = "0";
    document.body.appendChild(ta); ta.select();
    const ok = document.execCommand("copy"); ta.remove();
    return ok;
  }
  $("#diag-btn").addEventListener("click", async () => {
    const r = await (await fetch("/api/diagnostic")).json();
    if (await copyText(r.text)) toast("Diagnostic copié : colle-le dans ton message (aucune main ni résultat dedans).");
    else { $("#modal-title").textContent = "Diagnostic"; $("#modal-body").textContent = r.text; $("#modal-copy").hidden = true; $("#modal").hidden = false; }
  });

  // ---------------- premier lancement : aucune main dans la base ----------------
  let welcomeOn = false;
  const tilde = (p) => p.replace(/^\/Users\/[^/]+/, "~").replace(/^[A-Z]:\\Users\\[^\\]+/i, "~");
  /* Affiche l'accueil à la place des pages tant que la base est vide. Renvoie true s'il est affiché. */
  function renderWelcome() {
    const d = state.data, on = !!d && !d.hands && !(VIEWS[state.current] || {}).standalone;
    $("#welcome").hidden = !on;
    if (!on) {
      if (welcomeOn) { welcomeOn = false; go(state.current, false); }     // premières mains importées : page normale
      return false;
    }
    welcomeOn = true;
    for (const v of document.querySelectorAll(".view")) v.hidden = true;
    $("#filters").hidden = true;
    $("#title-text").textContent = "";
    const found = d.sources || [];
    $("#wl-none").hidden = found.length > 0;
    if (!found.length) {
      $("#wl-title").textContent = "Bienvenue dans HandEdge";
      $("#wl-lead").textContent = "Aucun historique de mains n'a été trouvé sur cet ordinateur. Le tracker lit les historiques " +
        "que ton logiciel de poker enregistre, sans jamais les modifier. Deux possibilités :";
    } else {
      const busy = lastStatus.refreshing || !lastStatus.last_refresh;
      $("#wl-title").textContent = busy ? "Import de tes mains…" : "Aucune main pour l'instant";
      $("#wl-lead").innerHTML = (busy ? "Historiques trouvés, import en cours. La première fois, ça peut prendre quelques minutes." :
        "Ces dossiers ne contiennent pas encore de main. Joue une partie : elle apparaîtra ici toute seule.") +
        found.map((s) => `<div class="src-row"><div class="room">${esc(s.label)}</div><div class="path" title="${esc(s.folder)}">${esc(tilde(s.folder))}</div><div></div><div></div></div>`).join("");
      $("#wl-lead").classList.add("wl-import");
    }
    if (!$("#wl-progress")) $("#wl-lead").insertAdjacentHTML("afterend", `<div id="wl-progress" class="wl-progress"></div>`);
    fetch("/api/sources").then((r) => r.json()).then((r) => {
      $("#wl-searched").innerHTML = r.searched.map((s) => `<div>${esc(s.room)} : <code>${esc(tilde(s.path))}</code></div>`).join("") +
        `<div>Plus les dossiers ajoutés à la main (bouton « Sources des mains » en bas à gauche).</div>`;
    }).catch(() => {});
    return true;
  }
  $("#wl-pick").hidden = !canPick;
  $("#wl-pick").addEventListener("click", () => pickFolder($("#wl-msg"), $("#wl-path")));
  $("#wl-add").addEventListener("click", () => addSource($("#wl-path").value, $("#wl-msg"), $("#wl-path")));
  $("#wl-path").addEventListener("keydown", (e) => { if (e.key === "Enter") addSource(e.target.value, $("#wl-msg"), $("#wl-path")); });
  $("#wl-retry").addEventListener("click", async () => {
    $("#wl-msg").innerHTML = `<span class="muted">Recherche en cours…</span>`;
    await fetch("/api/refresh", { method: "POST" });
    setTimeout(async () => {
      await poll();
      if (!$("#welcome").hidden && !(state.data.sources || []).length)
        $("#wl-msg").innerHTML = `<span class="muted">Toujours rien. Joue une partie, ou choisis le dossier à droite.</span>`;
    }, 2500);
  });
  $("#src-pick").addEventListener("click", () => pickFolder($("#src-msg"), $("#src-path")));
  $("#src-add").addEventListener("click", () => addSource($("#src-path").value));
  $("#src-path").addEventListener("keydown", (e) => { if (e.key === "Enter") addSource(e.target.value); });
  // page « Sources des mains » (sans filtres ni données : rendue par renderSources) ; retour = Échap ou flèche du titre
  VIEWS.sources = { title: TITLES.sources, standalone: true, render: () => renderSources() };     // aussi rappelé à chaque mise à jour des données
  $("#src-btn").addEventListener("click", () => { $("#src-msg").textContent = ""; navigate(() => go("sources")); });
  $("#help").addEventListener("click", (e) => { if (e.target.id === "help" || e.target.closest(".close")) $("#help").hidden = true; });

  let toastTimer = null;
  function toast(html, undo) {
    const el = $("#toast");
    el.innerHTML = `<span>${html}</span>` + (undo ? `<button class="toast-undo">Annuler</button>` : "");
    el.hidden = false;
    el.classList.remove("show"); void el.offsetWidth; el.classList.add("show");
    if (undo) el.querySelector(".toast-undo").addEventListener("click", () => { hideToast(); undo(); });
    clearTimeout(toastTimer);
    toastTimer = setTimeout(hideToast, 6000);
  }
  function hideToast() { clearTimeout(toastTimer); $("#toast").hidden = true; }

  // « Afficher plus » : chargé tout seul quand on arrive en bas de la liste
  const moreObs = new IntersectionObserver((ents) => ents.forEach((en) => {
    if (en.isIntersecting && !en.target.hidden) setTimeout(() => {
      const r = en.target.getBoundingClientRect();
      if (!en.target.hidden && r.top < window.innerHeight + 200) {
        en.target.click();
        requestAnimationFrame(() => { moreObs.unobserve(en.target); moreObs.observe(en.target); });
      }
    }, 60);
  }), { rootMargin: "0px 0px 400px 0px" });
  document.querySelectorAll("button.more").forEach((b) => moreObs.observe(b));

  const durTxt = (min) => (min >= 60 ? `${Math.floor(min / 60)} h ${String(Math.round(min % 60)).padStart(2, "0")}` : `${Math.max(1, Math.round(min))} min`);
  const noSummary = A.noSummary;
  // nombre total d'entrées (ré-entrées de tous les joueurs), déduit du prize pool ; « ≈ » si pas exact
  const fieldTxt = (t) => (t.field && t.field !== t.players ? `${t.field_exact ? "" : "≈"}${numFmt.format(t.field)} entrées` : "");
  const ordinal = (n) => (n === 1 ? "1<sup>er</sup>" : `${numFmt.format(n)}<sup>e</sup>`);
  const beaten = (t) => (t.players > 1 ? (t.players - t.place) / (t.players - 1) : 1);      // part du champ devancée (0..1)
  const placeTip = (t) => {
    const parts = [`${t.place === 1 ? "1er" : t.place + "e"} sur ${numFmt.format(t.players)} joueurs inscrits`];
    if (fieldTxt(t)) parts.push(`${fieldTxt(t)} avec les ré-entrées`);
    if (t.players > 3) parts.push(`devant ${pct(beaten(t), 1)} du champ`);
    parts.push(t.prize > 0 ? "dans l'argent" : "hors des places payées");
    return esc(parts.join(" · "));
  };
  /* Place : rang en gras (médaille pour le podium), « / inscrits » en discret, barre = profondeur atteinte (verte si ITM). */
  const resultTxt = (t) => {
    if (t.kind === "cash") return `${t.hands} mains`;
    if (!t.place) return "";
    const medal = t.place <= 3 && t.prize > 0 ? ` m${t.place}` : "";          // podium payé seulement
    const bar = t.players > 3 ? `<span class="plc-bar${t.prize > 0 ? " itm" : ""}"><i style="width:${Math.max(3, Math.round(100 * beaten(t)))}%"></i></span>` : `<span class="plc-bar empty"></span>`;
    return `<span class="plc" title="${placeTip(t)}"><span class="plc-n${medal}">${ordinal(t.place)}</span><span class="plc-of">/ ${numFmt.format(t.players)}</span>${bar}</span>`;
  };
  const statusBadge = (t) => (A.foreign(t) ? `<span class="badge cur" title="${t.currency ? "Montants en " + esc(t.currency) : "Pas d'argent réel (points, jetons fictifs)"} : pas comptés dans les totaux en euros">${t.currency ? esc(t.currency) : "fictif"}</span>` : "") + ((t.entries || 1) > 1 ? `<span class="badge re" title="${t.entries} entrées : buy-in compté ${t.entries} fois">×${t.entries}</span>` : "") + (t.status === "unknown" ? `<span class="badge" title="Pas de résumé Winamax et encore des jetons à la dernière main : ni buy-in ni gain comptés">résultat inconnu</span>`
    : t.status === "bust" ? `<span class="badge" title="Pas de résumé Winamax : résultat inconnu, ni buy-in ni gain comptés">sans résumé</span>` : "");
  const minutesOf = (t) => { const sp = A.span(t); return sp ? (sp[1] - sp[0]) / 60000 : 0; };

  function sortableHead(cols, sort, onSort, table) {
    const html = `<thead><tr>${cols.map((c) => `<th data-k="${c.k}" class="${c.l ? "l " : ""}${sort.key === c.k ? "sorted" + (sort.asc ? " asc" : "") : ""}">${c.t}</th>`).join("")}</tr></thead>`;
    setTimeout(() => table.querySelectorAll("th[data-k]").forEach((th) => th.addEventListener("click", () => {
      const k = th.dataset.k;
      onSort(sort.key === k ? { key: k, asc: !sort.asc } : { key: k, asc: false });
    })), 0);
    return html;
  }

  // ---------------- liste des tournois ----------------
  const TL_COLS = [
    { k: "date", t: "Date", l: 1, lock: 1, v: (t) => A.span(t) ? A.span(t)[0] : 0,
      h: (t, compact) => (compact ? timeTxt(local(t)) : `${shortDate(local(t))} <span class="dim">${timeTxt(local(t))}</span>`) },
    { k: "name", t: "Tournoi", l: 1, lock: 1, v: (t) => t.name.toLowerCase(),
      h: (t) => `${multiRoom() ? `<span class="room-tag ${esc(t.room)}" title="${esc(roomLabel(t.room))}">${ROOM_SHORT[t.room] || "?"}</span>` : ""}<span class="kind-tag ${t.kind}">${kindShort[t.kind]}</span> <span class="nm">${esc(t.name)}</span>${statusBadge(t)}` },
    { k: "buyin", t: "Buy-in", v: (t) => t.buyin, h: (t) => (t.kind === "cash" ? "—" : buyinOf(t)) },
    { k: "place", t: "Place", v: (t) => (t.place ? 1 - beaten(t) - t.players * 1e-9 : null), h: resultTxt },   // classement relatif ; à égalité, plus gros champ d'abord
    { k: "prize", t: "Gains", v: (t) => t.prize, h: (t) => (t.prize && t.kind !== "cash" ? money(t.prize, t.currency) : "—") },
    { k: "bounty", t: "Bounties", v: (t) => t.bounty, h: (t) => (t.bounty ? money(t.bounty, t.currency) : "—") },
    { k: "profit", t: "Profit", v: (t) => A.profitOf(t), h: (t) => (A.offMoney(t) ? "—" : seur(A.profitOf(t))), c: (t) => (A.offMoney(t) ? "" : cls(A.profitOf(t))) },
    { k: "hands", t: "Mains", v: (t) => t.hands, h: (t) => numFmt.format(t.hands) },
    { k: "dur", t: "Durée", v: (t) => minutesOf(t), h: (t) => durTxt(minutesOf(t)) },
    // colonnes en plus, masquées au départ
    { k: "players", t: "Joueurs", opt: 1, v: (t) => t.field || t.players || 0, h: (t) => (t.players ? numFmt.format(t.field || t.players) : "—") },
    { k: "entries", t: "Entrées", opt: 1, v: (t) => (t.kind === "cash" ? 0 : t.entries || 1), h: (t) => (t.kind === "cash" ? "—" : numFmt.format(t.entries || 1)) },
    { k: "netbb", t: "BB gagnées", opt: 1, v: (t) => t.net_bb, h: (t) => `<span class="${cls(t.net_bb)}">${bbTxt(t.net_bb)}</span>` },
    { k: "bb100", t: "BB / 100 mains", opt: 1, v: (t) => (t.hands ? (100 * t.net_bb) / t.hands : null), h: (t) => bb100Txt(t.hands ? (100 * t.net_bb) / t.hands : null) },
    { k: "end", t: "Fin", opt: 1, v: (t) => (A.span(t) ? A.span(t)[1] : 0), h: (t) => (A.span(t) ? timeTxt(new Date(A.span(t)[1])) : "—") },
    { k: "speed", t: "Vitesse", opt: 1, v: (t) => t.speed || "", h: (t) => (t.speed ? esc(SPEED_FR[t.speed] || t.speed) : "—") },
    { k: "room", t: "Salle", opt: 1, v: (t) => t.room || "", h: (t) => esc(roomLabel(t.room)) },
  ];
  COL_SETS["tl-table"] = TL_COLS;
  function tournamentRow(t, compact) {
    return `<tr data-id="${t.id}">${colCells(colsShown("tl-table"), t, compact)}</tr>`;
  }
  function bindTournamentRows(root) {
    root.querySelectorAll("tr[data-id]").forEach((tr) => tr.addEventListener("click", (e) => { e.stopPropagation(); openTournament(Number(tr.dataset.id)); }));
  }

  /* Page Tournois : tournois seulement (le cash game a sa page) ; un filtre « Cash game » choisi ailleurs est ignoré ici. */
  function tournamentsOnly() {
    const f = state.f.kind === "cash" ? Object.assign({}, state.f, { kind: "" }) : state.f;
    return A.filterTournaments(state.data.tournaments, f).filter((t) => t.kind !== "cash");
  }

  function renderTournaments(list) {
    const q = state.tl.search.trim().toLowerCase();
    let rows = q ? list.filter((t) => t.name.toLowerCase().includes(q)) : list.slice();
    const col = TL_COLS.find((c) => c.k === state.tl.sort.key) || TL_COLS[0];
    // sans valeur (pas de place…) : toujours en bas, quel que soit le sens du tri
    const dir = col.k === "place" ? (state.tl.sort.asc ? -1 : 1) : (state.tl.sort.asc ? 1 : -1);    // place : 1er clic = meilleures d'abord
    rows.sort((a, b) => { const x = col.v(a), y = col.v(b); if (x === null || y === null) return x === y ? 0 : x === null ? 1 : -1; return (x < y ? -1 : x > y ? 1 : 0) * dir; });
    const s = A.summarize(rows);
    $("#tl-sub").innerHTML = `${numFmt.format(rows.length)} tournoi${rows.length > 1 ? "s" : ""} · profit <span class="${cls(s.profit)}">${seur(s.profit)}</span>` + (s.n ? ` · ROI <span class="${cls(s.roi)}">${spct(s.roi)}</span>` : "");
    const tbl = $("#tl-table");
    const shown = rows.slice(0, state.tl.limit);
    tbl.innerHTML = sortableHead(colsShown("tl-table"), state.tl.sort, (srt) => { state.tl.sort = srt; renderTournaments(list); }, tbl) +
      `<tbody>${shown.map((t) => tournamentRow(t)).join("") || `<tr><td class="l muted" colspan="${colsShown("tl-table").length}">Aucun tournoi pour ces filtres.</td></tr>`}</tbody>`;
    bindTournamentRows(tbl);
    const more = $("#tl-more");
    more.hidden = rows.length <= state.tl.limit;
    more.textContent = `Afficher plus (${numFmt.format(rows.length - shown.length)} restants)`;
  }

  // ---------------- fiche tournoi ----------------
  const SUITS = { s: "♠", h: "♥", d: "♦", c: "♣" };
  const cardHtml = (c) => `<span class="card-pc ${c[1]}">${c[0] === "T" ? "10" : c[0]}${SUITS[c[1]] || ""}</span>`;
  const cardsHtml = (cs) => (cs && cs.length ? `<span class="cards">${cs.map(cardHtml).join("")}</span>` : `<span class="dim">—</span>`);
  const PF_WORD = { F: "Fold", X: "Check", C: "Call", B: "Bet", R: "Raise" };
  function actsHtml(code, first) {
    if (!code) return first ? `<span class="act pass">—</span>` : "";
    const parts = code.match(/[FXCBR]\+?/g) || [];
    return parts.map((p) => {
      const allin = p.endsWith("+"), k = p[0];
      const word = allin ? (k === "C" ? "Call tapis" : "Tapis") : first ? PF_WORD[k] : k;
      return `<span class="act ${allin ? "allin" : "BR".includes(k) ? "aggr" : ""}">${word}</span>`;
    }).join("");
  }
  const chips = (x) => numFmt.format(Math.round(x));

  async function openTournament(id) {
    const t = state.data.tournaments[id];
    if (!t) return;
    navigate(() => { state.detail = { t, data: null }; go("tournament"); });
    const d = local(t), pr = A.profitOf(t);
    $("#title-text").textContent = t.name;
    $("#td-head").innerHTML = `<div class="ico ${t.kind}">${kindShort[t.kind]}</div><div>
      <div class="meta">${statusBadge(t) ? statusBadge(t) + " " : ""}${dateTxt(d)} · ${timeTxt(d)} · ${durTxt(minutesOf(t))}${multiRoom() ? " · " + esc(roomLabel(t.room)) : ""}${t.kind !== "cash" ? " · buy-in " + buyinOf(t) : ""}${t.speed ? " · " + esc(SPEED_FR[t.speed] || t.speed) : ""}${t.type && TYPE_FR[t.type] !== "" ? " · " + esc(TYPE_FR[t.type] || t.type) : ""}</div></div>`;
    $("#td-hands").innerHTML = `<tbody><tr><td class="l muted">Chargement des mains…</td></tr></tbody>`;
    $("#td-curve").innerHTML = "";
    $("#td-kpis").innerHTML = "";
    const data = await (await fetch(`/api/tournament?id=${id}`)).json();
    if (!state.detail || state.detail.t !== t) return;          // on a changé de page entre-temps
    state.detail.data = data;
    renderTournamentDetail();
  }

  // tableau des mains de la fiche tournoi : colonnes réglables (bouton « Colonnes ») ; ord : clic = sens chronologique
  const TD_COLS = [
    { k: "n", t: "#", l: 1, lock: 1, ord: 1, c: () => "dim", h: (h) => h.n },
    { k: "time", t: "Heure", l: 1, ord: 1, h: (h) => { const tm = A.utc(h.time); return tm ? timeTxt(tm) : ""; } },
    { k: "level", t: "Niveau", l: 1, opt: 1, h: (h) => esc(h.level || "—") },
    { k: "blinds", t: "Blindes", l: 1, h: (h) => `${chips(h.sb)}/${chips(h.bb)}${h.ante ? `<span class="dim"> (${chips(h.ante)})</span>` : ""}` },
    { k: "players", t: "Joueurs", h: (h) => h.players },
    { k: "pos", t: "Position", l: 1, h: (h) => esc(h.pos) },
    { k: "cards", t: "Cartes", l: 1, h: (h) => cardsHtml(h.cards) },
    { k: "stack", t: "Stack", h: (h) => `${numFmt.format(Math.round(h.stack / h.bb))} <span class="dim">BB</span>` },
    { k: "stackc", t: "Stack (jetons)", opt: 1, h: (h) => chips(h.stack) },
    { k: "pre", t: "Préflop", l: 1, h: (h) => actsHtml(h.acts[0], true) },
    { k: "post", t: "Flop · Turn · River", l: 1, h: (h) => h.acts.slice(1).map((a) => actsHtml(a, false)).filter(Boolean).join('<span class="dim"> · </span>') || '<span class="dim">—</span>' },
    { k: "board", t: "Board", l: 1, c: () => "board", h: (h) => (h.board.length ? cardsHtml(h.board) : '<span class="dim">—</span>') },
    { k: "net", t: "Résultat", c: (h) => cls(h.net), h: (h) => `${h.net > 0 ? "+" : h.net < 0 ? "−" : ""}${numFmt.format(Math.abs(h.net_bb))} BB` },
    { k: "netc", t: "Résultat (jetons)", opt: 1, c: (h) => cls(h.net), h: (h) => `${h.net > 0 ? "+" : h.net < 0 ? "−" : ""}${chips(Math.abs(h.net))}` },
  ];
  COL_SETS["td-hands"] = TD_COLS;
  COL_RENDER["td-hands"] = () => state.detail && state.detail.data && renderTournamentDetail();

  function renderTournamentDetail() {
    const { t, data } = state.detail;
    const hs = data.hands, st = data.stats, pr = A.profitOf(t);
    // replayer ouvert depuis cette fiche : « main suivante » suit l'ordre affiché du tableau (plus récentes d'abord ou non)
    const shownOrder = state.tdOrder === "desc" ? hs.slice().reverse() : hs;
    const ctx = shownOrder.map((h) => [t.id, h.n]);
    const last = hs[hs.length - 1];
    const maxBB = Math.max(0, ...hs.map((h) => h.stack / h.bb));
    const tiles = [
      { lbl: "Résultat", val: t.kind === "cash" ? `${hs.length} mains` : t.place ? `${ordinal(t.place)}<span class="muted" style="font-size:14px"> / ${numFmt.format(t.players)}</span>` : "—", hint: t.kind === "cash" ? "" : noSummary(t) ? "sans résumé Winamax" : [fieldTxt(t), t.players > 3 ? `devant ${pct(beaten(t), 0)} du champ` : "", t.prize ? `ITM · ${money(t.prize, t.currency)}` : "hors des places payées"].filter(Boolean).join(" · ") },
      { lbl: "Profit", val: A.offMoney(t) ? (A.foreign(t) && !noSummary(t) ? `<span class="${cls(t.prize + t.bounty - t.buyin)}">${money(t.prize + t.bounty - t.buyin, t.currency)}</span>` : "—") : `<span class="${cls(pr)}">${seur(pr)}</span>`,
        hint: t.kind === "cash" ? "" : noSummary(t) ? `buy-in ${buyinOf(t)} non compté (pas de résumé)` : A.foreign(t) ? "hors des totaux en euros" : `buy-in ${buyinOf(t)}`, main: true },
      { lbl: "Bounties", val: t.bounty ? money(t.bounty, t.currency) : "—", hint: t.type === "knockout" ? "tournoi KO" : "" },
      { lbl: "Mains", val: numFmt.format(hs.length), hint: `${sbb(hs.reduce((a, h) => a + h.net_bb, 0))} au total` },
      { lbl: "VPIP / PFR", val: st.vpip_o ? `${Math.round((100 * st.vpip) / st.vpip_o)} / ${Math.round((100 * st.pfr) / st.vpip_o)}` : "—", hint: st.sd ? `abattages gagnés ${st.wsd}/${st.sd}` : "aucun abattage" },
      { lbl: "Stack max", val: `${numFmt.format(Math.round(maxBB))} BB`, hint: last ? `dernière main : ${numFmt.format(Math.round(last.stack / last.bb))} BB` : "" },
    ];
    $("#td-kpis").innerHTML = tiles.map((x) => `<div class="kpi${x.main ? " main" : ""}"><div class="lbl">${x.lbl}</div><div class="val">${x.val}</div><div class="hint">${x.hint || "&nbsp;"}</div></div>`).join("");

    // courbe : stack avant chaque main, puis stack final
    const inBB = state.tdCurve === "bb";
    for (const b of $("#td-curve-mode").children) b.classList.toggle("on", b.dataset.v === state.tdCurve);
    const pts = [];
    hs.forEach((h, i) => {
      pts.push({ x: i + 1, y: inBB ? h.stack / h.bb : h.stack, h });
      if (i < hs.length - 1 && h.stack + h.net <= 0) pts.push({ x: i + 1.5, y: 0, h: null, reentry: true });   // éliminé puis ré-entrée
    });
    if (last) pts.push({ x: hs.length + 1, y: inBB ? (last.stack + last.net) / last.bb : last.stack + last.net, h: null, end: true });
    $("#td-curve-sub").textContent = inBB ? "Stack en big blinds au début de chaque main" : "Stack en jetons au début de chaque main";
    Charts.lineChart($("#td-curve"), pts, {
      height: 260, mono: true,
      fmtY: (v) => (inBB ? numFmt.format(v) : numFmt.format(Math.round(v))),
      xTicks: (p, n) => { const out = []; const last = p[p.length - 1].x, step = Math.max(1, Math.ceil(last / n)); for (let x = 1; x <= last; x += step) out.push({ x, label: "#" + x }); return out; },
      tooltip: (p) => {
        if (p.reentry) return `<div class="t">Éliminé</div><div class="r">puis ré-entrée<b>buy-in ${money(t.buyin / (t.entries || 1), t.currency)}</b></div>`;
        if (!p.h) return `<div class="t">Fin</div><div class="r">Stack<b>${inBB ? numFmt.format(Math.round(p.y)) + " BB" : chips(p.y)}</b></div>`;
        const h = p.h;
        return `<div class="t">Main ${h.n} · ${esc(h.pos || "?")} ${cardsHtml(h.cards)}</div>
          <div class="r">Niveau ${esc(h.level)}<b>${chips(h.sb)}/${chips(h.bb)}${h.ante ? " (" + chips(h.ante) + ")" : ""}</b></div>
          <div class="r">Stack<b>${chips(h.stack)} · ${numFmt.format(Math.round(h.stack / h.bb))} BB</b></div>
          <div class="r">Résultat<b class="${cls(h.net)}">${h.net > 0 ? "+" : ""}${numFmt.format(h.net_bb)} BB</b></div>`;
      },
      onClick: (p) => p.h && openReplayer(t.id, p.h.n, ctx, undefined, t.name),
    });

    // tableau des mains
    const tbl = $("#td-hands");
    // clic sur « # » ou « Heure » : plus anciennes d'abord <-> plus récentes d'abord (le replayer suit le même ordre)
    const asc = state.tdOrder !== "desc", ord = `sorted${asc ? " asc" : ""}`;
    const rows = shownOrder;
    const tip = `title="Cliquer pour voir les mains ${asc ? "les plus récentes" : "les plus anciennes"} d'abord"`;
    const cols = colsShown("td-hands");
    tbl.innerHTML = `<thead><tr>${cols.map((c) => `<th class="${[c.l ? "l" : "", c.ord ? ord + " td-order" : ""].filter(Boolean).join(" ")}"${c.ord ? " " + tip : ""}>${c.t}</th>`).join("")}</tr></thead><tbody>` +
      rows.map((h) => `<tr data-n="${h.n}" data-hand="${t.id}.${h.n}">${colCells(cols, h)}</tr>`).join("") + "</tbody>";
    tbl.querySelectorAll("tr[data-n]").forEach((tr) => tr.addEventListener("click", () => openReplayer(t.id, Number(tr.dataset.n), ctx, undefined, t.name)));
    tbl.querySelectorAll("th.td-order").forEach((th) => th.addEventListener("click", () => {
      state.tdOrder = asc ? "desc" : "asc";
      localStorage.setItem("tracker.tdorder", state.tdOrder);
      renderTournamentDetail();
    }));
    const rp = state.rp;
    // main ouverte de ce tournoi : rechargement (liste perdue) ou ordre du tableau inversé -> le replayer suit la liste affichée
    const sameList = rp.ctx.length > 1 && rp.ctx.every((x) => x[0] === t.id);
    if (drawerOpen() && rp.t === t.id && (rp.ctx.length <= 1 || (sameList && rp.ctx[0][1] !== ctx[0][1]))) {
      rp.ctx = ctx; rp.idx = Math.max(0, shownOrder.findIndex((h) => h.n === rp.n)); rp.label = t.name;
      renderReplayer();
    }
    syncPlaying(false);
  }
  $("#td-curve-mode").addEventListener("click", (e) => {
    if (!e.target.dataset.v || !state.detail || !state.detail.data) return;
    state.tdCurve = e.target.dataset.v;
    localStorage.setItem("tracker.tdcurve", state.tdCurve);
    renderTournamentDetail();
  });

  async function showHand(id, n) {
    const { text } = await (await fetch(`/api/hand?id=${id}&n=${n}`)).json();
    const t = state.data.tournaments[id];
    $("#modal-title").textContent = `${t.name} — main ${n}`;
    const m = /^Dealt to (.+?) \[/m.exec(text || "");          // le héros = celui qui reçoit des cartes
    let html = esc(text || "Main introuvable.").replace(/^(\*\*\* .*? \*\*\*.*)$/gm, '<span class="street">$1</span>');
    if (m) html = html.split(esc(m[1])).join(`<span class="hero">${esc(m[1])}</span>`);
    $("#modal-body").innerHTML = html;
    modalHand = text || "";
    $("#modal-copy").hidden = !modalHand;
    $("#modal-copy span").textContent = "Copier la main";
    $("#modal").hidden = false;
  }
  /* texte de la main affichée dans la fenêtre : copié tel quel (format d'origine, lisible par les autres outils) */
  let modalHand = "";
  $("#modal-copy").addEventListener("click", async () => {
    if (!modalHand) return;
    if (await copyText(modalHand)) {
      $("#modal-copy span").textContent = "Copiée ✓";
      toast("Main copiée : colle-la où tu veux (forum, autre logiciel…).");
    } else toast("Impossible de copier : sélectionne le texte à la souris.");
  });
  $("#modal-close").addEventListener("click", () => { $("#modal").hidden = true; });
  $("#modal").addEventListener("click", (e) => { if (e.target.id === "modal") $("#modal").hidden = true; });

  // ---------------- sessions ----------------
  const ssHourly = (s) => (s.minutes ? s.profit / (s.minutes / 60) : 0);
  const SS_COLS = [
    { k: "date", t: "Date", l: 1, lock: 1, v: (s) => s.start, h: (s) => `${dateTxt(new Date(s.start))} <span class="dim">${timeTxt(new Date(s.start))} → ${timeTxt(new Date(s.end))}</span>` },
    { k: "dur", t: "Durée", v: (s) => s.minutes, h: (s) => durTxt(s.minutes) },
    { k: "count", t: "Parties", v: (s) => s.n + s.cash, h: (s) => s.n + s.cash },
    { k: "tables", t: "Tables max", v: (s) => s.tables, h: (s) => s.tables },
    { k: "hands", t: "Mains", v: (s) => s.hands, h: (s) => numFmt.format(s.hands) },
    { k: "buyin", t: "Buy-ins", v: (s) => s.buyin, h: (s) => (s.n ? eur(s.buyin) : "—") },
    { k: "profit", t: "Profit", v: (s) => s.profit, h: (s) => seur(s.profit), c: (s) => cls(s.profit) },
    { k: "roi", t: "ROI", v: (s) => (s.roi === null ? -1e9 : s.roi), h: (s) => spct(s.roi), c: (s) => cls(s.roi) },
    { k: "hourly", t: "€ / heure", v: ssHourly, h: (s) => (s.minutes >= 5 ? seur(ssHourly(s)) : "—"), c: (s) => cls(ssHourly(s)) },
    // colonnes en plus, masquées au départ
    { k: "prize", t: "Gains", opt: 1, v: (s) => s.prize, h: (s) => (s.n ? eur(s.prize) : "—") },
    { k: "bounty", t: "Bounties", opt: 1, v: (s) => s.bounty, h: (s) => (s.bounty ? eur(s.bounty) : "—") },
    { k: "itm", t: "ITM", opt: 1, v: (s) => s.itmRate ?? -1, h: (s) => pct(s.itmRate, 0) },
    { k: "place", t: "Place moy.", opt: 1, v: (s) => -(s.avgPlace ?? 1e9), h: (s) => (s.avgPlace ? s.avgPlace.toFixed(1).replace(".", ",") : "—") },
    { k: "avgProfit", t: "Profit / partie", opt: 1, v: (s) => s.profit / Math.max(1, s.n + s.cash), h: (s) => seur(s.profit / Math.max(1, s.n + s.cash)), c: (s) => cls(s.profit) },
    { k: "hph", t: "Mains / heure", opt: 1, v: (s) => (s.minutes ? s.hands / (s.minutes / 60) : 0), h: (s) => (s.minutes >= 5 ? numFmt.format(Math.round(s.hands / (s.minutes / 60))) : "—") },
    { k: "netbb", t: "BB gagnées", opt: 1, v: (s) => s.netBB, h: (s) => `<span class="${cls(s.netBB)}">${bbTxt(s.netBB)}</span>` },
    { k: "bb100", t: "BB / 100 mains", opt: 1, v: (s) => s.bb100 ?? -1e9, h: (s) => bb100Txt(s.bb100) },
  ];
  COL_SETS["ss-table"] = SS_COLS;

  function renderSessions(list) {
    const ss = A.sessions(list, 30);
    const totalMin = ss.reduce((a, s) => a + s.minutes, 0);
    const profit = ss.reduce((a, s) => a + s.profit, 0);
    const wins = ss.filter((s) => s.profit > 0).length;
    const best = ss.reduce((a, s) => (!a || s.profit > a.profit ? s : a), null);
    const worst = ss.reduce((a, s) => (!a || s.profit < a.profit ? s : a), null);
    const tiles = [
      { lbl: "Sessions", val: numFmt.format(ss.length), hint: ss.length ? `${pct(wins / ss.length, 0)} gagnantes` : "—", main: true },
      { lbl: "Temps de jeu", val: durTxt(totalMin), hint: ss.length ? `${durTxt(totalMin / ss.length)} en moyenne` : "—" },
      { lbl: "Profit / session", val: ss.length ? `<span class="${cls(profit)}">${seur(profit / ss.length)}</span>` : "—", hint: `total ${seur(profit)}` },
      { lbl: "€ / heure", val: totalMin ? `<span class="${cls(profit)}">${seur(profit / (totalMin / 60))}</span>` : "—", hint: "sur le temps de jeu réel" },
      { lbl: "Meilleure session", val: best ? `<span class="${cls(best.profit)}">${seur(best.profit)}</span>` : "—", hint: best ? dateTxt(new Date(best.start)) : "—" },
      { lbl: "Pire session", val: worst ? `<span class="${cls(worst.profit)}">${seur(worst.profit)}</span>` : "—", hint: worst ? dateTxt(new Date(worst.start)) : "—" },
    ];
    $("#ss-kpis").innerHTML = tiles.map((x) => `<div class="kpi${x.main ? " main" : ""}"><div class="lbl">${x.lbl}</div><div class="val">${x.val}</div><div class="hint">${x.hint}</div></div>`).join("");

    const recent = ss.slice(-80);
    $("#ss-chart-sub").textContent = ss.length > recent.length ? `${recent.length} dernières sessions sur ${ss.length}` : `${ss.length} sessions`;
    Charts.barChart($("#ss-chart"), recent.map((s) => { const d = new Date(s.start); return { y: s.profit, s, label: `${MONTHS[d.getMonth()]} ${String(d.getFullYear()).slice(2)}` }; }), {
      height: 220,
      fmtY: (v) => eurFmt0.format(v),
      tooltip: (b) => { const s = b.s, d = new Date(s.start);
        return `<div class="t">${dateTxt(d)} · ${timeTxt(d)}</div>
          <div class="r">Durée<b>${durTxt(s.minutes)}</b></div>
          <div class="r">Parties<b>${s.n + s.cash}</b></div>
          <div class="r">Profit<b class="${cls(s.profit)}">${seur(s.profit)}</b></div>`; },
      onClick: (b) => { state.ss.open = b.s.start; state.ss.limit = Math.max(state.ss.limit, ss.length - ss.indexOf(b.s)); renderSessions(list);
        const tr = document.querySelector(`#ss-table tr[data-k="${b.s.start}"]`); if (tr) tr.scrollIntoView({ block: "center", behavior: "smooth" }); },
    });

    const col = SS_COLS.find((c) => c.k === state.ss.sort.key) || SS_COLS[0];
    const rows = ss.slice().sort((a, b) => (col.v(a) - col.v(b)) * (state.ss.sort.asc ? 1 : -1));
    const shown = rows.slice(0, state.ss.limit);
    const tbl = $("#ss-table");
    tbl.innerHTML = sortableHead(colsShown("ss-table"), state.ss.sort, (srt) => { state.ss.sort = srt; renderSessions(list); }, tbl) + "<tbody>" +
      shown.map((s) => {
        const open = state.ss.open === s.start, cols = colsShown("ss-table");
        let html = `<tr data-k="${s.start}" class="${open ? "open" : ""}">${colCells(cols, s)}</tr>`;
        if (open) html += `<tr class="sub-row"><td colspan="${cols.length}"><table class="rows">${s.list.map((t) => tournamentRow(t, true)).join("")}</table></td></tr>`;
        return html;
      }).join("") + (rows.length ? "" : `<tr><td class="l muted" colspan="${colsShown("ss-table").length}">Aucune session pour ces filtres.</td></tr>`) + "</tbody>";
    tbl.querySelectorAll("tr[data-k]").forEach((tr) => tr.addEventListener("click", () => {
      const k = Number(tr.dataset.k);
      state.ss.open = state.ss.open === k ? null : k;
      renderSessions(list);
    }));
    tbl.querySelectorAll(".sub-row").forEach(bindTournamentRows);
    const more = $("#ss-more");
    more.hidden = rows.length <= state.ss.limit;
    more.textContent = `Afficher plus (${numFmt.format(rows.length - shown.length)} restantes)`;
  }

  // ---------------- cash game ----------------
  const cgMin = (t) => { const sp = A.span(t); return sp ? (sp[1] - sp[0]) / 60000 : 0; };
  const cgBB100 = (t) => (t.hands ? (100 * t.net_bb) / t.hands : null);
  const stakesTxt = (t) => (t.stakes ? `NL${Math.round(t.stakes[1] * 100)}` : "—");
  const CG_COLS = [
    { k: "date", t: "Date", l: 1, lock: 1, v: (t) => (A.span(t) ? A.span(t)[0] : 0),
      h: (t) => { const sp = A.span(t); return sp ? `${shortDate(new Date(sp[0]))} <span class="dim">${timeTxt(new Date(sp[0]))} → ${timeTxt(new Date(sp[1]))}</span>` : "—"; } },
    { k: "name", t: "Table", l: 1, lock: 1, v: (t) => t.name.toLowerCase(), h: (t) => `<span class="nm">${esc(t.name)}</span>` },
    { k: "stakes", t: "Limite", v: (t) => (t.stakes ? t.stakes[1] : 0), h: stakesTxt },
    { k: "dur", t: "Durée", v: cgMin, h: (t) => durTxt(cgMin(t)) },
    { k: "hands", t: "Mains", v: (t) => t.hands, h: (t) => numFmt.format(t.hands) },
    { k: "profit", t: "Résultat", v: (t) => A.profitOf(t), h: (t) => (A.offMoney(t) ? money(t.prize, t.currency) : seur(A.profitOf(t))), c: (t) => cls(t.prize) },
    { k: "netbb", t: "BB", v: (t) => t.net_bb, h: (t) => `<span class="${cls(t.net_bb)}">${bbTxt(t.net_bb)}</span>` },
    { k: "bb100", t: "BB / 100", v: (t) => cgBB100(t) ?? -1e9, h: (t) => bb100Txt(cgBB100(t)) },
    { k: "rake", t: "Rake", v: (t) => t.fee || 0, h: (t) => (!t.fee ? "—" : A.offMoney(t) ? money(t.fee, t.currency) : eur(t.fee)) },
    // colonnes en plus, masquées au départ
    { k: "hourly", t: "€ / heure", opt: 1, v: (t) => (cgMin(t) ? A.profitOf(t) / (cgMin(t) / 60) : 0), h: (t) => (cgMin(t) >= 5 ? seur(A.profitOf(t) / (cgMin(t) / 60)) : "—") },
    { k: "hph", t: "Mains / heure", opt: 1, v: (t) => (cgMin(t) ? t.hands / (cgMin(t) / 60) : 0), h: (t) => (cgMin(t) >= 5 ? numFmt.format(Math.round(t.hands / (cgMin(t) / 60))) : "—") },
    { k: "norake", t: "Sans rake", opt: 1, v: (t) => A.profitOf(t) + (A.offMoney(t) ? 0 : t.fee || 0),
      h: (t) => (A.offMoney(t) ? money(t.prize + (t.fee || 0), t.currency) : seur(A.profitOf(t) + (t.fee || 0))) },
    { k: "room", t: "Salle", opt: 1, v: (t) => t.room || "", h: (t) => esc(roomLabel(t.room)) },
  ];
  COL_SETS["cg-table"] = CG_COLS;

  function renderCash() {
    // filtres de période / salle ; le type est forcément cash, le buy-in n'a pas de sens ici
    // le format choisi ailleurs (nom de tournoi) n'a pas de sens ici : seul un nom de table cash est gardé
    const isCashName = state.data.tournaments.some((t) => t.kind === "cash" && t.name === state.f.name);
    const files = A.filterTournaments(state.data.tournaments, Object.assign({}, state.f, { kind: "cash", buyin: "", name: isCashName ? state.f.name : "" }));
    const pieces = A.cashPieces(files).filter((t) => A.span(t)).sort((a, b) => A.span(a)[0] - A.span(b)[0]);
    const s = A.summarize(files);
    const minutes = A.sessions(files, 30).reduce((a, x) => a + x.minutes, 0);
    const bb100 = s.hands ? (100 * s.netBB) / s.hands : null;
    const rakeFiles = files.filter((t) => t.stakes && t.stakes[1] && !A.offMoney(t));
    const rakeBB = rakeFiles.reduce((a, t) => a + (t.fee || 0) / t.stakes[1], 0);
    const rakeHands = rakeFiles.reduce((a, t) => a + t.hands, 0);
    const tiles = [
      { lbl: "Profit", val: `<span class="${cls(s.profit)}">${seur(s.profit)}</span>`, hint: s.fee ? `dont rake ${seur(-s.fee)}` : "&nbsp;", main: true },
      { lbl: "Mains", val: numFmt.format(s.hands), hint: `${numFmt.format(pieces.length)} session${pieces.length > 1 ? "s" : ""} de table` },
      { lbl: "BB / 100 mains", val: bb100 === null ? "—" : bb100Txt(bb100), hint: `${bbTxt(s.netBB)} au total` },
      { lbl: "€ / heure", val: minutes >= 5 ? `<span class="${cls(s.profit)}">${seur(s.profit / (minutes / 60))}</span>` : "—", hint: minutes ? `${durTxt(minutes)} de jeu` : "&nbsp;" },
      { lbl: "Rake payé", val: s.fee ? eur(s.fee) : "—", hint: rakeBB && rakeHands ? `${(100 * rakeBB / rakeHands).toFixed(1).replace(".", ",")} BB / 100 mains` : "&nbsp;" },
    ];
    $("#cg-kpis").innerHTML = tiles.map((x) => `<div class="kpi${x.main ? " main" : ""}"><div class="lbl">${x.lbl}</div><div class="val">${x.val}</div><div class="hint">${x.hint}</div></div>`).join("");

    for (const b of $("#cg-curve-mode").children) b.classList.toggle("on", b.dataset.v === state.cg.curve);
    const host = $("#cg-curve");
    if (!pieces.length) {
      host.innerHTML = `<div class="empty muted" style="padding:40px;text-align:center">Aucune partie de cash pour ces filtres.</div>`;
      $("#cg-curve-sub").textContent = "";
    } else if (state.cg.curve === "eur") {
      let c = 0, c2 = 0;
      const pts = [{ x: 0, y: 0, y2: 0, t: null }].concat(pieces.map((t, i) => {
        c += A.profitOf(t); c2 += A.profitOf(t) + (A.offMoney(t) ? 0 : t.fee || 0);
        return { x: i + 1, y: Math.round(c * 100) / 100, y2: Math.round(c2 * 100) / 100, t };
      }));
      const last = pts[pts.length - 1];
      $("#cg-curve-title").textContent = "Profit cumulé";
      $("#cg-curve-sub").innerHTML = `${numFmt.format(pieces.length)} sessions de table · <span class="legend"><span><i></i>réel ${seur(last.y)}</span><span><i class="rk"></i>sans rake ${seur(last.y2)}</span></span>`;
      Charts.lineChart(host, pts, {
        fill: true, y2: true, y2Class: "rk",
        fmtY: (v) => eurFmt.format(v),
        onClick: (p) => p.t && openTournament(p.t.id),
        xTicks: (p, n) => dateTicks(p, n, (q) => local(q.t)),
        tooltip: (p) => {
          if (!p.t) return `<div class="t">Départ</div>`;
          const t = p.t, d = local(t);
          return `<div class="t">${esc(t.name)} <span class="dim">${stakesTxt(t)}</span></div>
            <div class="r">${dateTxt(d)} · ${timeTxt(d)}<span>${numFmt.format(t.hands)} mains</span></div>
            <div class="r">Session<b class="${cls(t.prize)}">${seur(A.profitOf(t))}</b></div>
            <div class="r">Cumul<b class="${cls(p.y)}">${seur(p.y)}</b></div>
            <div class="r">Sans rake<b style="color:#fbbf24">${seur(p.y2)}</b></div>`;
        },
      });
    } else {
      const byId = state.data.tournaments;
      const pts = A.bbCurve(state.data.series, files.map((t) => t.id));
      $("#cg-curve-title").textContent = "Gains en big blinds";
      $("#cg-curve-sub").textContent = `${numFmt.format(pts.hands || 0)} mains · ${bbTxt(pts.total || 0)}`;
      Charts.lineChart(host, pts, {
        fill: true,
        fmtY: (v) => numFmt.format(v),
        xTicks: (p, n) => dateTicks(p, n, (q) => local(byId[q.t])),
        tooltip: (p) => {
          if (p.t === null) return `<div class="t">Départ</div>`;
          const t = byId[p.t];
          return `<div class="t">Main n° ${numFmt.format(p.x)}</div><div class="r">${esc(t.name)}<span></span></div>
            <div class="r">Cumul<b class="${cls(p.y)}">${sbb(p.y)}</b></div>`;
        },
      });
    }

    const col = CG_COLS.find((c) => c.k === state.cg.sort.key) || CG_COLS[0];
    const dir = state.cg.sort.asc ? 1 : -1;
    const rows = pieces.slice().sort((a, b) => { const x = col.v(a), y = col.v(b); return (x < y ? -1 : x > y ? 1 : 0) * dir; });
    const shown = rows.slice(0, state.cg.limit), cols = colsShown("cg-table");
    const tbl = $("#cg-table");
    tbl.innerHTML = sortableHead(cols, state.cg.sort, (srt) => { state.cg.sort = srt; renderCash(); }, tbl) +
      `<tbody>${shown.map((t) => `<tr data-id="${t.id}">${colCells(cols, t)}</tr>`).join("") || `<tr><td class="l muted" colspan="${cols.length}">Aucune partie de cash pour ces filtres.</td></tr>`}</tbody>`;
    bindTournamentRows(tbl);
    const more = $("#cg-more");
    more.hidden = rows.length <= state.cg.limit;
    more.textContent = `Afficher plus (${numFmt.format(rows.length - shown.length)} restantes)`;
  }
  $("#cg-more").addEventListener("click", () => { state.cg.limit += 200; renderCash(); });
  $("#cg-curve-mode").addEventListener("click", (e) => {
    if (!e.target.dataset.v) return;
    state.cg.curve = e.target.dataset.v;
    localStorage.setItem("tracker.cgcurve", state.cg.curve);
    renderCash();
  });

  $("#tl-search").addEventListener("input", (e) => { state.tl.search = e.target.value; state.tl.limit = 150; update(); });
  $("#tl-more").addEventListener("click", () => { state.tl.limit += 300; update(); });
  $("#ss-more").addEventListener("click", () => { state.ss.limit += 100; update(); });

  // ---------------- calendrier ----------------
  const WD = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."];
  const WD_LONG = ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"];
  const wdIndex = (d) => (d.getDay() + 6) % 7;              // lundi = 0
  const calTip = document.createElement("div");
  calTip.className = "chart-tip cal-tip";
  document.body.appendChild(calTip);

  function renderCalendar(list) {
    const byDay = new Map();
    for (const t of list) {
      const k = A.ymd(local(t));
      if (!byDay.has(k)) byDay.set(k, []);
      byDay.get(k).push(t);
    }
    const years = [...new Set(list.map((t) => local(t).getFullYear()))].sort();
    if (state.cal !== "last" && !years.includes(Number(state.cal))) state.cal = "last";
    $("#cal-years").innerHTML = `<button data-v="last">12 mois</button>` + years.slice().reverse().map((y) => `<button data-v="${y}">${y}</button>`).join("");
    for (const b of $("#cal-years").children) b.classList.toggle("on", b.dataset.v === String(state.cal));

    let first, last;
    if (state.cal === "last") { last = new Date(); last.setHours(12, 0, 0, 0); first = new Date(last.getTime() - 364 * 86400000); }
    else { first = new Date(Number(state.cal), 0, 1, 12); last = new Date(Number(state.cal), 11, 31, 12); }
    const start = new Date(first.getTime() - wdIndex(first) * 86400000);

    // seuils de couleur : quartiles des |profit| des jours de la période
    const days = [];
    for (let d = new Date(first); d <= last; d = new Date(d.getTime() + 86400000)) {
      const k = A.ymd(d), ts = byDay.get(k);
      if (ts) days.push({ k, d: new Date(d), ts, s: A.summarize(ts) });
    }
    const mags = days.map((x) => Math.abs(x.s.profit)).filter((m) => m > 0).sort((a, b) => a - b);
    const q = (f) => mags[Math.min(mags.length - 1, Math.floor(f * mags.length))] || 0;
    const cuts = [q(0.25), q(0.5), q(0.75)];
    const level = (p) => { const m = Math.abs(p); return m <= cuts[0] ? 1 : m <= cuts[1] ? 2 : m <= cuts[2] ? 3 : 4; };
    const info = new Map(days.map((x) => [x.k, x]));

    let html = `<div class="cal"><div></div>` + WD.map((w, i) => `<div class="wd">${i % 2 === 0 ? w : ""}</div>`).join("");
    let lastMonth = -1;
    for (let w = new Date(start); w <= last; w = new Date(w.getTime() + 7 * 86400000)) {
      const inFirst = new Date(Math.max(w.getTime(), first.getTime()));
      const mo = inFirst.getMonth() !== lastMonth && inFirst.getDate() <= 7 ? MONTHS[inFirst.getMonth()] : "";
      if (mo) lastMonth = inFirst.getMonth();
      html += `<div class="mo">${mo}</div>`;
      for (let i = 0; i < 7; i++) {
        const d = new Date(w.getTime() + i * 86400000), k = A.ymd(d), x = info.get(k);
        if (d < first || d > last) { html += `<div class="d out"></div>`; continue; }
        const c = !x ? "" : x.s.profit > 0 ? "p w-" + level(x.s.profit) : x.s.profit < 0 ? "p l-" + level(x.s.profit) : "p z";
        html += `<div class="d ${c}" data-k="${k}"></div>`;
      }
    }
    $("#cal").innerHTML = html + "</div>";

    const won = days.filter((x) => x.s.profit > 0).length;
    let streak = 0, best = 0;
    for (const x of days) { streak = x.s.profit > 0 ? streak + 1 : 0; best = Math.max(best, streak); }
    const top = days.reduce((a, x) => (!a || x.s.profit > a.s.profit ? x : a), null);
    const bot = days.reduce((a, x) => (!a || x.s.profit < a.s.profit ? x : a), null);
    $("#cal-sub").innerHTML = days.length
      ? `${days.length} jours joués · <span class="up">${won} gagnants</span> (${pct(won / days.length, 0)}) · meilleur jour <span class="up">${seur(top.s.profit)}</span> (${shortDate(top.d)}) · pire <span class="down">${seur(bot.s.profit)}</span> (${shortDate(bot.d)}) · plus longue série gagnante : ${best} jour${best > 1 ? "s" : ""}`
      : "Aucune partie sur cette période";

    $("#cal").querySelectorAll(".d.p").forEach((el) => {
      const x = info.get(el.dataset.k);
      el.addEventListener("mouseenter", () => {
        calTip.innerHTML = `<div class="t">${WD_LONG[wdIndex(x.d)]} ${dateTxt(x.d)}</div>
          <div class="r">Parties<b>${x.s.n + x.s.cash}</b></div><div class="r">Mains<b>${numFmt.format(x.s.hands)}</b></div>
          <div class="r">Profit<b class="${cls(x.s.profit)}">${seur(x.s.profit)}</b></div>`;
        calTip.style.display = "block";
        const r = el.getBoundingClientRect();
        calTip.style.left = Math.min(window.innerWidth - calTip.offsetWidth - 8, r.left + 18) + "px";
        calTip.style.top = Math.max(8, r.top - calTip.offsetHeight - 6) + "px";
      });
      el.addEventListener("mouseleave", () => { calTip.style.display = "none"; });
      el.addEventListener("click", () => {
        calTip.style.display = "none";
        navigate(() => { Object.assign(state.f, { period: "custom", from: x.k, to: x.k }); go("tournaments"); });
        toast(`Parties du <b>${WD_LONG[wdIndex(x.d)].toLowerCase()} ${dateTxt(x.d)}</b> · Échap pour revenir au calendrier`, () => history.back());
      });
    });

    // par heure / par jour de la semaine
    const hourly = Array.from({ length: 24 }, (_, h) => ({ h, ts: [] }));
    const weekly = Array.from({ length: 7 }, (_, i) => ({ i, ts: [] }));
    for (const t of list) { const d = local(t); hourly[d.getHours()].ts.push(t); weekly[wdIndex(d)].ts.push(t); }
    const tipFor = (title, s) => `<div class="t">${title}</div><div class="r">Parties<b>${s.n + s.cash}</b></div>
      <div class="r">Profit<b class="${cls(s.profit)}">${seur(s.profit)}</b></div><div class="r">ROI<b class="${cls(s.roi)}">${spct(s.roi)}</b></div><div class="r">ITM<b>${pct(s.itmRate, 0)}</b></div>`;
    Charts.barChart($("#cal-hours"), hourly.map((x) => ({ y: A.summarize(x.ts).profit, s: A.summarize(x.ts), label: x.h % 3 === 0 ? x.h + "h" : "", h: x.h })), {
      height: 200, labelGap: 20, fmtY: (v) => eurFmt0.format(v),
      tooltip: (b) => tipFor(`${b.h}h – ${b.h + 1}h`, b.s),
    });
    Charts.barChart($("#cal-days"), weekly.map((x) => ({ y: A.summarize(x.ts).profit, s: A.summarize(x.ts), label: WD[x.i], i: x.i })), {
      height: 200, labelGap: 20, fmtY: (v) => eurFmt0.format(v),
      tooltip: (b) => tipFor(WD_LONG[b.i], b.s),
    });

    // tableau par tranche horaire
    const SLOTS = [[0, 6, "Nuit (0h – 6h)"], [6, 12, "Matin (6h – 12h)"], [12, 18, "Après-midi (12h – 18h)"], [18, 24, "Soirée (18h – 24h)"]];
    const rows = SLOTS.map(([a, b, lab]) => ({ lab, s: A.summarize(list.filter((t) => { const h = local(t).getHours(); return h >= a && h < b; })) }));
    $("#cal-table").innerHTML = `<thead><tr><th class="l">Tranche</th><th>Parties</th><th>Mains</th><th>Buy-ins</th><th>Profit</th><th>ROI</th><th>ITM</th><th>Profit / partie</th></tr></thead><tbody>` +
      rows.map(({ lab, s }) => `<tr><td class="l">${lab}</td><td>${numFmt.format(s.n + s.cash)}</td><td>${numFmt.format(s.hands)}</td><td>${s.n ? eur(s.buyin) : "—"}</td>
        <td class="${cls(s.profit)}">${seur(s.profit)}</td><td class="${cls(s.roi)}">${spct(s.roi)}</td><td>${pct(s.itmRate, 0)}</td>
        <td class="${cls(s.profit)}">${s.n + s.cash ? seur(s.profit / (s.n + s.cash)) : "—"}</td></tr>`).join("") + "</tbody>";
  }
  $("#cal-years").addEventListener("click", (e) => { if (e.target.dataset.v) { state.cal = e.target.dataset.v; localStorage.setItem("tracker.cal", state.cal); update(); } });

  // ---------------- export CSV ----------------
  function downloadCSV(name, header, rows) {
    const cell = (v) => {
      if (v === null || v === undefined) return "";
      if (typeof v === "number") return String(Math.round(v * 100) / 100).replace(".", ",");
      const s = String(v);
      return /[";\n]/.test(s) ? `"${s.replace(/"/g, '""')}"` : s;
    };
    const csv = "﻿" + [header, ...rows].map((r) => r.map(cell).join(";")).join("\r\n");   // ; et virgule : Excel français
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    a.download = name;
    document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 5000);
  }
  const stamp = () => A.ymd(new Date());
  $("#tl-csv").addEventListener("click", () => {
    const list = tournamentsOnly();
    const q = state.tl.search.trim().toLowerCase();
    const rows = (q ? list.filter((t) => t.name.toLowerCase().includes(q)) : list).slice().reverse();
    downloadCSV(`tournois-${stamp()}.csv`,
      ["Date", "Heure", "Salle", "Tournoi", "Type", "Devise", "Buy-in total", "Mes entrées", "Place", "Joueurs inscrits", "Entrées du tournoi", "Gains", "Bounties", "Profit (€)", "Mains", "Durée (min)", "Statut"],
      rows.map((t) => { const d = local(t); return [A.ymd(d), timeTxt(d), roomLabel(t.room), t.name, A.KINDS[t.kind], t.currency === "" ? "fictif" : t.currency || "EUR", t.buyin, t.entries || 1, t.place, t.players, t.field ? (t.field_exact ? t.field : "≈" + t.field) : null, t.prize, t.bounty, A.offMoney(t) ? null : A.profitOf(t), t.hands, Math.round(minutesOf(t)),
        { ok: "", bust: "sans résumé (éliminé)", unknown: "sans résumé (résultat inconnu)" }[t.status] || ""]; }));
  });
  $("#ss-csv").addEventListener("click", () => {
    const ss = A.sessions(A.filterTournaments(state.data.tournaments, state.f), 30).reverse();
    downloadCSV(`sessions-${stamp()}.csv`,
      ["Date", "Début", "Fin", "Durée (min)", "Parties", "Tables max", "Mains", "Buy-ins (€)", "Gains (€)", "Bounties (€)", "Profit (€)", "ROI (%)"],
      ss.map((s) => { const a = new Date(s.start), b = new Date(s.end); return [A.ymd(a), timeTxt(a), timeTxt(b), s.minutes, s.n + s.cash, s.tables, s.hands, s.buyin, s.prize, s.bounty, s.profit, s.roi === null ? null : s.roi * 100]; }));
  });

  // ---------------- index des mains + notes ----------------
  let handsLoading = null;
  function loadHands() {
    if (state.hands && state.hands.version === state.data.version) return Promise.resolve();
    if (handsLoading) return handsLoading;
    handsLoading = Promise.all([fetch("/api/hands").then((r) => r.json()), fetch("/api/notes").then((r) => r.json())]).then(([ix, notes]) => {
      const C = ix.cols;
      const rows = ix.rows.map((r) => { const o = {}; C.forEach((c, i) => { o[c] = r[i]; }); return o; });
      rows.version = ix.version;
      state.hands = rows;
      state.notes = notes;
      handsLoading = null;
    });
    return handsLoading;
  }
  const PRESET_TAGS = ["À revoir", "Erreur", "Bonne décision", "Cooler", "Bad beat", "Bluff", "Hero call", "Push/fold"];
  const allTags = () => { const s = new Set(PRESET_TAGS); Object.values(state.notes || {}).forEach((n) => n.tags.forEach((t) => s.add(t))); return [...s]; };

  // ---------------- recherche de mains ----------------
  const HF_POS = ["BTN", "SB", "BB", "CO", "MP", "UTG+1", "UTG"];
  const HF_PFX = ["Fold", "Open", "Open tapis", "Limp", "Call", "Call tapis", "Relance", "Relance tapis", "Check", "Walk"];
  const blankHF = () => ({ pos: [], pfx: [], range: "", effMin: "", effMax: "", players: "", allin: "", sd: "", result: "", tag: "" });
  state.hf = Object.assign(blankHF(), JSON.parse(localStorage.getItem("tracker.hf") || "{}"));
  state.hl = { sort: { key: "time", asc: false }, limit: 200 };

  function chipGroup(host, values, selected, onToggle) {
    host.innerHTML = values.map((v) => `<span class="chip${selected.includes(v) ? " on" : ""}" data-v="${esc(v)}">${esc(v)}</span>`).join("");
    host.querySelectorAll(".chip").forEach((c) => c.addEventListener("click", () => onToggle(c.dataset.v)));
  }
  const toggleIn = (arr, v) => (arr.includes(v) ? arr.filter((x) => x !== v) : arr.concat(v));

  function filteredHands(list) {
    const f = state.hf, ids = new Set(list.map((t) => t.id));
    const rg = f.range.trim() ? A.parseRange(f.range) : null;
    $("#hf-range").classList.toggle("bad", !!(rg && rg.bad.length));
    const emin = f.effMin === "" ? -1 : Number(f.effMin), emax = f.effMax === "" ? 1e9 : Number(f.effMax);
    return state.hands.filter((h) => {
      if (!ids.has(h.t)) return false;
      if (f.pos.length && !f.pos.includes(h.pos)) return false;
      if (f.pfx.length && !f.pfx.includes(h.pfx)) return false;
      if (rg && rg.set.size && !rg.set.has(h.hc)) return false;
      if (h.eff_bb < emin || h.eff_bb > emax) return false;
      if (f.players && (f.players === "4" ? h.players < 4 : h.players !== Number(f.players))) return false;
      if (f.allin === "any" && !h.allin) return false;
      if (f.allin === "PREFLOP" && h.allin !== "PREFLOP") return false;
      if (f.allin === "post" && !(h.allin && h.allin !== "PREFLOP")) return false;
      if (f.sd !== "" && h.sd !== Number(f.sd)) return false;
      if (f.result === "won" && !(h.net_bb > 0)) return false;
      if (f.result === "lost" && !(h.net_bb < 0)) return false;
      if (f.result === "big" && !(Math.abs(h.net_bb) >= 10)) return false;
      if (f.tag) {
        const n = state.notes[h.hid];
        if (f.tag === "__note" ? !(n && n.note) : !(n && n.tags.includes(f.tag))) return false;
      }
      return true;
    });
  }

  function handCardsHtml(c, cls2) {
    const cs = c ? c.match(/../g) : [];
    return cs.length ? `<span class="cards">${cs.map(cardHtml).join("")}</span>` : `<span class="dim">—</span>`;
  }
  const pfxHtml = (p) => `<span class="act ${/tapis/.test(p) ? "allin" : /Open|Relance/.test(p) ? "aggr" : ""}">${esc(p)}</span>`;
  const bbTxt = (x) => `${x > 0 ? "+" : x < 0 ? "−" : ""}${numFmt.format(Math.round(Math.abs(x) * 10) / 10)} BB`;

  async function renderHands(list) {
    if (!state.hands || state.hands.version !== state.data.version) {
      $("#hl-sub").textContent = "Chargement de l'index des mains…";
      await loadHands();
      if (state.current !== "hands") return;
    }
    const f = state.hf;
    localStorage.setItem("tracker.hf", JSON.stringify(f));
    chipGroup($("#hf-pos"), HF_POS, f.pos, (v) => { f.pos = toggleIn(f.pos, v); state.hl.limit = 200; update(); });
    chipGroup($("#hf-pfx"), HF_PFX, f.pfx, (v) => { f.pfx = toggleIn(f.pfx, v); state.hl.limit = 200; update(); });
    for (const k of ["players", "allin", "sd", "result"]) $("#hf-" + k).value = f[k];
    if (document.activeElement !== $("#hf-range")) $("#hf-range").value = f.range;
    $("#hf-effmin").value = f.effMin; $("#hf-effmax").value = f.effMax;
    const tags = allTags();
    $("#hf-tag").innerHTML = `<option value="">Tags : tous</option><option value="__note">Avec une note</option>` + tags.map((t) => `<option${t === f.tag ? " selected" : ""}>${esc(t)}</option>`).join("");
    $("#hf-tag").value = f.tag;

    const rows = filteredHands(list);
    const key = state.hl.sort.key, dir = state.hl.sort.asc ? 1 : -1;
    const val = { time: (h) => h.time, net: (h) => h.net_bb, eff: (h) => h.eff_bb }[key];
    rows.sort((a, b) => (val(a) < val(b) ? -1 : val(a) > val(b) ? 1 : 0) * dir);
    state.hl.rows = rows;
    const tot = rows.reduce((a, h) => a + h.net_bb, 0), won = rows.filter((h) => h.net_bb > 0).length;
    $("#hl-sub").innerHTML = `${numFmt.format(rows.length)} mains · <span class="${cls(tot)}">${bbTxt(tot)}</span>` +
      (rows.length ? ` · <span class="${cls(tot)}">${bbTxt((100 * tot) / rows.length).replace(" BB", "")} BB/100</span> · ${pct(won / rows.length, 0)} gagnées` : "") + " · clique sur une main pour la rejouer";
    const shown = rows.slice(0, state.hl.limit), T = state.data.tournaments;
    const th = (k, t, l) => `<th class="${l ? "l " : ""}${k && key === k ? "sorted" + (state.hl.sort.asc ? " asc" : "") : ""}"${k ? ` data-k="${k}"` : ""}>${t}</th>`;
    $("#hl-table").innerHTML = `<thead><tr>${th("time", "Date", 1)}${th("", "Tournoi", 1)}${th("", "Pos.", 1)}${th("", "Cartes", 1)}${th("eff", "Stack eff.")}${th("", "Préflop", 1)}${th("", "Postflop", 1)}${th("net", "Résultat")}${th("", "Tags", 1)}</tr></thead><tbody>` +
      shown.map((h, i) => {
        const d = A.utc(h.time), t = T[h.t], n = state.notes[h.hid];
        const post = h.post ? h.post.split("/").map((a) => actsHtml(a, false)).filter(Boolean).join('<span class="dim"> · </span>') : "";
        return `<tr data-i="${i}" data-hand="${h.t}.${h.n}"><td class="l">${shortDate(d)} <span class="dim">${timeTxt(d)}</span></td>
          <td class="l"><span class="nm">${esc(t.name)}</span> <span class="dim">#${h.n}</span></td><td class="l">${esc(h.pos)}</td>
          <td class="l">${handCardsHtml(h.cards)}</td><td>${numFmt.format(h.eff_bb)} <span class="dim">BB</span></td>
          <td class="l">${pfxHtml(h.pfx)}</td><td class="l">${post || '<span class="dim">—</span>'}</td>
          <td class="${cls(h.net_bb)}">${bbTxt(h.net_bb)}${evOf(h.hid) ? `<span class="evline" title="Équité au tapis ${pct(evOf(h.hid)[1], 0)}">EV ${bbTxt(h.net_bb + evOf(h.hid)[0])}</span>` : ""}</td>
          <td class="l">${n ? n.tags.map((x) => `<span class="tagmini">${esc(x)}</span>`).join("") + (n.note ? `<span class="notemark" title="${esc(n.note)}">✎</span>` : "") : ""}</td></tr>`;
      }).join("") + (rows.length ? "" : `<tr><td class="l muted" colspan="9">Aucune main pour ces critères.</td></tr>`) + "</tbody>";
    $("#hl-table").querySelectorAll("th[data-k]").forEach((x) => x.addEventListener("click", () => {
      const k = x.dataset.k;
      state.hl.sort = { key: k, asc: state.hl.sort.key === k ? !state.hl.sort.asc : false };
      renderHands(list);
    }));
    $("#hl-table").querySelectorAll("tr[data-i]").forEach((tr) => tr.addEventListener("click", () => {
      const i = Number(tr.dataset.i);
      openReplayer(rows[i].t, rows[i].n, rows.map((h) => [h.t, h.n]), i, "Recherche");
    }));
    $("#hl-more").hidden = rows.length <= state.hl.limit;
    $("#hl-more").textContent = `Afficher plus (${numFmt.format(rows.length - shown.length)} restantes)`;
    syncPlaying(false);
  }
  for (const k of ["players", "allin", "sd", "result", "tag"]) $("#hf-" + k).addEventListener("change", (e) => { state.hf[k] = e.target.value; state.hl.limit = 200; update(); });
  let rangeTimer = null;
  $("#hf-range").addEventListener("input", (e) => { clearTimeout(rangeTimer); rangeTimer = setTimeout(() => { state.hf.range = e.target.value; update(); }, 250); });
  $("#hf-effmin").addEventListener("change", (e) => { state.hf.effMin = e.target.value; update(); });
  $("#hf-effmax").addEventListener("change", (e) => { state.hf.effMax = e.target.value; update(); });
  $("#hf-reset").addEventListener("click", () => { state.hf = blankHF(); update(); });
  $("#hl-more").addEventListener("click", () => { state.hl.limit += 300; update(); });

  // ---------------- replayer ----------------
  state.rp = { data: null, step: 0, ctx: [], idx: 0, unit: localStorage.getItem("tracker.rpunit") || "bb", reveal: localStorage.getItem("tracker.rpreveal") === "1", wide: localStorage.getItem("tracker.rpwide") === "1", side: localStorage.getItem("tracker.rpside") || "log", timer: null, label: "", open: false };

  /* Le replayer est un panneau à droite, ouvert par-dessus la page : la liste reste visible et suit la main affichée. */
  const drawerOpen = () => state.rp.open;
  function showDrawer() {
    state.rp.open = true;
    $("#drawer").hidden = false;
    document.body.classList.add("rp-open");
  }
  function closeDrawer() {
    if (!state.rp.open) return;
    stopPlay();
    state.rp.open = false;
    $("#drawer").hidden = true;
    document.body.classList.remove("rp-open");
    document.querySelectorAll("tr.playing").forEach((x) => x.classList.remove("playing"));
  }
  // fermer = revenir à l'entrée d'avant si c'est la même page sans panneau, sinon remplacer l'entrée courante
  function closeDrawerNav() {
    const prev = hist.idx > 0 && hist.titles[hist.idx - 1];
    const cur = hist.titles[hist.idx] || "";
    if (prev && cur.startsWith(prev + " · main")) history.back();
    else navigate(() => closeDrawer(), true);
  }
  /* Surligne dans la liste visible la main ouverte ; scroll=true la ramène à l'écran si besoin. */
  function syncPlaying(scroll) {
    document.querySelectorAll("tr.playing").forEach((x) => x.classList.remove("playing"));
    if (!drawerOpen()) return;
    const key = `${state.rp.t}.${state.rp.n}`;
    let tr = document.querySelector(`.view:not([hidden]) tr[data-hand="${key}"]`);
    if (!tr && scroll && state.current === "hands" && state.hl.rows && state.rp.idx >= state.hl.limit) {
      state.hl.limit = state.rp.idx + 100;                         // main plus bas que la partie affichée : on l'affiche
      Promise.resolve(update()).then(() => syncPlaying(true));
      return;
    }
    if (!tr) return;
    tr.classList.add("playing");
    if (scroll) {
      const r = tr.getBoundingClientRect(), top = $(".topbar").getBoundingClientRect().bottom;
      if (r.top < top + 8 || r.bottom > window.innerHeight - 8) tr.scrollIntoView({ block: "center", behavior: "smooth" });
    }
  }

  // largeur du panneau : poignée sur le bord gauche, mémorisée
  // panneau ouvert : la barre de gauche est réduite à 62 px ; on laisse au moins 420 px à la page (liste des mains)
  const clampDW = (w) => Math.round(Math.max(460, Math.min(window.innerWidth - 62 - 420, w)));
  const setDW = (w) => document.documentElement.style.setProperty("--dw", clampDW(w) + "px");
  const defaultDW = () => Math.min(1100, window.innerWidth * 0.6);     // première ouverture : table bien visible
  setDW(Number(localStorage.getItem("tracker.dw")) || defaultDW());
  window.addEventListener("resize", () => setDW(parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--dw"))));
  $("#dr-resize").addEventListener("mousedown", (e) => {
    e.preventDefault();
    const h = $("#dr-resize");
    h.classList.add("drag");
    document.body.style.cursor = "col-resize";
    const move = (ev) => setDW(window.innerWidth - ev.clientX);
    const up = () => {
      h.classList.remove("drag"); document.body.style.cursor = "";
      window.removeEventListener("mousemove", move); window.removeEventListener("mouseup", up);
      localStorage.setItem("tracker.dw", parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--dw")));
    };
    window.addEventListener("mousemove", move); window.addEventListener("mouseup", up);
  });
  $("#dr-resize").addEventListener("dblclick", () => { localStorage.removeItem("tracker.dw"); setDW(defaultDW()); });
  /* Panneau normal : la table prend toute la hauteur que laissent l'en-tête, les contrôles et la carte « Tags et note »
     (mesurés, au lieu d'une réserve fixe prudente qui la rendait petite) ; les colonnes du bas gardent 200 px au moins (min-height de .dr-cols).
     Plein écran : réglé en CSS (voir app.css). */
  function fitFelt() {
    const felt = $("#rp-felt"), dr = $("#drawer");
    if (!felt || !state.rp.open || state.rp.wide || dr.hidden) { if (felt) felt.style.maxWidth = ""; return; }
    const area = felt.parentElement, cs = getComputedStyle(area);
    const tags = $("#rp-note").closest(".card"), tagsH = $("#rp-note").getBoundingClientRect().bottom - tags.getBoundingClientRect().top
      + parseFloat(getComputedStyle(tags).paddingBottom) + 1;
    const twoCols = getComputedStyle($(".dr-cols")).gridTemplateColumns.split(" ").length > 1;
    const colsH = twoCols ? Math.max(tagsH, 200) : tagsH + 14 + 200;       // une colonne : actions puis tags l'un sous l'autre
    const ctrl = $(".rp-controls"), ctrlH = ctrl.getBoundingClientRect().height + parseFloat(getComputedStyle(ctrl).marginTop);
    const body = $(".dr-body"), bodyPad = parseFloat(getComputedStyle(body).paddingBottom);
    const free = dr.clientHeight - $(".dr-head").getBoundingClientRect().height - ctrlH - colsH - 14 - bodyPad
      - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom) - 2;
    felt.style.maxWidth = Math.max(300, Math.floor(free * 2.05)) + "px";
    const over = dr.scrollHeight - dr.clientHeight;          // vérification : s'il dépasse encore (mesure imparfaite), on réduit d'autant
    if (over > 0) felt.style.maxWidth = Math.max(300, Math.floor((free - over) * 2.05)) + "px";
  }
  new ResizeObserver(() => { if (state.rp.open && state.rp.data) { fitFelt(); separateBets($("#rp-felt")); } }).observe($("#drawer"));

  async function openReplayer(t, n, ctx, idx, label) {
    stopPlay();
    const rp = state.rp;
    if (!ctx && rp.ctx.some((x) => x[0] === t && x[1] === n)) { ctx = rp.ctx; label = label || rp.label; }   // retour / avancer : on garde la liste
    rp.ctx = ctx || [[t, n]];
    rp.idx = idx === undefined ? Math.max(0, rp.ctx.findIndex((x) => x[0] === t && x[1] === n)) : idx;
    rp.label = label || "";
    if (drawerOpen() && !hist.applying) {
      // autre main avec le panneau ouvert : on remplace l'entrée, une seule écriture par rafale (touche ↓ maintenue)
      rp.t = t; rp.n = n;
      clearTimeout(openReplayer.timer);
      openReplayer.timer = setTimeout(() => { remember(); renderBack(); }, 300);
    } else navigate(() => { rp.t = t; rp.n = n; showDrawer(); }, false, true);
    syncPlaying(true);
    const data = await replayData(t, n);
    if (rp.t !== t || rp.n !== n || !rp.open || !data) return;     // une autre main a été demandée entre-temps
    rp.data = data;
    rp.step = 0;
    if (!state.notes) await loadHands();
    renderReplayer();
    loadEquities(t, n, data);
    for (const d of [1, -1, 2]) {                                   // mains voisines préchargées : défilement rapide fluide
      const x = rp.ctx[rp.idx + d];
      if (x) replayData(x[0], x[1]);
    }
  }
  /* Données du replayer, gardées en mémoire (une main ne change pas). Envoyées sans les équités, qui coûtent 50 à
     150 ms par main avec cartes montrées (plus sur un PC moins rapide) : la main s'affiche tout de suite. */
  const RP_CACHE = new Map();
  function replayData(t, n) {
    const key = `${t}.${n}`;
    if (!RP_CACHE.has(key)) {
      RP_CACHE.set(key, fetch(`/api/replay?id=${t}&n=${n}&eq=0`).then((r) => r.json()).then((data) => {
        if (!data || !data.steps) { RP_CACHE.delete(key); return null; }
        // la main commence une fois les antes et blindes posées : l'état « Début de la main » d'avant est retiré
        data.cut = data.steps.length > 1 && data.steps[0].street === "Début" ? 1 : 0;
        if (data.cut) data.steps = data.steps.slice(1);
        return data;
      }).catch(() => { RP_CACHE.delete(key); return null; }));
      if (RP_CACHE.size > 300) RP_CACHE.delete(RP_CACHE.keys().next().value);
    }
    return RP_CACHE.get(key);
  }
  /* Équités par étape : demandées seulement si on reste sur la main (pas pendant un défilement rapide), une fois par main */
  function loadEquities(t, n, data) {
    if (data.eqDone) return;
    const known = new Set();                         // joueurs dont les cartes sont connues à un moment de la main
    for (const st of data.steps) for (const [nm, pl] of Object.entries(st.players)) if (pl.cards && pl.cards.length) known.add(nm);
    if (known.size < 2) { data.eqDone = true; return; }      // pas d'abattage : aucune équité à calculer
    clearTimeout(loadEquities.timer);
    loadEquities.timer = setTimeout(async () => {
      const rp = state.rp;
      if (rp.t !== t || rp.n !== n || !rp.open) return;
      try {
        const r = await (await fetch(`/api/replay-eq?id=${t}&n=${n}`)).json();
        if (!r.eq) return;
        r.eq.slice(data.cut).forEach((e, i) => { if (e && data.steps[i]) data.steps[i].eq = e; });
        data.eqDone = true;
        if (rp.t === t && rp.n === n && rp.open && rp.data === data) renderReplayer();     // sans animation : même étape
      } catch (e) { /* serveur occupé : pas d'équités pour cette main */ }
    }, 150);
  }

  const SUIT = { s: "♠", h: "♥", d: "♦", c: "♣" };
  const pcHtml = (c, small) => (c ? `<span class="pc ${c[1]}${small ? " small" : ""}">${c[0] === "T" ? "10" : c[0]}<i>${SUIT[c[1]]}</i></span>` : `<span class="pc back${small ? " small" : ""}"></span>`);

  // ---------------- jetons du replayer ----------------
  /* Valeurs et couleurs des jetons (couleurs de casino classiques). En cash, les montants sont en centimes. */
  const DENOMS = [1, 5, 25, 100, 500, 1000, 5000, 25000, 100000, 500000, 1e6, 5e6, 25e6, 1e8];
  const CHIP_COL = { 1: ["#f1f5f9", "#2563eb"], 5: ["#dc2626", "#fee2e2"], 25: ["#15803d", "#dcfce7"], 100: ["#1f2937", "#e5e7eb"],
    500: ["#7c3aed", "#ede9fe"], 1000: ["#eab308", "#422006"], 5000: ["#ea580c", "#ffedd5"], 25000: ["#db2777", "#fce7f3"],
    100000: ["#0284c7", "#e0f2fe"], 500000: ["#0f766e", "#ccfbf1"], 1e6: ["#92400e", "#fde68a"], 5e6: ["#475569", "#f1f5f9"],
    25e6: ["#be123c", "#ffe4e6"], 1e8: ["#111827", "#fbbf24"] };
  /* Montant -> jetons par valeur [{den, n}] (plus grosse valeur d'abord), décomposition exacte jusqu'au jeton de 1.
     Le montant exact reste aussi écrit à côté. */
  function chipStacks(x, bb) {
    const scale = Number.isInteger(x) && Number.isInteger(bb) && bb >= 1 ? 1 : 100;        // cash en € : centimes
    let v = Math.round(x * scale);
    // tous les jetons jusqu'à 1 : la pile représente le montant exact
    const dens = DENOMS.slice().reverse();
    const out = [];
    for (const dn of dens) {
      const n = Math.floor(v / dn);
      if (n > 0) { out.push({ den: dn, n, scale }); v -= n * dn; }
    }
    if (!out.length && x > 0) out.push({ den: dens[dens.length - 1], n: 1, scale });
    return out;
  }
  /* Jetons -> 3 piles au plus (choix de l'utilisateur, 2026-12-04) : une pile peut mélanger plusieurs valeurs voisines
     (plus gros jeton sur le dessus). Découpage qui équilibre la hauteur des piles ; 10 jetons dessinés au plus par pile,
     au moins un de chaque valeur (le détail exact est dans l'infobulle). */
  const MAX_PILES = 3, MAX_CHIPS = 10;
  function groupStacks(st) {
    const h = st.map((s) => Math.min(s.n, MAX_CHIPS));
    const sum = (a, b) => h.slice(a, b).reduce((t, x) => t + x, 0);
    const k = st.length;
    if (k <= MAX_PILES) return st.map((s) => [s]);
    let best = null;
    for (let i = 1; i < k - 1; i++) for (let j = i + 1; j < k; j++) {
      const cost = Math.max(sum(0, i), sum(i, j), sum(j, k));
      if (!best || cost < best.cost) best = { cost, i, j };
    }
    return [st.slice(0, best.i), st.slice(best.i, best.j), st.slice(best.j)];
  }
  function visibleChips(group) {     // nombre de jetons dessinés par valeur, MAX_CHIPS au total au plus
    const v = group.map((s) => Math.min(s.n, MAX_CHIPS));
    while (v.reduce((t, x) => t + x, 0) > MAX_CHIPS) {
      const i = v.indexOf(Math.max(...v));
      if (v[i] <= 1) break;
      v[i]--;
    }
    return v;
  }
  const denTxt = (s) => (s.scale === 100 ? (s.den >= 100 ? `${s.den / 100} €` : `${s.den} c`) : numFmt.format(s.den));
  /* Valeur écrite sur le jeton : 25, 500, 1K, 25K, 1M… (cash : 5c, 1€, 25€) */
  const chipLabel = (s) => {
    if (s.scale === 100) return s.den >= 100 ? `${s.den / 100}€` : `${s.den}c`;
    const v = s.den;
    return v >= 1e6 ? `${v / 1e6}M` : v >= 1000 ? `${v / 1000}K` : String(v);
  };
  function pileHtml(x, bb) {
    const st = chipStacks(x, bb);
    const tip = st.map((s) => `${s.n} × ${denTxt(s)}`).join(" + ");
    return `<span class="pile" title="Jetons : ${esc(tip)}">` + groupStacks(st).map((group) => {
      const vis = visibleChips(group), chips = [];
      // de bas en haut : petites valeurs en bas, plus gros jeton sur le dessus (choix de l'utilisateur, 2026-12-04)
      for (let g = group.length - 1; g >= 0; g--) for (let i = 0; i < vis[g]; i++) chips.push(group[g]);
      const n = chips.length;
      return `<span class="stack" style="height:${13 + (n - 1) * 3.2}px">` + chips.map((s, i) => {
        const [c, e] = CHIP_COL[s.den] || ["#64748b", "#fff"];
        return `<i class="ck" style="--c:${c};--e:${e};bottom:${i * 3.2}px">${i === n - 1 ? `<b>${chipLabel(s)}</b>` : ""}</i>`;
      }).join("") + "</span>";
    }).join("") + "</span>";
  }
  /* Animation entre deux étapes consécutives : jetons misés (joueur -> table), ramassés (table -> pot),
     rendus (table -> joueur) et gagnés (pot -> joueur). */
  const FLY_MS = 420;
  /* Mises qui se chevauchent (ex. deux joueurs voisins en bas de la table, grosse mise avec 3 piles et son montant) :
     une fois la table dessinée, on mesure la place réelle de chaque mise et on écarte celles qui se touchent entre elles,
     ou qui touchent le board, le pot ou un siège, juste ce qu'il faut (décalage CSS translate, en px). */
  function separateBets(felt) {
    const bets = [...felt.querySelectorAll(".bet")];
    if (!bets.length) return;
    const GAP = 6;
    const fixed = [...felt.querySelectorAll(".boardrow > *, .pot-row > *:not(.empty), .seat .box, .seat .cards2")].map((e) => e.getBoundingClientRect());
    const off = bets.map(() => [0, 0]);
    const apply = () => bets.forEach((b, i) => { b.style.translate = off[i][0] || off[i][1] ? `${off[i][0]}px ${off[i][1]}px` : ""; });
    const push = (i, r, o, share) => {           // écarte la mise i du rectangle o (share : part du déplacement pour i)
      const ox = Math.min(r.right, o.right) - Math.max(r.left, o.left) + GAP, oy = Math.min(r.bottom, o.bottom) - Math.max(r.top, o.top) + GAP;
      if (ox <= GAP || oy <= GAP) return false;
      const cx = (r.left + r.right - o.left - o.right) / 2, cy = (r.top + r.bottom - o.top - o.bottom) / 2;
      if (ox < oy) off[i][0] += (cx >= 0 ? 1 : -1) * ox * share;      // le plus court des deux : horizontal ou vertical
      else off[i][1] += (cy >= 0 ? 1 : -1) * oy * share;
      return true;
    };
    for (let it = 0; it < 8; it++) {
      const rs = bets.map((b) => b.getBoundingClientRect());
      let moved = false;
      for (let i = 0; i < bets.length; i++) {
        for (let j = i + 1; j < bets.length; j++) {
          const a = push(i, rs[i], rs[j], 0.5);
          if (a) push(j, rs[j], rs[i], 0.5);
          moved = moved || a;
        }
        for (const o of fixed) moved = push(i, rs[i], o, 1) || moved;
      }
      if (!moved) break;
      apply();
    }
  }
  // centre réel d'une mise (après un éventuel écartement), sinon sa place prévue
  const betCenter = (felt, el, fallback) => {
    const p = el && el.querySelector(".pile");
    if (!p) return fallback;
    const r = p.getBoundingClientRect(), fr = felt.getBoundingClientRect();
    return [r.left + r.width / 2 - fr.left, r.top + r.height / 2 - fr.top];
  };
  function animateChips(felt, prev, cur, geo, bb) {
    if (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const fr = felt.getBoundingClientRect();
    const pct = ([x, y]) => [(x / 100) * fr.width, (y / 100) * fr.height];
    const potEl = felt.querySelector(".pot-pile");
    const potXY = () => { if (!potEl) return pct([50, 60]); const r = potEl.getBoundingClientRect(); return [r.left + r.width / 2 - fr.left, r.top + r.height / 2 - fr.top]; };
    const fly = (from, to, amount, hide) => {
      if (amount <= 0) return;
      const f = document.createElement("div");
      f.className = "fly";
      f.innerHTML = pileHtml(amount, bb);
      f.style.left = from[0] + "px"; f.style.top = from[1] + "px";
      felt.appendChild(f);
      if (hide) hide.classList.add("arriving");
      requestAnimationFrame(() => requestAnimationFrame(() => { f.style.left = to[0] + "px"; f.style.top = to[1] + "px"; }));
      setTimeout(() => { f.remove(); if (hide) hide.classList.remove("arriving"); }, FLY_MS + 40);
    };
    let swept = false;
    for (const name of Object.keys(geo)) {
      const a = prev.players[name], b = cur.players[name], g = geo[name];
      if (!a || !b) continue;
      const betEl = felt.querySelector(`.bet[data-i="${g.i}"]`);
      const wins = b.won > a.won + 1e-9;
      if (b.bet > a.bet + 1e-9) fly(pct(g.seat), betCenter(felt, betEl, pct(g.bet)), b.bet - a.bet, betEl);   // mise
      else if (b.bet < a.bet - 1e-9 && b.stack > a.stack + 1e-9 && !wins) fly(pct(g.bet), pct(g.seat), a.bet - b.bet); // rendue
      else if (b.bet < a.bet - 1e-9) { fly(pct(g.bet), potXY(), a.bet - b.bet, potEl); swept = true; }    // au pot
      if (wins) fly(potXY(), betCenter(felt, betEl, pct(g.bet)), b.won - a.won, betEl);                   // gagnés : devant le gagnant
    }
    return swept;
  }

  // plaque du joueur : stack en BB ou en jetons selon le bouton « BB », sans les jetons gagnés pas encore rangés
  const TARGET_SVG = `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="7"/><circle cx="12" cy="12" r="2.2" class="dot"/><path d="M12 1.5v5M12 17.5v5M1.5 12h5M17.5 12h5"/></svg>`;
  function stackTxt(p, d, unit) {
    const left = p.stack - (p.won || 0);
    if (p.allin && left <= 0 && !p.won) return `<span class="allin-txt">Tapis</span>`;
    // une seule unité, celle du bouton « BB » : big blinds (allumé) ou jetons (éteint)
    if (unit === "bb") return `${numFmt.format(Math.round((left / d.bb) * 10) / 10)} BB`;
    return Number.isInteger(d.bb) ? numFmt.format(Math.round(left)) : numFmt.format(Math.round(left * 100) / 100);
  }

  const PLAY_SVG = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 5.5v13l11-6.5z"/></svg>`;
  const PAUSE_SVG = `<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6.5" y="5" width="4" height="14" rx="1"/><rect x="13.5" y="5" width="4" height="14" rx="1"/></svg>`;
  function renderReplayer() {
    const rp = state.rp, d = rp.data;
    if (!d || !rp.open) return;
    const animFrom = rp.anim ? d.steps[rp.step - 1] : null;      // étape d'avant, si on avance d'une seule action
    rp.anim = false;
    const t = state.data.tournaments[rp.t], st = d.steps[rp.step];
    const amt = (x) => (rp.unit === "bb" ? `${numFmt.format(Math.round((x / d.bb) * 10) / 10)} BB` : numFmt.format(Math.round(x * 100) / 100));
    const tm = A.utc(d.time);
    $("#rp-title").innerHTML = `<a class="link" id="rp-tlink" title="Ouvrir la fiche du tournoi">${esc(t.name)}</a> <span class="dim">· main ${rp.n}</span> <span class="${cls(d.net)}">${bbTxt(d.net / d.bb)}</span>`;
    $("#rp-tlink").addEventListener("click", () => openTournament(rp.t));
    const ev = evOf(d.hid);
    $("#rp-meta").innerHTML = `Niveau ${esc(d.level)} · ${numFmt.format(d.sb)}/${numFmt.format(d.bb)}${d.ante ? ` (${numFmt.format(d.ante)})` : ""} · ${tm ? dateTxt(tm) + " " + timeTxt(tm) : ""}` +
      (ev ? ` <span class="rp-eq">· équité au tapis ${pct(ev[1], 1)} · EV ${bbTxt(d.net / d.bb + ev[0])}</span>` : "");
    $("#rp-pos").textContent = rp.ctx.length > 1 ? `${numFmt.format(rp.idx + 1)} / ${numFmt.format(rp.ctx.length)}` : "";
    $("#rp-pos").title = rp.label ? `Position dans la liste « ${rp.label} »` : "";
    $("#rp-prev-hand").hidden = $("#rp-next-hand").hidden = rp.ctx.length <= 1;
    $("#rp-prev-hand").disabled = rp.idx <= 0;
    $("#rp-next-hand").disabled = rp.idx >= rp.ctx.length - 1;
    $("#rp-unit").classList.toggle("on", rp.unit === "bb");
    $("#rp-unit").setAttribute("aria-pressed", rp.unit === "bb" ? "true" : "false");
    $("#rp-reveal").classList.toggle("on", rp.reveal);
    $("#rp-reveal").setAttribute("aria-pressed", rp.reveal ? "true" : "false");
    // cartes connues de chaque joueur (montrées à un moment de la main) : affichables dès le début (option « Cartes visibles »)
    const known = {};
    for (const s of d.steps) for (const [nm, pl] of Object.entries(s.players)) if (pl.cards && pl.cards.length) known[nm] = pl.cards;
    // équités affichées seulement si toutes les mains en jeu sont visibles (sinon on devinerait les cartes cachées)
    const eqOn = !!st.eq && Object.keys(st.eq).every((n) => st.players[n].cards.length || (rp.reveal && known[n]));

    // table
    const max = Math.max(d.max_seats || 0, ...d.seats.map((s) => s.seat), d.seats.length);
    const heroSeat = (d.seats.find((s) => s.name === d.hero) || d.seats[0]).seat;
    const ang = (seat) => ((90 + (((seat - heroSeat + max) % max) * 360) / max) * Math.PI) / 180;
    let html = "";
    const geo = {};                                   // positions (en %) du siège et de la mise de chaque joueur
    d.seats.forEach((s, i) => {
      const a = ang(s.seat), c = Math.cos(a), sn = Math.sin(a);
      // mise : devant le joueur, entre lui et le centre (le tableau et le pot tiennent sur une ligne au milieu)
      // côtés : bord extérieur de la pile près du joueur, à distance verticale de la ligne du pot
      const bet = Math.abs(c) > 0.35
        ? [50 + 38 * c, Math.abs(sn) < 0.2 ? 36 : 50 + 44 * sn]
        : [50 + 30 * c, 50 + 26 * sn];
      geo[s.name] = { i, seat: [50 + 52 * c, 50 + 58 * sn], bet };
    });
    for (const s of d.seats) {
      const p = st.players[s.name], a = ang(s.seat), c = Math.cos(a), sn = Math.sin(a);
      const x = 50 + 52 * c, y = 50 + 58 * sn;
      const early = !p.folded && !p.cards.length && rp.reveal && known[s.name];       // pas encore montrées à ce moment de la main
      let cards = p.folded ? "" : p.cards.length ? p.cards.map((cd) => pcHtml(cd)).join("") : early ? known[s.name].map((cd) => pcHtml(cd)).join("") : pcHtml(null) + pcHtml(null);
      // équité de la main (toutes les mains en jeu connues, voir add_step_equities) : seulement si ses cartes sont affichées
      if (eqOn && st.eq[s.name] !== undefined) {
        const e = st.eq[s.name], best = e === Math.max(...Object.values(st.eq));
        cards += `<span class="eqp${best ? " best" : ""}" title="Équité de cette main face aux autres mains en jeu, sur ce board">${pct(e, e > 0 && e < 1 ? 1 : 0)}</span>`;
      }
      const klass = ["seat", sn < -0.2 ? "top" : "", s.name === d.hero ? "hero" : "", st.actor === s.name ? "actor" : "", p.folded ? "folded" : "", p.allin ? "allin" : ""].join(" ");
      html += `<div class="${klass}" style="left:${x}%;top:${y}%">
        ${sn < -0.2 ? "" : `<div class="cards2${early ? " early" : ""}">${cards}</div>`}
        <div class="box">${d.positions[s.name] ? `<div class="pos">${esc(d.positions[s.name])}</div>` : ""}
          <div class="info"><div class="nm">${esc(s.name)}</div>
            <div class="stk">${stackTxt(p, d, rp.unit)}</div>
            ${p.won > 0 ? `<div class="won">+${amt(p.won)}</div>` : ""}</div>
          ${s.bounty ? `<div class="bty" title="Prime (bounty) sur la tête de ce joueur : gagnée par celui qui l'élimine">${TARGET_SVG}${money(s.bounty, t.currency)}</div>` : ""}
        </div>
        ${sn < -0.2 ? `<div class="cards2${early ? " early" : ""}">${cards}</div>` : ""}</div>`;
      // devant le joueur : sa mise du tour, ou à la fin de la main le pot qu'il a gagné (pas encore rangé dans son tapis)
      const front = p.bet > 0 ? p.bet : p.won > 0 ? p.won : 0;
      const side = c < -0.35 ? " anchor-l" : c > 0.35 ? " anchor-r" : "";    // côtés : la pile s'étale vers le centre
      if (front) html += `<div class="bet${p.bet > 0 ? "" : " won-pile"}${side}" data-i="${geo[s.name].i}" style="left:${geo[s.name].bet[0]}%;top:${geo[s.name].bet[1]}%">${pileHtml(front, d.bb)}<span class="bet-amt">${p.bet > 0 ? "" : "+"}${amt(front)}</span></div>`;
      if (s.seat === d.button) html += `<div class="dealer" style="left:${50 + 37 * Math.cos(a - 0.42)}%;top:${50 + 40 * Math.sin(a - 0.42)}%">D</div>`;   // côté opposé à la mise
    }
    const board = st.board.map((cd) => pcHtml(cd)).join("");
    // pot au milieu + total en comptant les mises posées devant les joueurs (ce qui est réellement en jeu)
    const onTable = Object.values(st.players).reduce((x, p) => x + (p.bet || 0), 0);
    const potLabel = st.pot > 0 || onTable > 0
      ? `<div class="pot">${st.pot > 0 ? `Pot ${amt(st.pot)}` : ""}${onTable > 0 ? `<span class="pot-total" title="Pot du milieu + mises posées devant les joueurs">${st.pot > 0 ? " · " : ""}total ${amt(st.pot + onTable)}</span>` : ""}</div>` : "";
    html += `<div class="center"><div class="street-tag">${esc(st.street)}</div>
      <div class="boardrow">${board}</div><div class="pot-row">${st.pot > 0 ? `<div class="pot-pile">${pileHtml(st.pot, d.bb)}</div>` : `<div class="pot-pile empty"></div>`}${potLabel}</div></div>`;
    $("#rp-felt").classList.toggle("crowded", max >= 7);      // 7 joueurs et plus : sièges compacts
    $("#rp-felt").innerHTML = html;
    fitFelt();                                   // taille provisoire (recalculée à la fin, une fois tags et note dessinés)
    separateBets($("#rp-felt"));
    if (animFrom) animateChips($("#rp-felt"), animFrom, st, geo, d.bb);

    // contrôles
    const sl = $("#rp-slider");
    sl.max = d.steps.length - 1; sl.value = rp.step;
    $("#rp-play").innerHTML = rp.timer ? PAUSE_SVG : PLAY_SVG;
    $("#rp-play").setAttribute("aria-label", rp.timer ? "Pause" : "Lecture");

    // journal des actions
    let log = "", street = "";
    d.steps.forEach((s, i) => {
      if (s.street !== street) { street = s.street; log += `<div class="st">${esc(street)}${s.board.length ? ` <span class="cards">${s.board.map(cardHtml).join("")}</span>` : ""}</div>`; }
      log += `<div class="ln${i === rp.step ? " cur" : ""}${s.actor === d.hero ? " hero" : ""}" data-i="${i}">${logTextHtml(s.text)}</div>`;
    });
    const logEl = $("#rp-log");
    logEl.innerHTML = log;
    logEl.querySelectorAll(".ln").forEach((el) => el.addEventListener("click", () => { stopPlay(); rp.step = Number(el.dataset.i); renderReplayer(); }));
    const cur = logEl.querySelector(".ln.cur");
    if (cur) { const top = cur.offsetTop - logEl.clientHeight / 2; logEl.scrollTop = Math.max(0, top); }

    renderNotes();
    renderHandList();
    // tout est dessiné (tags et note compris) : taille de la table mesurée pour de bon, puis mises écartées
    fitFelt();
    separateBets($("#rp-felt"));
  }

  /* Journal : les cartes en fin de ligne (« Flop : 9c 3c 2s », « Hero montre Th Tc ») deviennent des mini-cartes */
  const TAIL_CARDS = /((?:^|\s)(?:[2-9TJQKA][shdc])(?:\s+[2-9TJQKA][shdc])*)$/;
  function logTextHtml(text) {
    const t = esc(text), m = t.match(TAIL_CARDS);
    if (!m) return t;
    const cs = m[1].trim().split(/\s+/);
    return `${t.slice(0, t.length - m[1].length)} <span class="cards">${cs.map(cardHtml).join("")}</span>`;
  }

  /* Plein écran : liste des mains de la liste en cours (rp.ctx), main affichée surlignée, clic = ouvrir.
     Résumé de chaque main (heure, position, cartes, résultat) pris dans l'index des mains déjà chargé. */
  let handIx = null, handIxOf = null;
  function handInfo(t, n) {
    if (!state.hands) return null;
    if (handIxOf !== state.hands) { handIx = new Map(state.hands.map((h) => [`${h.t}.${h.n}`, h])); handIxOf = state.hands; }
    return handIx.get(`${t}.${n}`) || null;
  }
  const LIST_MAX = 200;                              // listes très longues (recherche) : seulement autour de la main affichée
  function renderHandList() {
    const rp = state.rp;
    const tabs = rp.wide && rp.ctx.length > 1, list = tabs && rp.side === "list";   // onglets seulement en plein écran
    $("#rp-side-tabs").hidden = !tabs;
    $("#rp-side-title").hidden = tabs;
    for (const b of $("#rp-side-tabs").children) b.classList.toggle("on", b.dataset.v === (list ? "list" : "log"));
    $("#rp-log").hidden = list;
    $("#rp-list").hidden = !list;
    $("#rp-list-label").hidden = !list;
    if (!list) return;
    $("#rp-list-label").textContent = `${rp.label ? rp.label + " · " : ""}${numFmt.format(rp.idx + 1)} / ${numFmt.format(rp.ctx.length)}`;
    const from = Math.max(0, Math.min(rp.idx - LIST_MAX / 2, rp.ctx.length - LIST_MAX)), to = Math.min(rp.ctx.length, from + LIST_MAX);
    const T = state.data.tournaments, oneT = rp.ctx.every((x) => x[0] === rp.ctx[0][0]);
    let html = "";
    for (let j = from; j < to; j++) {
      const [t, n] = rp.ctx[j], h = handInfo(t, n), tm = h && A.utc(h.time);
      const where = oneT ? `#${n}` : `${esc(T[t] ? T[t].name : "")} <span class="dim">#${n}</span>`;
      html += `<div class="hl-row${j === rp.idx ? " cur" : ""}" data-j="${j}">
        <span class="w">${where}</span><span class="dim tm">${tm ? timeTxt(tm) : ""}</span>
        <span class="ps">${h ? esc(h.pos || "") : ""}</span><span class="cd">${h ? handCardsHtml(h.cards) : ""}</span>
        <span class="rs ${h ? cls(h.net_bb) : ""}">${h ? bbTxt(h.net_bb) : ""}</span></div>`;
    }
    const el = $("#rp-list");
    el.innerHTML = html;
    el.querySelectorAll(".hl-row").forEach((r) => r.addEventListener("click", () => {
      const j = Number(r.dataset.j);
      if (j !== rp.idx) { stopPlay(); otherHand(j - rp.idx); }
    }));
    const cur = el.querySelector(".hl-row.cur");
    if (cur) el.scrollTop = Math.max(0, cur.offsetTop - el.clientHeight / 2 + cur.offsetHeight / 2);
  }

  function renderNotes() {
    if (!state.notes) return;                                    // notes pas encore chargées : affichées juste après
    const d = state.rp.data, n = state.notes[d.hid] || { tags: [], note: "" };
    chipGroup($("#rp-tags"), allTags(), n.tags, (v) => saveNote({ tags: toggleIn(n.tags, v), note: n.note }));
    if (document.activeElement !== $("#rp-note")) $("#rp-note").value = n.note;
  }
  async function saveNote(nt) {
    const hid = state.rp.data.hid;
    state.notes[hid] = { tags: nt.tags, note: nt.note };
    if (!nt.tags.length && !nt.note) delete state.notes[hid];
    renderNotes();
    const r = await fetch("/api/note", { method: "POST", body: JSON.stringify({ hid, tags: nt.tags, note: nt.note }) });
    $("#rp-saved").textContent = r.ok ? "enregistré ✓" : "erreur d'enregistrement";
    clearTimeout(saveNote.t);
    saveNote.t = setTimeout(() => { $("#rp-saved").textContent = ""; }, 1800);
  }
  let noteTimer = null;
  $("#rp-note").addEventListener("input", (e) => {
    clearTimeout(noteTimer);
    const txt = e.target.value;
    noteTimer = setTimeout(() => { const n = state.notes[state.rp.data.hid] || { tags: [] }; saveNote({ tags: n.tags, note: txt }); }, 700);
  });
  $("#rp-newtag").addEventListener("keydown", (e) => {
    if (e.key !== "Enter" || !e.target.value.trim()) return;
    const n = state.notes[state.rp.data.hid] || { tags: [], note: "" };
    const tag = e.target.value.trim();
    e.target.value = "";
    if (!n.tags.includes(tag)) saveNote({ tags: n.tags.concat(tag), note: n.note });
  });

  function stepTo(i) {
    const rp = state.rp;
    if (!rp.data) return;
    const next = Math.max(0, Math.min(rp.data.steps.length - 1, i));
    rp.anim = next === rp.step + 1;                // animation seulement quand on avance d'une action
    rp.step = next;
    renderReplayer();
  }
  function stopPlay() { if (state.rp && state.rp.timer) { clearInterval(state.rp.timer); state.rp.timer = null; } }
  function togglePlay() {
    const rp = state.rp;
    if (rp.timer) { stopPlay(); renderReplayer(); return; }
    if (rp.step >= rp.data.steps.length - 1) rp.step = 0;
    rp.timer = setInterval(() => { if (rp.step >= rp.data.steps.length - 1) { stopPlay(); renderReplayer(); } else stepTo(rp.step + 1); }, 850);
    renderReplayer();
  }
  function otherHand(delta) {
    const rp = state.rp, j = rp.idx + delta;
    if (j < 0 || j >= rp.ctx.length) return;
    openReplayer(rp.ctx[j][0], rp.ctx[j][1], rp.ctx, j, rp.label);
  }
  $("#rp-first").addEventListener("click", () => { stopPlay(); otherHand(-1); });     // ⏮ : main précédente de la liste
  $("#rp-back").addEventListener("click", () => { stopPlay(); stepTo(state.rp.step - 1); });
  $("#rp-fwd").addEventListener("click", () => { stopPlay(); stepTo(state.rp.step + 1); });
  $("#rp-last").addEventListener("click", () => { stopPlay(); otherHand(1); });       // ⏭ : main suivante de la liste
  $("#rp-play").addEventListener("click", togglePlay);
  $("#rp-slider").addEventListener("input", (e) => { stopPlay(); stepTo(Number(e.target.value)); });
  $("#rp-prev-hand").addEventListener("click", () => otherHand(-1));
  $("#rp-next-hand").addEventListener("click", () => otherHand(1));
  const toggleReveal = () => { state.rp.reveal = !state.rp.reveal; localStorage.setItem("tracker.rpreveal", state.rp.reveal ? "1" : "0"); renderReplayer(); };
  $("#rp-reveal").addEventListener("click", toggleReveal);
  const toggleUnit = () => { state.rp.unit = state.rp.unit === "bb" ? "chips" : "bb"; localStorage.setItem("tracker.rpunit", state.rp.unit); renderReplayer(); };
  $("#rp-unit").addEventListener("click", toggleUnit);
  // « Agrandir » : le replayer prend toute la largeur (la page reste dessous, ↑ ↓ changent toujours de main)
  const applyWide = () => {
    const w = state.rp.wide;
    document.body.classList.toggle("rp-wide", w);
    $("#rp-wide").title = w ? "Réduire le replayer (F)" : "Agrandir le replayer (F)";
    $("#rp-wide").setAttribute("aria-label", w ? "Réduire" : "Agrandir");
  };
  const toggleWide = () => { state.rp.wide = !state.rp.wide; localStorage.setItem("tracker.rpwide", state.rp.wide ? "1" : "0"); applyWide(); if (state.rp.data) renderHandList(); };
  $("#rp-wide").addEventListener("click", toggleWide);
  $("#rp-side-tabs").addEventListener("click", (e) => {
    const v = e.target.dataset.v;
    if (!v || v === state.rp.side) return;
    state.rp.side = v; localStorage.setItem("tracker.rpside", v);
    renderReplayer();                              // le journal se recentre aussi sur l'action en cours
  });
  applyWide();
  $("#rp-raw").addEventListener("click", () => showHand(state.rp.t, state.rp.n));
  $("#rp-close").addEventListener("click", closeDrawerNav);
  document.addEventListener("keydown", (e) => {
    if (!drawerOpen() || !state.rp.data || !$("#modal").hidden || !$("#help").hidden || e.metaKey || e.ctrlKey || e.altKey) return;
    if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
    const k = e.key;
    if (k === "ArrowRight") { stopPlay(); stepTo(state.rp.step + 1); }
    else if (k === "ArrowLeft") { stopPlay(); stepTo(state.rp.step - 1); }
    else if (k === "ArrowDown") otherHand(1);
    else if (k === "ArrowUp") otherHand(-1);
    else if (k === " ") togglePlay();
    else if (k === "c" || k === "C") toggleReveal();
    else if (k === "b" || k === "B") toggleUnit();
    else if (k === "f" || k === "F") toggleWide();
    else if (k === "Home") { stopPlay(); stepTo(0); }
    else if (k === "End") { stopPlay(); stepTo(1e9); }
    else return;
    e.preventDefault();
  });

  // ---------------- all-in EV ----------------
  state.ev = null;
  async function loadEV() {
    try {
      const ev = await (await fetch("/api/ev")).json();
      const was = state.ev && state.ev.ready;
      state.ev = ev;
      if (ev.ready) { ev.adj = new Map(ev.pts); }
      if (ev.ready && !was && ["dashboard", "stats", "hands"].includes(state.current)) update();
      syncText();
    } catch (e) { /* serveur occupé : on réessaiera */ }
  }
  const evOf = (hid) => (state.ev && state.ev.ready ? state.ev.hands[hid] : null);

  // ---------------- stats préflop ----------------
  state.stSize = localStorage.getItem("tracker.stsize") || "";
  const ST_POS = ["UTG", "UTG+1", "MP", "CO", "BTN", "SB", "BB"];
  const DEPTHS = [[0, 8, "≤ 8 BB"], [8, 12, "8 – 12 BB"], [12, 16, "12 – 16 BB"], [16, 20, "16 – 20 BB"], [20, 30, "20 – 30 BB"], [30, 1e9, "> 30 BB"]];
  function statAgg(hs) {
    const a = { n: hs.length, net: 0, vo: 0, v: 0, p: 0, tbo: 0, tb: 0, sto: 0, st: 0, fso: 0, fs: 0, sf: 0, sd: 0, wsd: 0, evn: 0 };
    for (const h of hs) {
      a.net += h.net_bb;
      for (const k of ["vo", "v", "p", "tbo", "tb", "sto", "st", "fso", "fs", "sf", "wsd"]) a[k] += h[k];
      a.sd += h.sd;
      const e = evOf(h.hid);
      a.evn += h.net_bb + (e ? e[0] : 0);
    }
    return a;
  }
  const rate = (x, n) => (n ? `${Math.round((100 * x) / n)} %<span class="dim"> (${numFmt.format(n)})</span>` : "—");
  const rateCell = (x, n) => `<td class="${n && n < 100 ? "low" : ""}">${rate(x, n)}</td>`;
  const STAT_TIPS = [
    ["Mains", "Nombre de mains jouées"],
    ["VPIP", "Voluntarily Put In Pot : % des mains où tu mets de l'argent volontairement préflop (call, relance, tapis). La BB qui checke ne compte pas."],
    ["PFR", "Preflop Raise : % des mains où tu relances (ou pousses) préflop"],
    ["3-bet", "% de sur-relance quand tu fais face à exactement une relance"],
    ["Vol", "% d'ouvertures (relance ou tapis) depuis le BTN ou la SB (et le CO à 4 joueurs et plus) quand tout le monde s'est couché avant toi"],
    ["Fold au vol", "% de fois où tu te couches en BB face à une seule relance venue d'une position de vol"],
    ["Abattage", "% des mains où tu vois le flop qui vont jusqu'à l'abattage (WTSD)"],
    ["Gagné à l'abatt.", "% des abattages que tu gagnes (W$SD)"],
    ["BB/100", "Gain moyen pour 100 mains, en big blinds"],
    ["BB/100 EV", "Même chose en remplaçant le résultat des tapis par leur gain attendu (all-in EV) : enlève la chance"],
  ];
  const STAT_HEAD = `<th class="l">%LABEL%</th>` + STAT_TIPS.map(([t, d]) => `<th class="tip" title="${esc(d)}">${t}</th>`).join("");
  const statRow = (label, a, bold) => `<tr${bold ? ' class="total"' : ""}><td class="l">${label}</td><td>${numFmt.format(a.n)}</td>${rateCell(a.v, a.vo)}${rateCell(a.p, a.vo)}${rateCell(a.tb, a.tbo)}${rateCell(a.st, a.sto)}${rateCell(a.fs, a.fso)}${rateCell(a.sd, a.sf)}${rateCell(a.wsd, a.sd)}
    <td class="${cls(a.net)}">${a.n ? (a.net >= 0 ? "+" : "−") + Math.abs((100 * a.net) / a.n).toFixed(1).replace(".", ",") : "—"}</td>
    <td class="${cls(a.evn)}">${a.n && state.ev && state.ev.ready ? (a.evn >= 0 ? "+" : "−") + Math.abs((100 * a.evn) / a.n).toFixed(1).replace(".", ",") : "…"}</td></tr>`;

  async function renderStats(list) {
    if (!state.hands || state.hands.version !== state.data.version) {
      $("#st-kpis").innerHTML = `<div class="kpi"><div class="lbl">Chargement…</div><div class="val">—</div><div class="hint">index des mains</div></div>`;
      await loadHands();
      if (state.current !== "stats") return;
    }
    for (const b of $("#st-size").children) b.classList.toggle("on", b.dataset.v === state.stSize);
    const ids = new Set(list.map((t) => t.id));
    const size = state.stSize;
    const hs = state.hands.filter((h) => ids.has(h.t) && (!size || (size === "4" ? h.players >= 4 : h.players === Number(size))));
    const tot = statAgg(hs);

    const evReady = state.ev && state.ev.ready;
    const allins = hs.filter((h) => evOf(h.hid));
    const luck = -allins.reduce((s, h) => s + evOf(h.hid)[0], 0);
    $("#st-kpis").innerHTML = [
      { lbl: "Mains", val: numFmt.format(tot.n), hint: `${numFmt.format(ids.size)} parties`, main: true },
      { lbl: "VPIP / PFR", val: tot.vo ? `${Math.round((100 * tot.v) / tot.vo)} / ${Math.round((100 * tot.p) / tot.vo)}` : "—", hint: tot.tbo ? `3-bet ${Math.round((100 * tot.tb) / tot.tbo)} %` : "—" },
      { lbl: "Vol", val: tot.sto ? pct(tot.st / tot.sto, 0) : "—", hint: tot.fso ? `fold au vol ${pct(tot.fs / tot.fso, 0)}` : "—" },
      { lbl: "BB / 100", val: tot.n ? `<span class="${cls(tot.net)}">${(tot.net >= 0 ? "+" : "−") + Math.abs((100 * tot.net) / tot.n).toFixed(1).replace(".", ",")}</span>` : "—", hint: `${bbTxt(tot.net)} au total` },
      { lbl: "BB / 100 all-in EV", val: evReady && tot.n ? `<span class="${cls(tot.evn)}">${(tot.evn >= 0 ? "+" : "−") + Math.abs((100 * tot.evn) / tot.n).toFixed(1).replace(".", ",")}</span>` : "…", hint: evReady ? `${bbTxt(tot.evn)} au total` : evProgress() },
      { lbl: "Chance aux tapis", val: evReady ? `<span class="${cls(luck)}">${bbTxt(luck)}</span>` : "…", hint: evReady ? `sur ${numFmt.format(allins.length)} tapis` : "calcul en cours" },
    ].map((x) => `<div class="kpi${x.main ? " main" : ""}"><div class="lbl">${x.lbl}</div><div class="val">${x.val}</div><div class="hint">${x.hint}</div></div>`).join("");

    // par position
    const byPos = new Map();
    for (const h of hs) { const k = (h.pos || "?") + (h.players === 2 ? " (HU)" : ""); if (!byPos.has(k)) byPos.set(k, []); byPos.get(k).push(h); }
    const rk = (p) => [p.endsWith("(HU)") ? 1 : 0, ST_POS.indexOf(p.replace(" (HU)", "")) < 0 ? 99 : ST_POS.indexOf(p.replace(" (HU)", ""))];
    const keys = [...byPos.keys()].sort((a, b) => { const x = rk(a), y = rk(b); return x[0] - y[0] || x[1] - y[1]; });
    $("#st-pos").innerHTML = `<thead><tr>${STAT_HEAD.replace("%LABEL%", "Position")}</tr></thead><tbody>` +
      keys.map((k) => statRow(k === "?" ? "Autre" : k, statAgg(byPos.get(k)))).join("") + "</tbody>" + (keys.length > 1 ? `<tfoot>${statRow("Total", tot, true)}</tfoot>` : "");
    // par profondeur
    $("#st-depth").innerHTML = `<thead><tr>${STAT_HEAD.replace("%LABEL%", "Stack effectif")}</tr></thead><tbody>` +
      DEPTHS.map(([lo, hi, lab]) => { const g = hs.filter((h) => h.eff_bb > lo && h.eff_bb <= hi || (lo === 0 && h.eff_bb <= hi)); return g.length ? statRow(lab, statAgg(g)) : ""; }).join("") + "</tbody>";

    // tapis
    if (!evReady) {
      $("#st-ev-sub").textContent = state.ev && state.ev.todo ? "Calcul de l'équité des tapis en cours… " + evProgress() : "Chargement de l'équité des tapis…";
      $("#st-ev").innerHTML = "";
      return;
    }
    $("#st-ev-sub").innerHTML = "Tapis payés avant la river avec les cartes adverses connues. <b>Chance</b> = gain réel − gain attendu d'après l'équité (side pots compris).";
    const groups = [["PREFLOP", "Préflop"], ["FLOP", "Flop"], ["TURN", "Turn"]];
    const evRow = (lab, g) => {
      const real = g.reduce((s, h) => s + h.net_bb, 0), adj = g.reduce((s, h) => s + evOf(h.hid)[0], 0);
      const eq = g.length ? g.reduce((s, h) => s + evOf(h.hid)[1], 0) / g.length : 0;
      const won = g.filter((h) => h.net_bb > 0).length;
      return `<tr><td class="l">${lab}</td><td>${numFmt.format(g.length)}</td><td>${pct(eq, 1)}</td><td>${g.length ? pct(won / g.length, 1) : "—"}</td>
        <td class="${cls(real)}">${bbTxt(real)}</td><td class="${cls(real + adj)}">${bbTxt(real + adj)}</td><td class="${cls(-adj)}">${bbTxt(-adj)}</td></tr>`;
    };
    $("#st-ev").innerHTML = `<thead><tr><th class="l">Tapis au</th><th>Tapis</th><th>Équité moyenne</th><th>Pots gagnés</th><th>Gain réel</th><th>Gain attendu</th><th>Chance</th></tr></thead><tbody>` +
      groups.map(([k, lab]) => evRow(lab, allins.filter((h) => evOf(h.hid)[2] === k))).join("") +
      evRow("Dont à 3 joueurs ou plus", allins.filter((h) => evOf(h.hid)[3] >= 3)) + `</tbody><tfoot>${evRow("Total", allins)}</tfoot>`;
  }
  $("#st-size").addEventListener("click", (e) => { if (e.target.dataset.v !== undefined) { state.stSize = e.target.dataset.v; localStorage.setItem("tracker.stsize", state.stSize); update(); } });
  const evProgress = () => (state.ev && state.ev.todo ? `(${state.ev.done} / ${state.ev.todo} tournois)` : "");
  // vrai calcul (nouveaux tapis) ou simple lecture du cache du serveur (quelques dixièmes de seconde au lancement)
  const evWaitText = () => (state.ev && state.ev.todo ? `calcul en cours ${evProgress()}` : "chargement…");

  // ---------------- données et synchro ----------------
  async function load() {
    const r = await fetch("/api/data");
    state.data = await r.json();
    syncText();
    if (state.current === "tournament") return;     // ne pas quitter la page ouverte
    update();
  }

  function ago(ts) {
    if (!ts) return "jamais";
    const s = Math.round(Date.now() / 1000 - ts);
    if (s < 60) return "à l'instant";
    if (s < 3600) return `il y a ${Math.round(s / 60)} min`;
    return `il y a ${Math.round(s / 3600)} h`;
  }

  let lastStatus = {};
  /* Avancement du travail de fond : [texte, fraction 0..1 ou null] ; null si rien en cours */
  function progressInfo() {
    const p = lastStatus.progress || {}, frac = p.todo ? Math.min(1, p.done / p.todo) : null;
    if (p.phase === "import") return [`Import ${esc(p.label || "")} : ${numFmt.format(p.done)} / ${numFmt.format(p.todo)} fichiers`, frac];
    if (p.phase === "index") return ["Préparation des mains…", null];
    if (p.phase === "ev") return [`Calcul de l'EV all-in : ${Math.round(100 * (frac || 0))} %`, frac];
    if (lastStatus.refreshing) return ["Recherche de nouvelles mains…", null];
    return null;
  }
  const barHtml = (frac) => `<div class="pbar${frac === null ? " indet" : ""}"><i style="width:${frac === null ? 100 : Math.round(100 * frac)}%"></i></div>`;
  function syncText() {
    const d = state.data, pi = progressInfo();
    $(".sync").classList.toggle("busy", !!lastStatus.refreshing);     // icône qui tourne : import seulement, pas l'EV
    $("#sync-text").innerHTML = `<b style="color:var(--text)">${numFmt.format(d.hands)}</b> mains · ${numFmt.format(d.files)} fichiers<br>` +
      (pi && lastStatus.refreshing ? pi[0] : `Mis à jour ${ago(lastStatus.last_refresh || d.refreshed)}`) +
      (pi && !lastStatus.refreshing ? `<br><span class="dim">${pi[0]}</span>` : "") +
      (pi ? barHtml(pi[1]) : "") +
      (lastStatus.error ? `<br><span class="down">${esc(lastStatus.error)}</span>` : "");
    const wp = $("#wl-progress");                                        // écran d'accueil pendant le premier import
    if (wp) wp.innerHTML = pi && lastStatus.refreshing ? `${pi[0]}${barHtml(pi[1])}` : "";
  }

  async function poll() {
    try {
      lastStatus = await (await fetch("/api/status")).json();
      if (!state.ev || !state.ev.ready || (state.data && state.ev.version !== lastStatus.version)) loadEV();
      if (state.data && lastStatus.version !== state.data.version) await load();
      else if (state.data) { syncText(); if (!$("#welcome").hidden) renderWelcome(); }
    } catch (e) {
      $("#sync-text").innerHTML = `<span class="down">Serveur arrêté</span>`;
    }
  }

  $("#sync-btn").addEventListener("click", async () => {
    await fetch("/api/refresh", { method: "POST" });
    lastStatus.refreshing = true;
    syncText();
    setTimeout(poll, 1500);
  });

  /* outils de la page prêtés aux modules (voir Tracker.addView) */
  window.Tracker.ui = { $, state, chipGroup, toggleIn, update, numFmt, pct, bbTxt, esc, cls, local, shortDate, handCardsHtml,
    syncPlaying, openReplayer, navigate, go };

  setupFilters();
  Promise.all([load(), extReady]).then(async () => {
    loadEV();
    const h = new URLSearchParams(location.hash.slice(1));      // #t=<id>&hand=<n> : ouvrir une fiche / une main
    const st = history.state;
    if (st && st.view) {                                        // rechargement (Cmd+R) : on reste sur la même page
      hist.idx = st.idx || 0;
      await applyRoute(st);
      requestAnimationFrame(() => window.scrollTo(0, st.scroll || 0));
    } else {
      hist.idx = 0; hist.titles = [];
      hist.applying = true;
      let p;
      try {
        if (h.has("t")) p = openTournament(Number(h.get("t"))).then(() => h.has("hand") && showHand(Number(h.get("t")), Number(h.get("hand"))));
        else go(state.view, false);
        if (h.has("rp")) {                                       // #…&rp=<tournoi>.<main>  (ancien format : #t=…&rp=<main>)
          const v = h.get("rp"), [a, b] = v.includes(".") ? v.split(".").map(Number) : [Number(h.get("t")), Number(v)];
          openReplayer(a, b);
        }
      } finally { hist.applying = false; }
      hist.ready = true;
      remember();
      await p;
    }
    hist.ready = true;
    renderBack();
    for (const v of Object.values(VIEWS)) if (v.onStart) v.onStart(h);
    poll();
  });
  /* Vérification de l'état : toutes les 1,5 s pendant un import, un calcul ou l'attente de l'EV, sinon toutes les 10 s */
  (function pollLoop() {
    // EV all-in pas encore reçue (lancement) : on redemande vite aussi, sinon « chargement » resterait jusqu'à 10 s
    const evWaiting = !(state.ev && state.ev.ready);
    setTimeout(async () => { await poll(); pollLoop(); }, progressInfo() || evWaiting ? 1500 : 10000);
  })();
})();
