"use client";
import { createElement, useEffect, useRef, useState, type ReactNode } from "react";
import { parseFragment, type DefaultTreeAdapterMap } from "parse5";

// Parse as data, never insert guest HTML. No URLs, styles, events or custom elements.
const tags = new Set("section div article header h2 h3 p small strong b span label button input textarea select option ul ol li br progress table thead tbody tr th td".split(" "));
const types = new Set("text number date time checkbox radio range".split(" "));
function render(html: string) {
  let remaining = 900;
  function visit(node: DefaultTreeAdapterMap["childNode"], key: number, depth: number): ReactNode {
    if (--remaining < 0 || depth > 24) throw Error();
    if (node.nodeName === "#text" && "value" in node) return node.value;
    if (!("tagName" in node) || !tags.has(node.tagName)) return null;
    const tag = node.tagName;
    const a = Object.fromEntries(node.attrs.map(x => [x.name, x.value]));
    const props: Record<string, unknown> = {key};
    if (tag === "button") {
      props.type = "button";
      props["data-action"] = a["data-action"];
      const extra: Record<string,string> = Object.create(null);
      for (const [name, value] of Object.entries(a)) {
        if (/^data-[a-z0-9_]+$/.test(name) && name !== "data-action") extra[name.slice(5)] = value;
      }
      if (a.name && a.value !== undefined) extra[a.name] = a.value;
      props["data-fields"] = JSON.stringify(extra);
    }
    if (["input","select","textarea"].includes(tag)) {
      if (/^[a-zA-Z0-9_-]{1,64}$/.test(a.name ?? "")) props["data-field"] = a.name;
      props.placeholder = a.placeholder;
      props.defaultValue = a.value;
      props.autoComplete = "off";
    }
    if (tag === "input") {
      props.type = types.has(a.type) ? a.type : "text";
      props.defaultChecked = "checked" in a;
      props.min = a.min; props.max = a.max; props.step = a.step;
    }
    if (tag === "option" || tag === "progress") props.value = a.value;
    if (tag === "progress") props.max = a.max;
    if ("disabled" in a) props.disabled = true;
    if (["row","grid","muted","secondary","active","error"].includes(a.class)) props.className = "fp-" + a.class;
    if (tag === "textarea") props.defaultValue = a.value ?? node.childNodes.map(n => "value" in n ? n.value : "").join("");
    return createElement(tag, props, ["input","textarea","br"].includes(tag) ? undefined :
      node.childNodes.map((child, i) => visit(child, i, depth + 1)));
  }
  return parseFragment(html).childNodes.map((node, i) => visit(node, i, 0));
}

export function Program({source, state, save}: {source: string; state: string; save: (v: string) => void}) {
  const [view, setView] = useState<ReactNode>(null);
  const [failed, setFailed] = useState(false);
  const run = useRef<((action: string, fields: Record<string,string>) => void) | null>(null);
  const changed = useRef<Record<string,string>>(Object.create(null));
  const current = useRef({state, save});
  current.current = {state, save};
  useEffect(() => {
    const w = new Worker("/forma-program-v1.js");
    let snapshot = current.current.state;
    let busy = false, timer = 0, revision = 0;
    const fail = () => { w.terminate(); clearTimeout(timer); setFailed(true); };
    w.onerror = fail;
    run.current = (action, fields) => {
      if (busy) return;
      busy = true;
      timer = window.setTimeout(fail, 6000);
      w.postMessage({source, state: snapshot, action, fields});
    };
    w.onmessage = ({data}) => {
      clearTimeout(timer);
      busy = false;
      if (!data) return fail();
      try {
        const content = render(data.html);
        snapshot = data.state;
        changed.current = Object.create(null);
        setView(<div key={++revision}>{content}</div>);
        if (revision > 1 && data.state !== current.current.state) current.current.save(data.state);
      } catch { fail(); }
    };
    setFailed(false);
    run.current("", {});
    return () => { clearTimeout(timer); w.terminate(); run.current = null; };
  }, [source]);
  if (failed) return <p role="alert">Блок остановлен. Попросите изменить его логику.</p>;
  return <div className="forma-program" onChange={event => {
    const el = event.target as HTMLInputElement;
    if (el.dataset.field) changed.current[el.dataset.field] = el.type === "checkbox" ? (el.checked ? "1" : "") : el.value;
  }} onClick={event => {
    const button = (event.target as Element).closest("button");
    const action = button?.dataset.action;
    if (!button || !action) return;
    const fields = Object.create(null);
    for (const el of event.currentTarget.querySelectorAll<HTMLInputElement>("[data-field]")) {
      if (el.type === "radio" && !el.checked) continue;
      fields[el.dataset.field!] = el.type === "checkbox" ? (el.checked ? "1" : "") : el.value;
    }
    Object.assign(fields, changed.current, JSON.parse(button.dataset.fields ?? "{}"));
    run.current?.(action, fields);
  }}>{view}</div>;
}
