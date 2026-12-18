import { createContext, useContext, useLayoutEffect, useRef } from "react";

export const Streaming = createContext(false);

export function StreamText({ text }: { text: string }) {
  const streaming = useContext(Streaming);
  if (!streaming || typeof text !== "string") return <>{text}</>;
  return <Words text={text} />;
}

function Words({ text }: { text: string }) {
  const host = useRef<HTMLSpanElement>(null);
  useLayoutEffect(() => {
    const root = host.current?.closest(".generated-surface");
    if (!root || root.closest("[data-motion=false]") ||
        window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;

    // Share one timeline across paragraphs that arrived in the same frame.
    const fresh = root.querySelectorAll<HTMLElement>(".stream-word:not([data-shown])");
    const step = Math.min(42, 1800 / Math.max(1, fresh.length));
    const now = performance.now();
    const start = Math.max(now, Number(root.getAttribute("data-next-word")));
    fresh.forEach((word, i) => {
      word.dataset.shown = "";
      word.animate([{ opacity: 0 }, { opacity: 1 }], {
        delay: Math.min(1800, start - now + i * step),
        duration: 185, easing: "ease-out", fill: "backwards",
      });
    });
    if (fresh.length) root.setAttribute("data-next-word", String(Math.min(now + 1800, start + fresh.length * step)));
  }, [text]);
  return <span ref={host}>{text.split(/(\s+)/).map((part, i) => i % 2 || !part ? part :
    <span key={i} className="stream-word">{part}</span>
  )}</span>;
}
