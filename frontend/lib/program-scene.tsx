import { createElement, type ReactNode, type PointerEvent } from "react";
import type { DefaultTreeAdapterMap } from "parse5";

const shapes = new Set(["g","rect","circle","ellipse","line","polygon","polyline","path","text"]);
const numeric = new Set("x y width height x1 y1 x2 y2 cx cy r rx ry stroke-width opacity fill-opacity stroke-opacity".split(" "));
const number = (s: string) => /^-?(?:\d+\.?\d*|\.\d+)$/.test(s) && Math.abs(+s) <= 10000;
const pointList = (s: string) => s.trim().split(/[\s,]+/);
type ElementNode = DefaultTreeAdapterMap["element"];
type Send = (action: string, fields: Record<string, string>) => void;

// Build a new tree. Never forward markup, styles, URLs, event handlers or namespaces.
export function scene(root: ElementNode, key: number, send: Send, consume: () => boolean) {
  function shape(node: ElementNode, i: number, depth: number): ReactNode {
    if (!consume() || depth > 16) throw Error();
    const tag = node.tagName;
    if (depth && !shapes.has(tag)) return null;
    const props: Record<string, unknown> = { key: i };
    const attrs = Object.fromEntries(node.attrs.filter(a => !a.namespace).map(a => [a.name,a.value]));
    for (const [name,value] of Object.entries(attrs)) {
      if (numeric.has(name) && number(value) && depth) {
        props[name.replace(/-(.)/g, (_, c) => c.toUpperCase())] = +value;
      }
      if ((name === "fill" || name === "stroke") && /^(?:none|white|black|currentColor|#[a-f0-9]{3,8})$/i.test(value)) props[name] = value;
      if (name === "points" && value.length < 4096 && pointList(value).every(number)) props.points = value;
      if (name === "d" && value.length < 4096 && /^[MmLlHhVvQqCcSsTtAaZz0-9. ,\s-]+$/.test(value)) props.d = value;
      if (name === "font-size" && number(value)) props.fontSize = Math.min(72,+value);
      if (name === "text-anchor" && ["start","middle","end"].includes(value)) props.textAnchor = value;
      if (name === "transform" && /^translate\([-\d.]+[ ,]+[-\d.]+\)$/.test(value)) props.transform = value;
    }
    if (!depth) {
      const v = pointList(attrs.viewBox ?? "");
      props.viewBox = v.length === 4 && v.every(number) && +v[2] > 0 && +v[3] > 0 ? v.join(" ") : "0 0 600 360";
      props.className = "fp-scene";
      props.onPointerDown = start;
      props["aria-label"] = attrs["aria-label"]?.slice(0,120);
    } else if (attrs["data-drag"] || attrs["data-action"]) {
      props["data-drag"] = attrs["data-drag"];
      props["data-action"] = attrs["data-action"];
      props["data-id"] = attrs["data-id"] ?? "";
    }
    const children = tag === "text" ? node.childNodes.map(n => "value" in n ? n.value : "").join("") :
      node.childNodes.map((n,j) => "tagName" in n ? shape(n,j,depth+1) : null);
    return createElement(tag, props, children);
  }

  function start(e: PointerEvent<SVGSVGElement>) {
    if (!e.isPrimary || e.button !== 0) return;
    const hit = (e.target as Element).closest<SVGGraphicsElement>("[data-drag],[data-action]");
    const svg = e.currentTarget;
    const matrix = svg.getScreenCTM();
    if (!hit || !svg.contains(hit) || !matrix) return;
    const target = hit;
    const inverse = matrix.inverse();
    const local = (ev: MouseEvent) => new DOMPoint(ev.clientX,ev.clientY).matrixTransform(inverse);
    const first = local(e.nativeEvent);
    const original = target.getAttribute("transform") ?? "";
    const { drag, action, id = "" } = target.dataset;
    const pointer = e.pointerId;
    svg.setPointerCapture(pointer);
    function move(ev: globalThis.PointerEvent) {
      if (ev.pointerId !== pointer || !drag) return;
      const p = local(ev);
      target.setAttribute("transform", "translate("+(p.x-first.x)+" "+(p.y-first.y)+") "+original);
    }
    function end(ev: globalThis.PointerEvent) {
      if (ev.pointerId !== pointer) return;
      svg.removeEventListener("pointermove",move);
      svg.removeEventListener("pointerup",end);
      svg.removeEventListener("pointercancel",end);
      svg.removeEventListener("lostpointercapture",end);
      if (drag) target.setAttribute("transform",original);
      if (ev.type !== "pointerup") return;
      const p = local(ev);
      const moved = Math.hypot(ev.clientX-e.clientX,ev.clientY-e.clientY) > 3;
      const verb = moved ? drag : action || drag;
      if (verb) send(verb, {id, x:String(p.x), y:String(p.y), dx:String(p.x-first.x), dy:String(p.y-first.y)});
    }
    svg.addEventListener("pointermove",move);
    svg.addEventListener("pointerup",end);
    svg.addEventListener("pointercancel",end);
    svg.addEventListener("lostpointercapture",end);
  }
  return shape(root,key,0);
}
