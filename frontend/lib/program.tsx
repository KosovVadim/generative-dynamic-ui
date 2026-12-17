"use client";
import { ArrowLeft, ArrowRight, Check, ChevronDown, Plus, RotateCcw, Trash2, X, Pencil } from "lucide-react";
import { scene } from "./program-scene";
import { ProgramStatus, takeProgramWorker } from "./program-start";
import { useContext, createElement, useEffect, useRef, useState, type ReactNode } from "react";
import { parseFragment, type DefaultTreeAdapterMap } from "parse5";

// Parse as data, never insert guest HTML. No URLs, guest CSS, events or custom elements.
const icons = new Map(Object.entries({
  add: Plus, remove: Trash2, edit: Pencil, next: ArrowRight, back: ArrowLeft,
  check: Check, close: X, reset: RotateCcw, expand: ChevronDown,
}));
const styles = new Set("row grid muted secondary active error split focus board toolbar stack badge success segments quiet primary".split(" "));
const tags = new Set("details summary section div article header h2 h3 p small strong b span label button input textarea select option ul ol li br progress table thead tbody tr th td".split(" "));
const types = new Set("text number date time checkbox radio range".split(" "));
function render(html: string, revision: number, send: (action: string, fields: Record<string,string>) => void, draft?: Record<string, string>) {
  // Feedback inserted before a disclosure must not remount it or reset its scroll.
  let disclosure = 0;
  let board = 0;
  let remaining = 900;
  function visit(node: DefaultTreeAdapterMap["childNode"], key: number, depth: number): ReactNode {
    if (--remaining < 0 || depth > 24) throw Error();
    if (node.nodeName === "#text" && "value" in node) return node.value;
    if ("tagName" in node && node.tagName === "svg") return scene(node, key, send, () => --remaining >= 0);
    if (!("tagName" in node) || !tags.has(node.tagName)) return null;
    const tag = node.tagName;
    const a = Object.fromEntries(node.attrs.map(x => [x.name, x.value]));
    const props: Record<string, unknown> = {key};
    if ("data-scope" in a && ["div", "article", "section", "button"].includes(tag)) props["data-scope"] = "";
    if (tag === "details") props.key = "details-" + disclosure++;
    if (tag === "button" || tag === "select") {
      if (a["aria-label"]) props["aria-label"] = a["aria-label"].slice(0, 100);
      if (tag === "button") props.type = "button";
      props["data-action"] = a["data-action"];
      const extra: Record<string,string> = Object.create(null);
      for (const [name, value] of Object.entries(a)) {
        if (/^data-[a-z0-9_]+$/.test(name) && name !== "data-action" && name !== "data-scope") extra[name.slice(5)] = value;
      }
      if (tag === "button" && a.name && a.value !== undefined) extra[a.name] = a.value;
      props["data-fields"] = JSON.stringify(extra);
    }
    if (["input","select","textarea"].includes(tag)) {
      // Reset only fields whose value is owned by the guest. Keep disclosures and scroll positions.
      props.key = revision + ":" + key;
      if (/^[a-zA-Z0-9_-]{1,64}$/.test(a.name ?? "")) props["data-field"] = a.name;
      props.placeholder = a.placeholder;
      props.defaultValue = a.value;
      props.autoComplete = "off";
    }
    if (tag === "select" && a.value === undefined) {
      for (const option of node.childNodes) {
        if (!("tagName" in option) || option.tagName !== "option") continue;
        if (option.attrs.some(x => x.name === "selected")) {
          props.defaultValue = option.attrs.find(x => x.name === "value")?.value ??
            option.childNodes.map(n => "value" in n ? n.value : "").join("").trim();
        }
      }
    }
    if (tag === "input") {
      props.type = types.has(a.type) ? a.type : "text";
      props.defaultChecked = "checked" in a;
      props.min = a.min; props.max = a.max; props.step = a.step;
    }
    if (tag === "option" || tag === "progress") props.value = a.value;
    if (tag === "progress") props.max = a.max;
    if ("disabled" in a) props.disabled = true;
    const classes = (a.class ?? "").split(/\s+/).filter(name => styles.has(name));
    const style: Record<string, string> = {};
    if (/^#[0-9a-f]{6}$/i.test(a["data-color"] ?? "")) style.color = a["data-color"];
    if (/^#[0-9a-f]{6}$/i.test(a["data-bg"] ?? "")) style.backgroundColor = a["data-bg"];
    if (classes.includes("grid") && /^(?:[2-9]|1[0-6])$/.test(a["data-columns"] ?? "")) {
      // Collections can reflow. Preserve row/column coordinates for button matrices.
      const cards = node.childNodes.some(child => "tagName" in child && child.tagName === "article");
      const count = a["data-columns"];
      style.gridTemplateColumns = cards
        ? "repeat(auto-fit,minmax(min(100%,max(144px,calc((100% + 12px) / " + count + " - 12px))),1fr))"
        : "repeat(" + count + ", minmax(32px,1fr))";
      if (cards) style.gap = "12px";
      else style.overflowX = "auto";
    }
    props.style = style;
    if (classes.includes("board")) props.key = "board-" + board++;
    props.className = classes.map(name => "fp-" + name).join(" ");
    if (tag === "button" && classes.includes("active")) props["aria-pressed"] = true;

    if (tag === "textarea") props.defaultValue = a.value ?? node.childNodes.map(n => "value" in n ? n.value : "").join("");
    if (draft && props["data-field"] && Object.hasOwn(draft, a.name)) {
      if (props.type === "checkbox") props.defaultChecked = !!draft[a.name];
      else if (props.type === "radio") props.defaultChecked = draft[a.name] === a.value;
      else props.defaultValue = draft[a.name];
    }
    if (["input","textarea","br"].includes(tag)) return createElement(tag, props);
    const children = node.childNodes.map((child, i) => visit(child, i, depth + 1));
    if (tag === "div" && a["data-group"]?.trim()) {
      // Only count rendered, direct cards. A nested detail is part of its parent.
      const count = node.childNodes.filter(child => "tagName" in child && child.tagName === "article").length;
      props.className = [props.className, "fp-group"].filter(Boolean).join(" ");
      children.unshift(<header key="heading" className="fp-group-heading">
        <h3>{a["data-group"]}</h3><span>{count}</span>
      </header>);
      if (!count && !node.childNodes.some(child => child.nodeName !== "#comment" &&
        (child.nodeName !== "#text" || ("value" in child && child.value.trim())))) {
        children.push(<div key="empty" className="fp-group-empty" aria-hidden="true" />);
      }
    }
    const Icon = tag === "button" && icons.get(a["data-icon"]);
    if (Icon) children.unshift(createElement(Icon, { key: "icon", size: 16, strokeWidth: 1.8, "aria-hidden": true }));
    const result = createElement(tag, props, children);
    return tag === "table" ? <div key={key} className="fp-scroll">{result}</div> : result;
  }
  return parseFragment(html).childNodes.map((node, i) => visit(node, i, 0));
}

function readFields(root: Element, trigger: HTMLElement) {
  const fields: Record<string,string> = Object.create(null);
  const scope = trigger.closest("[data-scope]");
  for (const el of (scope ?? root).querySelectorAll<HTMLInputElement>("[data-field]")) {
    if (el.closest("[data-scope]") !== scope) continue;
    if (el.type === "radio" && !el.checked) continue;
    fields[el.dataset.field!] = el.type === "checkbox" ? (el.checked ? "1" : "") : el.value;
  }
  Object.assign(fields, JSON.parse(trigger.dataset.fields ?? "{}"));
  if (trigger instanceof HTMLSelectElement) fields.val = trigger.value;
  return fields;
}

export function Program({source, state, save, selectedId}: {selectedId?: string; source: string; state: string; save: (v: string) => void}) {
  const [view, setView] = useState<ReactNode>(null);
  const report = useContext(ProgramStatus);
  const [checked, setChecked] = useState(false);
  const [warning, setWarning] = useState("");
  const [failed, setFailed] = useState(false);
  const run = useRef<((action: string, fields: Record<string,string>) => void) | null>(null);
  const changed = useRef<Record<string,string>>(Object.create(null));
  const selection = useRef(selectedId);
  const current = useRef({state, save});
  current.current = {state, save};
  useEffect(() => {
    let w: Worker;
    try { w = takeProgramWorker(); } catch { setFailed(true); return; }
    setChecked(false);
    setWarning("");
    const screen = window.matchMedia("(max-width: 670px)");
    const layout = () => screen.matches ? "compact" : "wide";
    let snapshot = current.current.state;
    let refresh = false;
    let previousHtml = "";
    let pending = "";
    let ineffective = "";
    let busy = false, timer = 0, revision = 0;
    const fail = () => { w.terminate(); clearTimeout(timer); setFailed(true); };
    w.onerror = fail;
    run.current = (action, fields) => {
      if (busy) { if (!action) refresh = true; return; }
      pending = action;
      busy = true;
      timer = window.setTimeout(fail, 6000);
      w.postMessage({source, state: snapshot, action,
        fields: {...fields, formaLayout: layout(),
          ...(selection.current === undefined ? {} : {selectedId: selection.current})}});

    };
    w.onmessage = ({data}) => {
      clearTimeout(timer);
      busy = false;
      if (!data) return fail();
      try {
        // A silent no-op must not discard drafts or pretend an edit was saved.
        if (pending && data.state === snapshot && data.html === previousHtml) {
          if (pending === ineffective) setWarning("Ничего не изменилось. Проверьте введённые данные или уточните действие в чате.");
          if (refresh) { refresh = false; run.current?.("", {}); }
          return;
        }
        previousHtml = data.html;
        setWarning("");
        const rejected = data.state === snapshot && /class\s*=\s*["'][^"']*\berror\b/i.test(data.html);
        const content = render(data.html, ++revision, (a, f) => run.current?.(a, {...changed.current, ...f}), rejected ? changed.current : undefined);
        snapshot = data.state;
        if (!rejected) changed.current = Object.create(null);
        // Probe one rendered action in a fresh QuickJS context. Never commit probe writes.
        if (revision === 1) {
          let started = false;
          setView(<div ref={root => {
            if (!root || started) return;
            started = true;
            const selector = "button[data-action]:enabled:not([aria-pressed=true])";
            const button = root.querySelector<HTMLButtonElement>(selector + ".fp-primary") ??
              root.querySelector<HTMLButtonElement>(selector);
            if (!button?.dataset.action) { setChecked(true); return; }
            const normal = w.onmessage;
            busy = true;
            timer = window.setTimeout(fail, 6000);
            w.onmessage = ({data: trial}) => {
              clearTimeout(timer);
              w.onmessage = normal;
              busy = false;
              try {
                if (!trial) throw Error();
                if (trial.state === snapshot && trial.html === data.html) {
                  // An untouched form may legitimately do nothing. Confirm on a real click.
                  ineffective = button.dataset.action ?? "";
                } else render(trial.html, 0, () => {});
              } catch {
                setWarning("Не удалось проверить действие «" +
                  (button.textContent?.trim() || button.getAttribute("aria-label") || "Кнопка").slice(0, 60) +
                  "». Можно попросить исправить его в чате.");
              }
              setChecked(true);
              if (refresh) { refresh = false; run.current?.("", {}); }
            };
            const fields = readFields(root, button);
            if (selection.current !== undefined) fields.selectedId = selection.current;
            w.postMessage({source, state: snapshot, action: button.dataset.action, fields: {...fields, formaLayout: layout()}});
          }}>{content}</div>);
        } else setView(<div>{content}</div>);
        if (revision > 1 && data.state !== current.current.state) current.current.save(data.state);
      } catch { fail(); return; }
      if (refresh) { refresh = false; run.current?.("", {}); }
    };
    setFailed(false);
    run.current("", {});
    const redraw = () => run.current?.("", {});
    if (source.includes("formaLayout")) screen.addEventListener("change", redraw);
    return () => {
      screen.removeEventListener("change", redraw);
      clearTimeout(timer); w.terminate(); run.current = null;
    };
  }, [source]);
  useEffect(() => {
    if (selection.current === selectedId) return;
    selection.current = selectedId;
    run.current?.("", {});
  }, [selectedId]);
  useEffect(() => {
    if (failed || (view && checked)) report?.(!failed);
  }, [failed, view, checked, report]);
  if (failed) return <p role="alert">Блок остановлен. Попросите изменить его логику.</p>;
  return <div className="forma-program" onKeyDown={event => {
    if (event.key !== "Enter" || event.nativeEvent.isComposing || !(event.target instanceof HTMLInputElement)) return;
    if (!["text", "number"].includes(event.target.type)) return;
    const group = event.target.closest(".fp-row,section,article") ?? event.currentTarget;
    const primary = group.querySelectorAll<HTMLButtonElement>("button.fp-primary:enabled");
    if (primary.length === 1) {
      event.preventDefault();
      primary[0].click();
    }
  }} onChange={event => {
    const el = event.target as HTMLInputElement | HTMLSelectElement;
    if (el.dataset.field && !el.closest("[data-scope]")) changed.current[el.dataset.field] = el instanceof HTMLInputElement && el.type === "checkbox" ? (el.checked ? "1" : "") : el.value;
    if (el instanceof HTMLSelectElement && el.dataset.action) {
      run.current?.(el.dataset.action, readFields(event.currentTarget, el));
    }
  }} onClick={event => {
    const button = (event.target as Element).closest("button");
    const action = button?.dataset.action;
    if (!button || !action) return;
    run.current?.(action, readFields(event.currentTarget, button));
  }}>
    {warning && <p role="alert" className="fp-error">{warning}</p>}
    {!checked && <p role="status" className="fp-muted">Открываю приложение…</p>}
    <div hidden={!checked}>{view}</div>
  </div>;
}
