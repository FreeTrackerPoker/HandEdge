/* Courbe cumulée en SVG (sans bibliothèque) : axe des y « ronds », ligne zéro, aire en dégradé,
   survol avec repère vertical et info-bulle. Se redessine à la taille du conteneur. */
(function (root) {
  "use strict";
  const NS = "http://www.w3.org/2000/svg";
  const el = (tag, attrs, parent) => {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  };

  function niceTicks(lo, hi, count) {
    if (lo === hi) { lo -= 1; hi += 1; }
    const raw = (hi - lo) / count;
    const mag = Math.pow(10, Math.floor(Math.log10(raw)));
    const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || 10 * mag;
    const out = [];
    for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) out.push(Math.abs(v) < 1e-9 ? 0 : v);
    return out;
  }

  /* opts : fmtY(v) -> texte axe, tooltip(pt) -> HTML, xTicks(pts, n) -> [{x, label}], height */
  function lineChart(host, pts, opts) {
    host.innerHTML = "";
    host.classList.add("chart");
    const tip = document.createElement("div");
    tip.className = "chart-tip";
    host.appendChild(tip);
    const svg = el("svg", { class: "chart-svg" }, host);
    let w = 0, hh = 0;

    function draw() {
      w = host.clientWidth; hh = host.clientHeight;
      if (w < 60) return;
      const h = opts.fill ? Math.max(260, host.clientHeight) : opts.height || 300;
      svg.setAttribute("width", w); svg.setAttribute("height", h);
      svg.innerHTML = "";
      if (pts.length < 2) {
        const t = el("text", { x: w / 2, y: h / 2, class: "chart-empty", "text-anchor": "middle" }, svg);
        t.textContent = "Pas de données pour ces filtres";
        return;
      }
      const two = opts.y2 && pts.some((p) => p.y2 !== undefined);
      const ys = pts.map((p) => p.y).concat(two ? pts.map((p) => p.y2 || 0) : []);
      let lo = Math.min(0, ...ys), hi = Math.max(0, ...ys);
      const padY = (hi - lo) * 0.08 || 1;
      lo -= padY; hi += padY;
      const ticks = niceTicks(lo, hi, 5);
      lo = Math.min(lo, ticks[0]); hi = Math.max(hi, ticks[ticks.length - 1]);
      const left = 12 + Math.max(...ticks.map((v) => opts.fmtY(v).length)) * 7.2, right = 14, top = 12, bottom = 28;
      const x0 = pts[0].x, x1 = pts[pts.length - 1].x;
      const X = (x) => left + ((x - x0) / (x1 - x0 || 1)) * (w - left - right);
      const Y = (y) => top + (1 - (y - lo) / (hi - lo)) * (h - top - bottom);

      const defs = el("defs", {}, svg);
      const id = "g" + Math.random().toString(36).slice(2, 8);
      const zeroOff = Math.min(1, Math.max(0, (Y(0) - top) / (h - top - bottom)));
      const grad = el("linearGradient", { id, x1: 0, y1: top, x2: 0, y2: h - bottom, gradientUnits: "userSpaceOnUse" }, defs);
      const up = opts.mono ? "stop-mono" : "stop-up", down = opts.mono ? "stop-mono" : "stop-down";
      el("stop", { offset: 0, class: up, "stop-opacity": 0.28 }, grad);
      el("stop", { offset: opts.mono ? 1 : zeroOff, class: up, "stop-opacity": 0.02 }, grad);
      el("stop", { offset: zeroOff, class: down, "stop-opacity": 0.02 }, grad);
      el("stop", { offset: 1, class: down, "stop-opacity": 0.28 }, grad);
      const lgrad = el("linearGradient", { id: id + "l", x1: 0, y1: top, x2: 0, y2: h - bottom, gradientUnits: "userSpaceOnUse" }, defs);
      el("stop", { offset: zeroOff, class: up }, lgrad);
      el("stop", { offset: zeroOff, class: down }, lgrad);

      for (const v of ticks) {
        el("line", { x1: left, x2: w - right, y1: Y(v), y2: Y(v), class: v === 0 ? "chart-zero" : "chart-grid" }, svg);
        const t = el("text", { x: left - 8, y: Y(v) + 4, class: "chart-axis", "text-anchor": "end" }, svg);
        t.textContent = opts.fmtY(v);
      }
      const nx = Math.max(2, Math.floor((w - left - right) / 110));
      for (const tk of opts.xTicks(pts, nx)) {
        const t = el("text", { x: X(tk.x), y: h - 8, class: "chart-axis", "text-anchor": "middle" }, svg);
        t.textContent = tk.label;
      }
      let d = "";
      pts.forEach((p, i) => { d += (i ? "L" : "M") + X(p.x).toFixed(1) + "," + Y(p.y).toFixed(1); });
      el("path", { d: d + `L${X(x1)},${Y(0)}L${X(x0)},${Y(0)}Z`, fill: `url(#${id})` }, svg);
      el("path", { d, class: "chart-line", stroke: `url(#${id}l)` }, svg);
      if (two) {
        let d2 = "";
        pts.forEach((p, i) => { d2 += (i ? "L" : "M") + X(p.x).toFixed(1) + "," + Y(p.y2 || 0).toFixed(1); });
        el("path", { d: d2, class: "chart-line2" + (opts.y2Class ? " " + opts.y2Class : "") }, svg);
      }

      const cursor = el("line", { y1: top, y2: h - bottom, class: "chart-cursor", visibility: "hidden" }, svg);
      const dot = el("circle", { r: 4.5, class: "chart-dot", visibility: "hidden" }, svg);
      const hit = el("rect", { x: left, y: 0, width: Math.max(0, w - left - right), height: h, fill: "transparent" }, svg);
      const xsPix = pts.map((p) => X(p.x));
      hit.addEventListener("mousemove", (ev) => {
        const mx = ev.offsetX;
        let a = 0, b = xsPix.length - 1;
        while (b - a > 1) { const m = (a + b) >> 1; if (xsPix[m] < mx) a = m; else b = m; }
        const i = Math.abs(xsPix[a] - mx) < Math.abs(xsPix[b] - mx) ? a : b;
        const p = pts[i];
        cursor.setAttribute("x1", xsPix[i]); cursor.setAttribute("x2", xsPix[i]);
        cursor.setAttribute("visibility", "visible");
        dot.setAttribute("cx", xsPix[i]); dot.setAttribute("cy", Y(p.y));
        dot.setAttribute("class", "chart-dot " + (opts.mono ? "mono" : p.y >= 0 ? "up" : "down"));
        dot.setAttribute("visibility", "visible");
        tip.innerHTML = opts.tooltip(p);
        tip.style.display = "block";
        const tw = tip.offsetWidth;
        tip.style.left = Math.min(w - tw - 4, Math.max(4, xsPix[i] + (xsPix[i] > w / 2 ? -tw - 14 : 14))) + "px";
        tip.style.top = Math.max(4, Math.min(h - tip.offsetHeight - 4, Y(p.y) - tip.offsetHeight / 2)) + "px";
      });
      hit.addEventListener("mouseleave", () => {
        cursor.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); tip.style.display = "none";
      });
      if (opts.onClick) hit.addEventListener("click", (ev) => {
        const mx = ev.offsetX;
        let best = 0;
        xsPix.forEach((x, i) => { if (Math.abs(x - mx) < Math.abs(xsPix[best] - mx)) best = i; });
        opts.onClick(pts[best]);
      });
    }

    draw();
    if (host._ro) host._ro.disconnect();
    host._ro = new ResizeObserver(() => { if (host.clientWidth !== w || (opts.fill && host.clientHeight !== hh)) draw(); });
    host._ro.observe(host);
  }

  /* Barres verticales (positives vertes, négatives rouges) : bars = [{y, label, data}].
     opts : fmtY, tooltip(bar) -> HTML, onClick(bar), height. */
  function barChart(host, bars, opts) {
    host.innerHTML = "";
    host.classList.add("chart");
    const tip = document.createElement("div");
    tip.className = "chart-tip";
    host.appendChild(tip);
    const svg = el("svg", { class: "chart-svg" }, host);
    let w = 0;
    function draw() {
      w = host.clientWidth;
      if (w < 60) return;                          // vue encore masquée : on redessinera quand elle sera visible
      const h = opts.height || 220;
      svg.setAttribute("width", w); svg.setAttribute("height", h);
      svg.innerHTML = "";
      if (!bars.length) {
        const t = el("text", { x: w / 2, y: h / 2, class: "chart-empty", "text-anchor": "middle" }, svg);
        t.textContent = "Pas de données pour ces filtres";
        return;
      }
      const ys = bars.map((b) => b.y);
      const ticks = niceTicks(Math.min(0, ...ys), Math.max(0, ...ys), 4);
      const lo = Math.min(0, ...ys, ticks[0]), hi = Math.max(0, ...ys, ticks[ticks.length - 1]);
      const left = 12 + Math.max(...ticks.map((v) => opts.fmtY(v).length)) * 7.2, right = 10, top = 10, bottom = 24;
      const Y = (y) => top + (1 - (y - lo) / (hi - lo || 1)) * (h - top - bottom);
      for (const v of ticks) {
        el("line", { x1: left, x2: w - right, y1: Y(v), y2: Y(v), class: v === 0 ? "chart-zero" : "chart-grid" }, svg);
        const t = el("text", { x: left - 8, y: Y(v) + 4, class: "chart-axis", "text-anchor": "end" }, svg);
        t.textContent = opts.fmtY(v);
      }
      const slot = (w - left - right) / bars.length, bw = Math.max(2, Math.min(28, slot * 0.7));
      let lastLabel = "", lastX = -1e9;
      bars.forEach((b, i) => {
        const cx = left + slot * (i + 0.5);
        const r = el("rect", { x: cx - bw / 2, y: Math.min(Y(b.y), Y(0)), width: bw, height: Math.max(1.5, Math.abs(Y(b.y) - Y(0))),
          rx: Math.min(3, bw / 3), class: "chart-bar " + (b.y >= 0 ? "up" : "down") }, svg);
        if (b.label && b.label !== lastLabel && cx - lastX > (opts.labelGap || 70)) {
          const t = el("text", { x: cx, y: h - 6, class: "chart-axis", "text-anchor": "middle" }, svg);
          t.textContent = b.label; lastLabel = b.label; lastX = cx;
        }
        const hit = el("rect", { x: cx - slot / 2, y: 0, width: slot, height: h, fill: "transparent", style: opts.onClick ? "cursor:pointer" : "" }, svg);
        hit.addEventListener("mouseenter", () => {
          r.classList.add("hover");
          tip.innerHTML = opts.tooltip(b);
          tip.style.display = "block";
          const tw = tip.offsetWidth;
          tip.style.left = Math.min(w - tw - 4, Math.max(4, cx + (cx > w / 2 ? -tw - 12 : 12))) + "px";
          tip.style.top = "8px";
        });
        hit.addEventListener("mouseleave", () => { r.classList.remove("hover"); tip.style.display = "none"; });
        if (opts.onClick) hit.addEventListener("click", () => opts.onClick(b));
      });
    }
    draw();
    if (host._ro) host._ro.disconnect();
    host._ro = new ResizeObserver(() => { if (host.clientWidth !== w) draw(); });
    host._ro.observe(host);
  }

  root.Charts = { lineChart, barChart, niceTicks };
})(this);
