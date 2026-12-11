"""Self-contained local HTML preview renderer for A2UI 1.0 messages."""

from __future__ import annotations

import json
import webbrowser
from pathlib import Path
from typing import Any


_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="ru">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>A2UI 1.0 Preview — Generative Dynamic UI</title>
  <style>
    :root {
      --bg: #0f172a;
      --card: #1e293b;
      --border: #334155;
      --text: #f8fafc;
      --muted: #94a3b8;
      --accent: #38bdf8;
      --accent-2: #22c55e;
    }
    * { box-sizing: border-box; }
    body {
      margin: 0;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      background: var(--bg);
      color: var(--text);
      padding: 24px;
      line-height: 1.5;
    }
    .container { max-width: 960px; margin: 0 auto; }
    .header {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 18px 22px;
      margin-bottom: 20px;
    }
    .header h1 { margin: 0 0 6px; font-size: 18px; color: var(--accent); }
    .meta { font-size: 13px; color: var(--muted); display: flex; flex-wrap: wrap; gap: 14px; margin-top: 8px; }
    .surface {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 14px;
      padding: 22px;
      margin-bottom: 20px;
    }
    .a2-col { display: flex; flex-direction: column; gap: 14px; min-width: 0; }
    .a2-row { display: flex; flex-direction: row; flex-wrap: wrap; gap: 14px; align-items: stretch; }
    .a2-row > * { flex: 1 1 220px; min-width: 0; }
    .a2-grid { display: grid; grid-template-columns: repeat(var(--cols, 2), minmax(0, 1fr)); gap: 14px; }
    @media (max-width: 680px) { .a2-grid { grid-template-columns: 1fr; } }
    .a2-card {
      background: rgba(15, 23, 42, 0.65);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 16px;
    }
    .a2-metric {
      background: linear-gradient(135deg, rgba(56, 189, 248, 0.12), rgba(15, 23, 42, 0.7));
      border: 1px solid rgba(56, 189, 248, 0.28);
      border-radius: 12px;
      padding: 16px;
    }
    .a2-metric .lbl { font-size: 12px; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; }
    .a2-metric .val { font-size: 24px; font-weight: 700; color: var(--accent); margin-top: 4px; }
    .a2-metric .det { font-size: 12px; color: var(--muted); margin-top: 4px; }
    .a2-field { display: flex; flex-direction: column; gap: 6px; width: 100%; }
    .a2-field label { font-size: 13px; color: var(--muted); }
    input[type="text"], input[type="number"], input[type="date"], select {
      background: #0f172a;
      color: var(--text);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 8px 12px;
      font-size: 14px;
    }
    input[type="range"] { width: 100%; accent-color: var(--accent); }
    button.a2-btn {
      background: var(--accent);
      color: #0f172a;
      font-weight: 600;
      border: none;
      border-radius: 8px;
      padding: 9px 16px;
      cursor: pointer;
    }
    button.a2-btn:hover { opacity: 0.9; }
    .a2-list { display: flex; flex-direction: column; gap: 8px; }
    .a2-list-item {
      background: rgba(15, 23, 42, 0.55);
      border: 1px solid var(--border);
      border-radius: 8px;
      padding: 10px 14px;
    }
    .a2-table { width: 100%; border-collapse: collapse; font-size: 14px; }
    .a2-table th, .a2-table td {
      border-bottom: 1px solid var(--border);
      padding: 8px 10px;
      text-align: left;
    }
    .a2-table th { color: var(--muted); font-weight: 600; }
    .a2-bar-row { display: flex; align-items: center; gap: 10px; margin: 6px 0; font-size: 13px; }
    .a2-bar-track { flex: 1; background: #0f172a; height: 14px; border-radius: 7px; overflow: hidden; }
    .a2-bar-fill { height: 100%; background: var(--accent); }
    .citations { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
    .cit {
      font-size: 12px;
      background: rgba(34, 197, 94, 0.12);
      border: 1px solid rgba(34, 197, 94, 0.35);
      color: #86efac;
      padding: 4px 10px;
      border-radius: 999px;
    }
    details {
      background: var(--card);
      border: 1px solid var(--border);
      border-radius: 12px;
      padding: 12px 16px;
    }
    summary { cursor: pointer; color: var(--muted); font-size: 13px; }
    pre {
      overflow-x: auto;
      font-size: 12px;
      color: #cbd5e1;
      margin-top: 10px;
    }
  </style>
</head>
<body>
  <div class="container">
    <div class="header">
      <h1>A2UI 1.0 Предпросмотр</h1>
      <div id="summary"></div>
      <div class="meta" id="meta"></div>
      <div class="citations" id="citations"></div>
    </div>
    <div class="surface" id="surface"></div>
    <details>
      <summary>Показать сырой JSON (A2UI 1.0 messages)</summary>
      <pre id="raw-json"></pre>
    </details>
  </div>

  <script>
    const PAYLOAD = __PAYLOAD_JSON__;

    function getByPointer(obj, ptr, itemCtx) {
      if (typeof ptr !== "string") return undefined;
      if (!ptr.startsWith("/") && itemCtx && typeof itemCtx === "object") {
        return itemCtx[ptr];
      }
      const parts = ptr.replace(/^\\/+/, "").split("/").filter(Boolean);
      let cur = obj;
      for (const p of parts) {
        if (cur == null || typeof cur !== "object") return undefined;
        cur = cur[p];
      }
      return cur;
    }

    function setByPointer(obj, ptr, val) {
      if (typeof ptr !== "string") return;
      const parts = ptr.replace(/^\\/+/, "").split("/").filter(Boolean);
      if (!parts.length) return;
      let cur = obj;
      for (let i = 0; i < parts.length - 1; i++) {
        if (cur[parts[i]] == null || typeof cur[parts[i]] !== "object") {
          cur[parts[i]] = {};
        }
        cur = cur[parts[i]];
      }
      cur[parts[parts.length - 1]] = val;
    }

    function evalExpr(expr, dataModel, itemCtx) {
      if (expr == null || typeof expr !== "object") return expr;
      if ("@path" in expr) return getByPointer(dataModel, expr["@path"], itemCtx);
      if ("@call" in expr) {
        const fn = expr["@call"];
        const args = expr.args || {};
        if (fn === "sumBy") {
          const items = evalExpr(args.items, dataModel, itemCtx) || [];
          const field = args.field;
          return items.reduce((acc, it) => acc + (Number(it?.[field]) || 0), 0);
        }
        if (fn === "countItems") {
          const items = evalExpr(args.items, dataModel, itemCtx) || [];
          return Array.isArray(items) ? items.length : 0;
        }
        if (fn === "formatCurrency") {
          const val = Number(evalExpr(args.value, dataModel, itemCtx) ?? 0);
          const cur = args.currency || "RUB";
          return `${val.toLocaleString("ru-RU")} ${cur === "RUB" ? "₽" : cur}`;
        }
        if (fn === "greaterThan") {
          const l = Number(evalExpr(args.left, dataModel, itemCtx) ?? 0);
          const r = Number(evalExpr(args.right, dataModel, itemCtx) ?? 0);
          return l > r;
        }
        if (fn === "chooseText") {
          const cond = Boolean(evalExpr(args.condition, dataModel, itemCtx));
          return cond ? evalExpr(args.whenTrue, dataModel, itemCtx) : evalExpr(args.whenFalse, dataModel, itemCtx);
        }
      }
      return expr;
    }

    // Apply A2UI 1.0 message sequence to surface state
    const state = { components: {}, dataModel: {}, catalogId: "" };
    for (const msg of PAYLOAD.messages || []) {
      if (msg.createSurface) {
        const s = msg.createSurface;
        state.catalogId = s.catalogId || "";
        if (s.dataModel) state.dataModel = structuredClone(s.dataModel);
        for (const c of s.components || []) state.components[c.id] = c;
      }
      if (msg.updateComponents) {
        for (const c of msg.updateComponents.components || []) state.components[c.id] = c;
      }
      if (msg.updateDataModel) {
        setByPointer(state.dataModel, msg.updateDataModel.path, msg.updateDataModel.value);
      }
    }

    function renderNode(compId, itemCtx = null) {
      const c = state.components[compId];
      if (!c) return document.createTextNode("");
      const kind = c.component;

      if (kind === "Column" || kind === "Row" || kind === "Grid" || kind === "Card") {
        const el = document.createElement("div");
        el.className = kind === "Row" ? "a2-row" : kind === "Grid" ? "a2-grid" : kind === "Card" ? "a2-card a2-col" : "a2-col";
        if (kind === "Grid" && c.columns) {
          el.style.setProperty("--cols", String(c.columns));
        }
        if (kind === "Card" && c.title) {
          const h = document.createElement("strong");
          h.textContent = c.title;
          el.appendChild(h);
        }
        if (Array.isArray(c.children)) {
          for (const childId of c.children) el.appendChild(renderNode(childId, itemCtx));
        } else if (c.child) {
          el.appendChild(renderNode(c.child, itemCtx));
        }
        return el;
      }

      if (kind === "List") {
        const el = document.createElement("div");
        el.className = "a2-list";
        const spec = c.children || {};
        const items = getByPointer(state.dataModel, spec.path, itemCtx) || [];
        for (const it of items) {
          const row = document.createElement("div");
          row.className = "a2-list-item";
          row.appendChild(renderNode(spec.componentId, it));
          el.appendChild(row);
        }
        return el;
      }

      if (kind === "Text") {
        const el = document.createElement("div");
        if (c.variant === "caption") {
          el.style.cssText = "font-size:12px;color:var(--muted);";
        }
        el.textContent = String(evalExpr(c.text, state.dataModel, itemCtx) ?? "");
        return el;
      }

      if (kind === "Metric") {
        const el = document.createElement("div");
        el.className = "a2-metric";
        const lbl = document.createElement("div");
        lbl.className = "lbl";
        lbl.textContent = String(evalExpr(c.label, state.dataModel, itemCtx) ?? "");
        const val = document.createElement("div");
        val.className = "val";
        val.textContent = String(evalExpr(c.value, state.dataModel, itemCtx) ?? "");
        el.append(lbl, val);
        if (c.detail) {
          const det = document.createElement("div");
          det.className = "det";
          det.textContent = String(evalExpr(c.detail, state.dataModel, itemCtx) ?? "");
          el.appendChild(det);
        }
        return el;
      }

      if (kind === "Slider") {
        const wrap = document.createElement("div");
        wrap.className = "a2-field";
        const curVal = Number(evalExpr(c.value, state.dataModel, itemCtx) ?? c.min ?? 0);
        const lbl = document.createElement("label");
        lbl.textContent = `${c.label || "Значение"}: ${curVal.toLocaleString("ru-RU")}`;
        const inp = document.createElement("input");
        inp.type = "range";
        inp.min = c.min ?? 0;
        inp.max = c.max ?? 100;
        if (c.steps) inp.step = Math.max(1, Math.round(((c.max ?? 100) - (c.min ?? 0)) / c.steps));
        inp.value = curVal;
        inp.addEventListener("input", () => {
          if (c.value && c.value["@path"]) {
            setByPointer(state.dataModel, c.value["@path"], Number(inp.value));
            rerender();
          }
        });
        wrap.append(lbl, inp);
        return wrap;
      }

      if (kind === "TextField" || kind === "NumberInput" || kind === "DateTimeInput") {
        const wrap = document.createElement("div");
        wrap.className = "a2-field";
        const lbl = document.createElement("label");
        lbl.textContent = c.label || c.id;
        const inp = document.createElement("input");
        inp.type = kind === "DateTimeInput" ? "date" : kind === "NumberInput" ? "number" : "text";
        inp.value = String(evalExpr(c.value, state.dataModel, itemCtx) ?? "");
        inp.addEventListener("change", () => {
          if (c.value && c.value["@path"]) {
            setByPointer(state.dataModel, c.value["@path"], kind === "NumberInput" ? Number(inp.value) : inp.value);
            rerender();
          }
        });
        wrap.append(lbl, inp);
        return wrap;
      }

      if (kind === "Badge") {
        const span = document.createElement("span");
        const toneMap = {
          neutral: ["rgba(148,163,184,0.16)", "rgba(148,163,184,0.35)", "#e2e8f0"],
          info: ["rgba(56,189,248,0.14)", "rgba(56,189,248,0.4)", "#7dd3fc"],
          success: ["rgba(34,197,94,0.14)", "rgba(34,197,94,0.4)", "#86efac"],
          warning: ["rgba(245,158,11,0.14)", "rgba(245,158,11,0.4)", "#fcd34d"],
          danger: ["rgba(239,68,68,0.14)", "rgba(239,68,68,0.4)", "#fca5a5"],
        };
        const [bg, br, fg] = toneMap[c.tone] || toneMap.neutral;
        span.style.cssText = `display:inline-block;padding:4px 12px;border-radius:999px;font-size:13px;font-weight:600;background:${bg};border:1px solid ${br};color:${fg};width:fit-content;`;
        span.textContent = String(evalExpr(c.label, state.dataModel, itemCtx) ?? "");
        return span;
      }

      if (kind === "Conditional") {
        const cond = Boolean(evalExpr(c.condition, state.dataModel, itemCtx));
        const targetId = cond ? c.whenTrue : c.whenFalse;
        return targetId ? renderNode(targetId, itemCtx) : document.createTextNode("");
      }

      if (kind === "CheckBox") {
        const labelEl = document.createElement("label");
        labelEl.className = "a2-row";
        labelEl.style.cursor = "pointer";
        const inp = document.createElement("input");
        inp.type = "checkbox";
        inp.checked = Boolean(evalExpr(c.value, state.dataModel, itemCtx));
        inp.addEventListener("change", () => {
          if (c.value && c.value["@path"]) {
            setByPointer(state.dataModel, c.value["@path"], inp.checked);
            rerender();
          }
        });
        const txt = document.createElement("span");
        txt.textContent = String(evalExpr(c.label, state.dataModel, itemCtx) ?? "");
        labelEl.append(inp, txt);
        return labelEl;
      }

      if (kind === "Button") {
        const btn = document.createElement("button");
        btn.className = "a2-btn";
        if (c.child && state.components[c.child]) btn.appendChild(renderNode(c.child, itemCtx));
        else btn.textContent = c.label || c.child || "Действие";
        btn.addEventListener("click", () => {
          const ev = c.action?.event;
          alert(`Серверное событие: ${ev?.name || "local"}\nКонтекст: ${JSON.stringify(ev?.context || {})}`);
        });
        return btn;
      }

      if (kind === "Select") {
        const wrap = document.createElement("div");
        wrap.className = "a2-field";
        const lbl = document.createElement("label");
        lbl.textContent = c.label || c.id;
        const sel = document.createElement("select");
        const opts = evalExpr(c.options, state.dataModel, itemCtx) || [];
        const cur = String(evalExpr(c.value, state.dataModel, itemCtx) ?? "");
        for (const opt of opts) {
          const o = document.createElement("option");
          o.value = opt.id ?? opt;
          o.textContent = String(evalExpr(opt.label ?? opt, state.dataModel, itemCtx) ?? "");
          if (o.value === cur) o.selected = true;
          sel.appendChild(o);
        }
        sel.addEventListener("change", () => {
          if (c.value && c.value["@path"]) {
            setByPointer(state.dataModel, c.value["@path"], sel.value);
            rerender();
          }
        });
        wrap.append(lbl, sel);
        return wrap;
      }

      if (kind === "Tabs") {
        const wrap = document.createElement("div");
        wrap.className = "a2-col";
        const tabBar = document.createElement("div");
        tabBar.className = "a2-row";
        const body = document.createElement("div");
        const tabs = c.tabs || [];
        let activeIdx = 0;
        const drawTabs = () => {
          tabBar.innerHTML = "";
          body.innerHTML = "";
          tabs.forEach((t, idx) => {
            const b = document.createElement("button");
            b.className = "a2-btn";
            b.style.opacity = idx === activeIdx ? "1" : "0.55";
            b.textContent = t.label || t.title || `Tab ${idx + 1}`;
            b.addEventListener("click", () => { activeIdx = idx; drawTabs(); });
            tabBar.appendChild(b);
          });
          if (tabs[activeIdx]?.child) body.appendChild(renderNode(tabs[activeIdx].child, itemCtx));
        };
        drawTabs();
        wrap.append(tabBar, body);
        return wrap;
      }

      if (kind === "Table") {
        const tbl = document.createElement("table");
        tbl.className = "a2-table";
        const cols = evalExpr(c.columns, state.dataModel, itemCtx) || [];
        const rows = evalExpr(c.rows, state.dataModel, itemCtx) || [];
        const thead = document.createElement("thead");
        const htr = document.createElement("tr");
        for (const col of cols) {
          const th = document.createElement("th");
          th.textContent = String(evalExpr(col.label ?? col.key, state.dataModel, itemCtx) ?? "");
          htr.appendChild(th);
        }
        thead.appendChild(htr);
        const tbody = document.createElement("tbody");
        for (const row of rows) {
          const tr = document.createElement("tr");
          for (const col of cols) {
            const td = document.createElement("td");
            td.textContent = String(row?.[col.key] ?? "");
            tr.appendChild(td);
          }
          tbody.appendChild(tr);
        }
        tbl.append(thead, tbody);
        return tbl;
      }

      if (kind === "BarChart") {
        const card = document.createElement("div");
        card.className = "a2-card";
        const seriesList = evalExpr(c.series, state.dataModel, itemCtx) || [];
        const points = seriesList[0]?.points || [];
        const maxVal = Math.max(1, ...points.map(p => Number(p.value) || 0));
        for (const pt of points) {
          const row = document.createElement("div");
          row.className = "a2-bar-row";
          const lbl = document.createElement("span");
          lbl.style.width = "140px";
          lbl.textContent = pt.category;
          const track = document.createElement("div");
          track.className = "a2-bar-track";
          const fill = document.createElement("div");
          fill.className = "a2-bar-fill";
          fill.style.width = `${Math.round(((Number(pt.value) || 0) / maxVal) * 100)}%`;
          track.appendChild(fill);
          const val = document.createElement("span");
          val.textContent = Number(pt.value || 0).toLocaleString("ru-RU");
          row.append(lbl, track, val);
          card.appendChild(row);
        }
        return card;
      }

      if (kind === "PieChart") {
        const card = document.createElement("div");
        card.className = "a2-card a2-row";
        const slices = evalExpr(c.slices, state.dataModel, itemCtx) || [];
        const total = Math.max(1, slices.reduce((a, s) => a + (Number(s.value) || 0), 0));
        const colors = ["#38bdf8", "#22c55e", "#f59e0b", "#a855f7", "#ec4899", "#14b8a6"];
        let acc = 0;
        const stops = slices.map((s, i) => {
          const pct = ((Number(s.value) || 0) / total) * 100;
          const start = acc;
          acc += pct;
          return `${colors[i % colors.length]} ${start.toFixed(1)}% ${acc.toFixed(1)}%`;
        });
        const pie = document.createElement("div");
        pie.style.cssText = `flex:0 0 130px;width:130px;height:130px;border-radius:50%;background:conic-gradient(${stops.join(",") || "#334155 0 100%"});margin:auto;`;
        const legend = document.createElement("div");
        legend.className = "a2-col";
        legend.style.gap = "6px";
        slices.forEach((s, i) => {
          const row = document.createElement("div");
          row.style.cssText = "display:flex;align-items:center;gap:8px;font-size:13px;";
          const dot = document.createElement("span");
          dot.style.cssText = `width:10px;height:10px;border-radius:3px;background:${colors[i % colors.length]};display:inline-block;`;
          row.append(dot, document.createTextNode(`${s.label || s.id}: ${Number(s.value || 0).toLocaleString("ru-RU")}`));
          legend.appendChild(row);
        });
        card.append(pie, legend);
        return card;
      }

      if (kind === "Timeline") {
        const card = document.createElement("div");
        card.className = "a2-card a2-col";
        for (const childId of c.children || []) {
          const step = document.createElement("div");
          step.style.cssText = "border-left:2px solid var(--accent);padding-left:12px;";
          step.appendChild(renderNode(childId, itemCtx));
          card.appendChild(step);
        }
        return card;
      }

      const fallback = document.createElement("div");
      fallback.className = "a2-card";
      fallback.textContent = `[${kind}] ${JSON.stringify(c)}`;
      return fallback;
    }

    function rerender() {
      const mount = document.getElementById("surface");
      mount.innerHTML = "";
      mount.appendChild(renderNode("root"));
    }

    document.getElementById("summary").textContent = PAYLOAD.summary || "";
    const u = PAYLOAD.usage || {};
    document.getElementById("meta").innerHTML = `
      <span>Вызовов LLM: <b>${u.calls_count ?? "-"}</b></span>
      <span>Токены: <b>${u.input_tokens ?? "-"} in / ${u.output_tokens ?? "-"} out</b></span>
      <span>Catalog: <code>${state.catalogId.split("/").pop()}</code></span>
    `;
    const cits = document.getElementById("citations");
    for (const cit of PAYLOAD.citations || []) {
      const span = document.createElement("span");
      span.className = "cit";
      span.textContent = `${cit.source_id} — ${cit.note}`;
      cits.appendChild(span);
    }
    document.getElementById("raw-json").textContent = JSON.stringify(PAYLOAD, null, 2);
    rerender();
  </script>
</body>
</html>
"""


def write_and_open_preview(
    spec_payload: dict[str, Any],
    usage_payload: dict[str, Any] | None = None,
    output_path: Path | None = None,
    open_browser: bool = True,
) -> Path:
    """Write a self-contained HTML preview file for an A2UI 1.0 payload and optionally open it."""
    target = output_path or (Path(__file__).resolve().parent.parent / "data" / "preview.html")
    target.parent.mkdir(parents=True, exist_ok=True)
    combined = {**spec_payload, "usage": usage_payload or {}}
    html = _HTML_TEMPLATE.replace("__PAYLOAD_JSON__", json.dumps(combined, ensure_ascii=False))
    target.write_text(html, encoding="utf-8")
    if open_browser:
        webbrowser.open(target.resolve().as_uri())
    return target
