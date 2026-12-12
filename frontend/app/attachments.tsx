"use client";

import { getSvgPath } from "figma-squircle";
import { X } from "lucide-react";
import { useEffect, useId, useLayoutEffect, useRef, useState, useSyncExternalStore, type ChangeEvent, type KeyboardEvent, type ReactNode } from "react";

export type Attachment = { id: string; file: File };

const touchTray = "(max-width: 670px) and (pointer: coarse)";
function subscribeToTouchTray(callback: () => void) {
  const media = window.matchMedia(touchTray);
  media.addEventListener("change", callback);
  return () => media.removeEventListener("change", callback);
}
export function useTouchAttachmentTray() {
  return useSyncExternalStore(subscribeToTouchTray, () => window.matchMedia(touchTray).matches, () => false);
}

function AttachmentIcon({ name }: { name: "plus" | "image" | "file" | "camera" }) {
  // Original vectors from Mysl's AttachmentComposer (Mindex-cloud 40942d78).
  // eslint-disable-next-line @next/next/no-img-element
  return <img src={`/icons/attachments/${name}.svg`} alt="" draggable={false} />;
}

function AttachmentPreview({ file }: { file: File }) {
  const [preview, setPreview] = useState("");

  useEffect(() => {
    if (!/^image\/(?:avif|gif|jpe?g|png|webp|bmp)$/i.test(file.type)) return;
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);

  return <span className="attachment-preview" aria-hidden="true">
    {preview
      // eslint-disable-next-line @next/next/no-img-element
      ? <img src={preview} alt="" draggable={false} onError={() => setPreview("")} />
      : <AttachmentIcon name="file" />}
  </span>;
}

export function AttachmentComposer({ open, touch, onOpen, files, onAdd, onRemove, children }: {
  open: boolean; touch: boolean; onOpen: (open: boolean) => void; files: Attachment[];
  onAdd: (files: File[]) => void; onRemove: (id: string) => void; children: ReactNode;
}) {
  const id = useId();
  const shell = useRef<HTMLDivElement>(null);
  const surface = useRef<SVGPathElement>(null);
  const space = useRef<HTMLDivElement>(null);
  const menu = useRef<HTMLDivElement>(null);
  const row = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const firstOption = useRef<HTMLButtonElement>(null);
  const photos = useRef<HTMLInputElement>(null);
  const documents = useRef<HTMLInputElement>(null);
  const camera = useRef<HTMLInputElement>(null);
  const gesture = useRef<{ id: number; y: number; time: number; height: number } | null>(null);
  const suppressClick = useRef(false);
  const [dragHeight, setDragHeight] = useState<number>();

  useLayoutEffect(() => {
    const node = shell.current;
    const inputRow = row.current;
    if (!node || !inputRow) return;

    function measure() {
      if (!node || !inputRow) return;
      const style = getComputedStyle(node);
      const width = parseFloat(style.width);
      const height = parseFloat(style.height);
      if (!width || !height) return;
      const radius = Math.min(inputRow.offsetHeight, node.closest<HTMLElement>(".composer-anchor")?.offsetHeight ?? inputRow.offsetHeight) / 2;
      const fraction = Math.min(1, (space.current?.offsetHeight ?? 0) / 126);
      const expandedRadius = Math.min(36, 33.333333 * width / 373);
      // Keep the fill and hit-testing contour in sync with the current animation frame.
      const path = getSvgPath({
        width, height,
        cornerRadius: radius + (expandedRadius - radius) * fraction, cornerSmoothing: 0.6 * fraction,
      });
      surface.current?.setAttribute("d", path);
      node.style.clipPath = `path('${path}')`;
    }
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    observer.observe(inputRow);
    measure();
    return () => observer.disconnect();
  }, [touch]);

  useEffect(() => {
    if (open) firstOption.current?.focus({ preventScroll: true });
  }, [open, touch]);

  useEffect(() => {
    if (!open || touch) return;
    function dismiss(event: Event) {
      if (!(event.target instanceof Node)) return;
      if (!menu.current?.contains(event.target) && !trigger.current?.contains(event.target)) onOpen(false);
    }
    document.addEventListener("pointerdown", dismiss);
    document.addEventListener("focusin", dismiss);
    return () => {
      document.removeEventListener("pointerdown", dismiss);
      document.removeEventListener("focusin", dismiss);
    };
  }, [open, touch, onOpen]);

  function close() {
    trigger.current?.focus({ preventScroll: true });
    onOpen(false);
  }

  function picked(event: ChangeEvent<HTMLInputElement>) {
    const selection = Array.from(event.currentTarget.files ?? []);
    event.currentTarget.value = "";
    if (selection.length) onAdd(selection);
  }

  const actions = [
    { name: "Фото", icon: "image", input: photos },
    { name: "Файл", icon: "file", input: documents },
    { name: "Камера", icon: "camera", input: camera },
  ] as const;

  function option(action: (typeof actions)[number], index: number) {
    return <button key={action.icon} type="button" ref={index === 0 ? firstOption : undefined}
      role={touch ? undefined : "menuitem"} tabIndex={touch ? undefined : -1}
      onClick={() => { action.input.current?.click(); close(); }}><span><AttachmentIcon name={action.icon} /></span>{action.name}</button>;
  }

  function handleMenuKey(event: KeyboardEvent<HTMLDivElement>) {
    const items = Array.from(event.currentTarget.querySelectorAll<HTMLButtonElement>('[role="menuitem"]'));
    const index = items.findIndex(item => item === document.activeElement);
    switch (event.key) {
      case "Escape":
        close();
        break;
      case "Tab":
        onOpen(false);
        (event.shiftKey ? trigger.current : row.current?.querySelector("textarea"))?.focus();
        break;
      case "Home":
        items[0]?.focus();
        break;
      case "End":
        items.at(-1)?.focus();
        break;
      case "ArrowDown":
        items[(index + 1) % items.length]?.focus();
        break;
      case "ArrowUp":
        items[(index - 1 + items.length) % items.length]?.focus();
        break;
      default:
        return;
    }
    event.preventDefault();
    event.stopPropagation();
  }

  return <>
    <div ref={shell} className="attachment-shell" data-attachments-open={open && touch}
      role={open && touch ? "dialog" : undefined} aria-modal={open && touch || undefined} aria-label={open && touch ? "Вложения" : undefined}
      onKeyDown={event => {
        if (!open || !touch) return;
        if (event.key === "Escape") {
          event.preventDefault();
          event.stopPropagation();
          close();
        } else if (event.key === "Tab") {
          const controls = Array.from(event.currentTarget.querySelectorAll<HTMLElement>("button:not(:disabled), textarea:not(:disabled)"));
          const edge = event.shiftKey ? controls[0] : controls.at(-1);
          if (document.activeElement === edge) {
            event.preventDefault();
            (event.shiftKey ? controls.at(-1) : controls[0])?.focus();
          }
        }
      }}>
      <svg className="attachment-surface" width="100%" height="100%" aria-hidden="true"><path ref={surface} /></svg>
      {touch && <div id={id} ref={space} className="attachment-space" inert={!open} aria-hidden={!open}
        data-dragging={dragHeight !== undefined} style={{ height: dragHeight }}>
        <button className="attachment-handle" type="button" aria-label="Свернуть панель вложений"
          onClick={() => { if (!suppressClick.current) close(); suppressClick.current = false; }}
          onPointerDown={event => {
            if (event.button !== 0 || !space.current) return;
            suppressClick.current = false;
            gesture.current = { id: event.pointerId, y: event.clientY, time: performance.now(), height: space.current.offsetHeight };
            event.currentTarget.setPointerCapture(event.pointerId);
          }}
          onPointerMove={event => {
            const start = gesture.current;
            if (start?.id === event.pointerId) setDragHeight(Math.max(0, start.height - Math.max(0, event.clientY - start.y)));
          }}
          onPointerUp={event => {
            const start = gesture.current;
            if (start?.id !== event.pointerId) return;
            const distance = event.clientY - start.y;
            const velocity = distance / Math.max(1, performance.now() - start.time);
            gesture.current = null;
            suppressClick.current = Math.abs(distance) > 5;
            setDragHeight(undefined);
            if (distance > 40 || (distance > 12 && velocity > 0.5)) close();
          }}
          onPointerCancel={() => { gesture.current = null; setDragHeight(undefined); }}><span /></button>
        <div className="attachment-actions">{actions.map(option)}</div>
      </div>}
      <input type="file" ref={photos} accept="image/*,video/*" multiple hidden onChange={picked} />
      <input type="file" ref={documents} multiple hidden onChange={picked} />
      <input type="file" ref={camera} accept="image/*" capture="environment" hidden onChange={picked} />
      {files.length > 0 && <div className="attachment-tray">
        <ul className="attachment-list" aria-label="Вложения в черновике">
          {files.map(({ id, file }) => <li className="attachment-chip" key={id}>
            <AttachmentPreview file={file} />
            <span className="attachment-name" dir="auto" title={file.name}>{file.name}</span>
            <button type="button" aria-label={`Убрать ${file.name}`} onClick={() => {
              trigger.current?.focus();
              onRemove(id);
            }}><X size={14} /></button>
          </li>)}
        </ul>
        <p>Пока отправляется только текст</p>
      </div>}
      <div className="composer-row" ref={row}>
        <button ref={trigger} className="composer-add" type="button" aria-label={open ? "Закрыть вложения" : "Добавить вложения"}
          aria-haspopup={touch ? "dialog" : "menu"} aria-expanded={open} aria-controls={id}
          onClick={() => open ? close() : onOpen(true)} onKeyDown={event => {
            if (!touch && event.key === "ArrowDown") { event.preventDefault(); onOpen(true); firstOption.current?.focus(); }
          }}>
          <AttachmentIcon name="plus" />
        </button>
        {children}
      </div>
    </div>
    {!touch && <div id={id} ref={menu} className="attachment-menu" role="menu" aria-label="Добавить вложения"
      data-open={open} aria-hidden={!open} inert={!open} onKeyDown={handleMenuKey}>
      {actions.slice(0, 2).map(option)}
    </div>}
  </>;
}
