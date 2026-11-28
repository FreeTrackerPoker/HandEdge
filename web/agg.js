/* Calculs du tracker (filtres, totaux, regroupements, courbes). Sans DOM : utilisable aussi sous Node
   pour les vérifications (node verify_tracker.js). */
(function (root) {
  "use strict";

  const KINDS = { sng: "Expresso / SnG", mtt: "MTT", cash: "Cash game" };
  const PERIODS = [
    ["all", "Tout"], ["year", "Cette année"], ["365", "12 mois"], ["90", "3 mois"], ["30", "30 jours"], ["custom", "Dates…"],
  ];

  const pad = (n) => String(n).padStart(2, "0");
  const ymd = (d) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

  /* Date de début AAAA-MM-JJ d'une période (comme stats.period_start côté Python), '' = tout. */
  function periodStart(period, now) {
    now = now || new Date();
    if (period === "year") return `${now.getFullYear()}-01-01`;
    if (["365", "90", "30"].includes(period)) return ymd(new Date(now.getTime() - Number(period) * 86400000));
    return "";
  }

  /* Heure UTC "AAAA-MM-JJ HH:MM:SS" -> Date */
  const utc = (s) => (s ? new Date(s.replace(" ", "T") + "Z") : null);

  function filterTournaments(ts, f, now) {
    f = f || {};
    const start = f.period === "custom" ? f.from || "" : periodStart(f.period, now);
    const end = f.period === "custom" ? f.to || "" : "";
    return ts.filter((t) =>
      (!f.room || t.room === f.room) &&
      (!f.kind || t.kind === f.kind) &&
      (!f.name || t.name === f.name) &&
      (f.buyin === undefined || f.buyin === "" || f.buyin === null || t.buyin === Number(f.buyin)) &&
      (!start || t.date >= start) &&
      (!end || t.date <= end));
  }

  /* Tournoi sans résumé Winamax : résultat inconnu, on ne compte ni buy-in ni gain (profit 0, hors ROI / ITM). */
  const noSummary = (t) => t.kind !== "cash" && (t.status === "bust" || t.status === "unknown");
  /* Partie en autre devise que l'euro (dollars, roupies…) ou sans argent réel (freeroll en points, jetons fictifs) :
     ses montants sont affichés mais pas additionnés aux totaux en euros. */
  const foreign = (t) => t.currency !== undefined && t.currency !== "EUR";
  const offMoney = (t) => noSummary(t) || foreign(t);
  const profitOf = (t) => (offMoney(t) ? 0 : t.prize + t.bounty - t.buyin);
  const round2 = (x) => Math.round(x * 100) / 100;

  /* Totaux. ROI / ITM / place : tournois seulement (hors cash). Profit : tout ce qui est filtré.
     Les tournois sans résumé comptent dans n (parties jouées) et les mains, pas dans l'argent ni ROI / ITM / moyennes. */
  function summarize(ts) {
    const s = { n: 0, cash: 0, buyin: 0, prize: 0, bounty: 0, fee: 0, profit: 0, cashProfit: 0, itm: 0, places: 0, placeSum: 0,
      hands: 0, netBB: 0, unknown: 0, noSummary: 0, foreign: 0, reentries: 0, best: null, worst: null };
    for (const t of ts) {
      const p = profitOf(t);
      s.profit += p;
      if (!offMoney(t)) s.fee += t.fee || 0;
      s.hands += t.hands;
      s.netBB += t.net_bb;
      if (t.kind === "cash") { s.cash++; s.cashProfit += p; continue; }
      s.n++;
      if (noSummary(t)) { s.noSummary++; continue; }
      if (foreign(t)) { s.foreign++; continue; }
      s.buyin += t.buyin; s.prize += t.prize; s.bounty += t.bounty;
      if (t.prize > 0) s.itm++;
      if (t.place) { s.places++; s.placeSum += t.place; }
      s.reentries += (t.entries || 1) - 1;
      if (!s.best || p > profitOf(s.best)) s.best = t;
      if (!s.worst || p < profitOf(s.worst)) s.worst = t;
    }
    for (const k of ["buyin", "prize", "bounty", "fee", "profit", "cashProfit", "netBB"]) s[k] = round2(s[k]);
    s.tProfit = round2(s.prize + s.bounty - s.buyin);
    s.roi = s.buyin ? s.tProfit / s.buyin : null;
    s.nr = s.n - s.noSummary - s.foreign;                       // tournois avec un résultat connu, en euros
    s.itmRate = s.nr ? s.itm / s.nr : null;
    s.avgPlace = s.places ? s.placeSum / s.places : null;
    s.avgProfit = s.nr ? s.tProfit / s.nr : null;
    s.avgBuyin = s.nr ? s.buyin / s.nr : null;
    s.bb100 = s.hands ? (100 * s.netBB) / s.hands : null;
    return s;
  }

  /* Regroupe et résume : [{key, label, ...summary}] trié par nombre de tournois décroissant. */
  function groupBy(ts, keyFn, labelFn) {
    const m = new Map();
    for (const t of ts) {
      const k = keyFn(t);
      if (!m.has(k)) m.set(k, []);
      m.get(k).push(t);
    }
    return [...m.entries()].map(([k, list]) => Object.assign({ key: k, label: labelFn ? labelFn(k, list) : k, list }, summarize(list)))
      .sort((a, b) => (b.n + b.cash) - (a.n + a.cash));
  }

  /* Courbe de profit cumulé, un point par tournoi : [{x, y, t}] (x = rang, y = cumul en €). */
  function profitCurve(ts, withRake) {
    let c = 0, c2 = 0;
    const pts = [{ x: 0, y: 0, t: null }];
    if (withRake) pts[0].y2 = 0;
    ts.forEach((t, i) => {
      c += profitOf(t);
      const p = { x: i + 1, y: round2(c), t };
      if (withRake) { c2 += profitOf(t) + (offMoney(t) ? 0 : t.fee || 0); p.y2 = round2(c2); }
      pts.push(p);
    });
    return pts;
  }

  /* Courbe en BB main par main pour les tournois donnés. Réduite à ~maxPts points (min/max par paquet,
     pour garder les pics) : [{x, y, t}] (x = numéro de main, t = id du tournoi). */
  function bbCurve(series, ids, maxPts, adj) {
    maxPts = maxPts || 2400;
    const keep = new Set(ids);
    const xs = [], ys = [], tids = [], y2s = [];
    let c = 0, c2 = 0, n = 0;
    for (let i = 0; i < series.t.length; i++) {
      if (!keep.has(series.t[i])) continue;
      c += series.bb[i]; n++;
      if (adj) c2 += series.bb[i] + (adj.get(i) || 0);      // adj = (attendu - réel) des tapis, en BB
      xs.push(n); ys.push(c); tids.push(series.t[i]); y2s.push(c2);
    }
    const out = [{ x: 0, y: 0, t: null }];
    out.total = 0; out.hands = 0;
    if (!n) return out;
    const step = Math.max(1, Math.ceil(n / (maxPts / 2)));
    for (let a = 0; a < n; a += step) {
      const b = Math.min(n, a + step);
      let lo = a, hi = a;
      for (let j = a; j < b; j++) { if (ys[j] < ys[lo]) lo = j; if (ys[j] > ys[hi]) hi = j; }
      for (const j of lo <= hi ? [lo, hi] : [hi, lo]) {
        if (out[out.length - 1].x !== xs[j]) out.push({ x: xs[j], y: round2(ys[j]), t: tids[j], y2: adj ? round2(y2s[j]) : undefined });
      }
    }
    if (out[out.length - 1].x !== xs[n - 1]) out.push({ x: xs[n - 1], y: round2(ys[n - 1]), t: tids[n - 1], y2: adj ? round2(y2s[n - 1]) : undefined });
    if (adj) out[0].y2 = 0;
    out.total = round2(c);
    out.total2 = round2(c2);
    out.hands = n;
    return out;
  }

  /* Début / fin (ms) d'une partie : de la première main à max(dernière main, début + durée jouée du résumé). */
  function span(t) {
    const a = utc(t.start), b = utc(t.end);
    if (!a) return null;
    const s = a.getTime();
    return [s, Math.max(b ? b.getTime() : s, s + (t.played || 0) * 1000, s + 60000)];   // au moins 1 min
  }

  /* Sessions : parties qui s'enchaînent avec moins de gapMin minutes de pause. Du plus ancien au plus récent.
     Chaque session : {id, start, end, minutes, list, tables (max simultanées), ...summarize(list)}. */
  /* Cash : un fichier = une journée à une table ; chaque assise (parts, découpée par le serveur) compte à part. */
  const cashPieces = (ts) => ts.flatMap((t) => (t.parts ? t.parts.map((p) => Object.assign({}, t, p, { parts: undefined })) : [t]));

  function sessions(ts, gapMin) {
    const gap = (gapMin === undefined ? 30 : gapMin) * 60000;
    const pieces = cashPieces(ts);
    const items = pieces.map((t) => ({ t, sp: span(t) })).filter((x) => x.sp).sort((a, b) => a.sp[0] - b.sp[0]);
    const out = [];
    let cur = null;
    for (const it of items) {
      if (!cur || it.sp[0] > cur.end + gap) {
        cur = { start: it.sp[0], end: it.sp[1], items: [] };
        out.push(cur);
      }
      cur.items.push(it);
      cur.end = Math.max(cur.end, it.sp[1]);
    }
    return out.map((c, i) => {
      const ev = [];
      c.items.forEach((x) => { ev.push([x.sp[0], 1]); ev.push([x.sp[1], -1]); });
      ev.sort((a, b) => a[0] - b[0] || a[1] - b[1]);
      let open = 0, tables = 0;
      for (const e of ev) { open += e[1]; tables = Math.max(tables, open); }
      const list = c.items.map((x) => x.t);
      return Object.assign({ id: i, start: c.start, end: c.end, minutes: Math.round((c.end - c.start) / 60000), list, tables }, summarize(list));
    });
  }

  /* Range texte -> ensemble de classes de mains ("AKs", "TT", "72o"...). Accepte : AA, TT+, AK, AKs, AKo, A5s+,
     KTo+, KT+ (s et o). Séparateurs : espace, virgule, point-virgule. Renvoie {set, bad} (bad = morceaux illisibles). */
  const RANKS = "23456789TJQKA";
  function parseRange(text) {
    const set = new Set(), bad = [];
    for (let tok of String(text || "").split(/[\s,;]+/).filter(Boolean)) {
      tok = tok.slice(0, 2).toUpperCase() + tok.slice(2).toLowerCase();
      let m = /^([2-9TJQKA])\1(\+)?$/.exec(tok);
      if (m) {
        const i = RANKS.indexOf(m[1]);
        for (let k = i; k < (m[2] ? 13 : i + 1); k++) set.add(RANKS[k] + RANKS[k]);
        continue;
      }
      m = /^([2-9TJQKA])([2-9TJQKA])([so])?(\+)?$/.exec(tok);
      if (!m || m[1] === m[2]) { bad.push(tok); continue; }
      let hi = RANKS.indexOf(m[1]), lo = RANKS.indexOf(m[2]);
      if (lo > hi) [hi, lo] = [lo, hi];
      const kinds = m[3] ? [m[3]] : ["s", "o"];
      for (let k = lo; k < (m[4] ? hi : lo + 1); k++) for (const x of kinds) set.add(RANKS[hi] + RANKS[k] + x);
    }
    return { set, bad };
  }

  const api = { KINDS, span, sessions, cashPieces, parseRange, PERIODS, periodStart, filterTournaments, summarize, groupBy, profitCurve, bbCurve, profitOf, noSummary, foreign, offMoney, utc, ymd };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  else root.Agg = api;
})(this);
