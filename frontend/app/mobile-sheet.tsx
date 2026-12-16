import { useLayoutEffect, useRef, type PointerEvent, type ReactNode } from "react";

export function MobileSheet(props: {
  visible: boolean;
  title: string;
  hideTitle?: boolean;
  className?: string;
  dismiss: () => void;
  action?: ReactNode;
  children: ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const start = useRef<number | null>(null);
  const dragged = useRef(false);
  const list = useRef<HTMLDivElement>(null);
  useLayoutEffect(() => {
    const node = dialog.current!;
    if (props.visible) {
      node.showModal();
      list.current!.scrollTop = 0;
      list.current!.querySelector('[aria-current=true]')?.scrollIntoView({block: "nearest"});
    } else node.close();
    start.current = null;
    node.style.removeProperty("translate");
    node.style.removeProperty("transition");
  }, [props.visible, props.title]);

  function release(e: PointerEvent<HTMLElement>) {
    if (start.current === null) return;
    const distance = e.clientY - start.current;
    dragged.current = Math.abs(distance) > 5;
    start.current = null;
    dialog.current!.style.removeProperty("transition");
    dialog.current!.style.removeProperty("translate");
    if (e.type === "pointerup" && distance > 70) props.dismiss();
  }

  return <dialog ref={dialog} className={`task-sheet ${props.className ?? ""}`} aria-label={props.title}
    onCancel={e => { e.preventDefault(); props.dismiss(); }}
    onClick={e => { if (e.target !== e.currentTarget) return;
      const rect = e.currentTarget.getBoundingClientRect();
      if (e.clientY < rect.top || e.clientY > rect.bottom || e.clientX < rect.left || e.clientX > rect.right) props.dismiss(); }}>
    <header className={props.hideTitle ? "sheet-compact" : undefined} onPointerDown={e => {
      if (!e.isPrimary || e.button !== 0 || (e.target as Element).closest(".task-new")) return;
      dragged.current = false;
      start.current = e.clientY;
      (e.target as Element).setPointerCapture(e.pointerId);
      dialog.current!.style.transition = "none";
    }} onPointerMove={e => {
      if (start.current !== null && e.isPrimary) dialog.current!.style.translate = "0 " + Math.max(0, e.clientY - start.current) + "px";
    }} onPointerUp={release} onPointerCancel={release}>
      <button className="task-handle" aria-label="Скрыть панель" onClick={e => { if (!e.detail || !dragged.current) props.dismiss(); }} />
      {!props.hideTitle && <h2>{props.title}</h2>}
      {props.action}
    </header>
    <div className="task-scroll" ref={list}>
      {props.children}
    </div>
  </dialog>;
}
