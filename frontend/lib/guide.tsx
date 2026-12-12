"use client";

import { useEffect, useRef, useState } from "react";
import type { Canvas, Model } from "./protocol";

type Host = HTMLElement & { node?: { componentId?: string } };
type Placement = { side: "left" | "right" | "inline"; top: number; width: number };

export function Guide({ canvas }: { canvas: Canvas }) {
  const hint = (canvas.state.fixed as Model | undefined)?.guide as Model | undefined;
  const text = typeof hint?.text === "string" ? hint.text.trim() : "";
  const target = typeof hint?.target === "string" ? hint.target : "";
  if (!text || text.length > 72 || !Object.hasOwn(canvas.components, target)) return null;
  return <Callout text={text} target={target} />;
}

function Callout({ text, target }: { text: string; target: string }) {
  const anchor = useRef<HTMLDivElement>(null);
  const [placement, place] = useState<Placement>();
  const [closed, close] = useState(false);

  useEffect(() => {
    const root = anchor.current?.parentElement;
    const scroll = root?.closest(".canvas-scroll");
    if (!root || !scroll || closed) return;
    let frame = 0;
    const update = () => {
      const box = root.getBoundingClientRect();
      if (!box.width) return;
      const hosts = Array.from(root.querySelectorAll<Host>("*")).filter(el =>
        el.localName.startsWith("a2ui-") && el.node?.componentId === target);
      // React hosts use display:contents. Measure the first visible rendered child.
      const rects = hosts.map(host => {
        const element = host.offsetWidth ? host : host.firstElementChild;
        return element?.getBoundingClientRect();
      }).filter(rect => rect?.width && rect.height);
      const rect = rects[0];
      if (!rect || rects.length !== 1) return place(undefined);
      const bounds = scroll.getBoundingClientRect();
      const left = rect.left - box.left;
      const right = box.right - rect.right;
      const side = left <= right ? "left" : "right";
      const room = side === "left" ? box.left - bounds.left : bounds.right - box.right;
      const edge = Math.min(left, right);
      const top = rect.top - box.top - (anchor.current?.offsetHeight ?? 0) + Math.min(150, rect.height * .55) - 112;
      if (room < 188 || edge > 20 || top < -24) {
        place({ side: "inline", top: 0, width: 0 });
      } else {
        place({ side, top, width: Math.min(256, room - 46) });
      }
    };
    const schedule = () => {
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(update);
    };
    const resize = new ResizeObserver(schedule);
    resize.observe(root);
    resize.observe(scroll);
    const changes = new MutationObserver(schedule);
    changes.observe(root, { childList: true, subtree: true });
    // Stop watching asynchronous mounts once the initial workspace has settled.
    const timeout = setTimeout(() => changes.disconnect(), 10000);
    const dismiss = () => close(true);
    const escape = (event: KeyboardEvent) => {
      if (event.key === "Escape" && root.offsetWidth) dismiss();
    };
    root.addEventListener("click", dismiss);
    root.addEventListener("input", dismiss);
    document.addEventListener("keydown", escape);
    schedule();
    return () => {
      cancelAnimationFrame(frame);
      clearTimeout(timeout);
      changes.disconnect();
      resize.disconnect();
      root.removeEventListener("click", dismiss);
      root.removeEventListener("input", dismiss);
      document.removeEventListener("keydown", escape);
    };
  }, [target, closed]);

  if (closed) return null;
  return <div ref={anchor} className="guide-anchor">
    {placement && <button type="button" className="task-guide" data-side={placement.side}
      style={placement.width ? { width: placement.width, top: placement.top } : undefined}
      aria-label={text + " — Скрыть подсказку"} onClick={() => close(true)}>
      {text}
      {placement.side !== "inline" && <svg aria-hidden="true" viewBox="0 0 168 88">
        <path d="M5 2 C 10 65 96 108 160 64 M148 62 L160 64 L158 76" />
      </svg>}
    </button>}
  </div>;
}
