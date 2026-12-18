import { useEffect, useState, type RefObject } from "react";

const hintKey = "forma-focus-hint-v1";
const interactive = [
  ".generated-map", ".leaflet-container", "canvas", "svg", "video", "iframe",
  "[data-drag]", "[data-action]", "[draggable=true]", "[contenteditable=true]",
  "input", "select", "textarea", "button", "a", "[role=slider]", "[role=button]",
].join(",");

function distance(touches: TouchList) {
  const [a, b] = [touches[0], touches[1]];
  return Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
}

export function MobileFocus({ canvas, focused, change, generated }: {
  canvas: RefObject<HTMLDivElement | null>;
  focused: boolean;
  change: (value: boolean) => void;
  generated: boolean;
}) {
  const [hint, setHint] = useState(false);

  useEffect(() => {
    if (!generated || focused) return;
    try {
      if (localStorage.getItem(hintKey)) return;
    } catch { return; }
    const show = window.setTimeout(() => {
      if (document.hidden || document.querySelector("dialog[open], [data-chat=true]")) return;
      setHint(true);
      try { localStorage.setItem(hintKey, "1"); } catch { /* Private browsing */ }
    }, 1400);
    const hide = window.setTimeout(() => setHint(false), 8800);
    return () => {
      clearTimeout(show);
      clearTimeout(hide);
      setHint(false);
    };
  }, [generated, focused]);

  useEffect(() => {
    const host = canvas.current;
    if (!host) return;
    let initial = 0;
    function reset() { initial = 0; }
    function start(event: TouchEvent) {
      reset();
      if (event.touches.length !== 2 || !event.cancelable || event.defaultPrevented ||
          (window.visualViewport?.scale ?? 1) > 1.01) return;
      for (const touch of Array.from(event.touches)) {
        if (!(touch.target instanceof Element) || !host?.contains(touch.target) ||
            touch.target.closest(interactive)) return;
      }
      initial = distance(event.touches);
      event.preventDefault();
    }
    function move(event: TouchEvent) {
      if (!initial || event.touches.length !== 2) return;
      if (event.cancelable) event.preventDefault();
      const delta = distance(event.touches) - initial;
      if ((focused ? -delta : delta) < Math.max(34, initial * .16)) return;
      reset();
      change(!focused);
    }
    const controller = new AbortController();
    const options = { passive: false, signal: controller.signal };
    host.addEventListener("touchstart", start, options);
    host.addEventListener("touchmove", move, options);
    host.addEventListener("touchend", reset, options);
    host.addEventListener("touchcancel", reset, options);
    return () => controller.abort();
  }, [canvas, focused, change]);

  if (focused) return <button className="focus-handle" aria-label="Вернуть панели"
    onClick={() => change(false)} />;
  return hint ? <button className="focus-hint" onClick={() => setHint(false)}>
    Разведите два пальца, чтобы скрыть панели.<br/>Сведите, чтобы вернуть.
  </button> : null;
}
