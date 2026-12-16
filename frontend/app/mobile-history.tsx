import { ChevronRight, Plus, X } from "lucide-react";
import { useLayoutEffect, useRef, type PointerEvent } from "react";
import { describeTask } from "../lib/task-icon";
import type { Tab } from "../lib/workspaces";

type Entry = { id: string; title: string };
type Props = {
  visible: boolean;
  active: string;
  tabs: Tab[];
  history: Entry[];
  error: string;
  identity: (id: string) => string;
  dismiss: () => void;
  create: () => void;
  select: (id: string) => void;
  close: (id: string) => void;
  reopen: (id: string) => Promise<boolean>;
};

export function MobileHistory(props: Props) {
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
  }, [props.visible]);

  function release(e: PointerEvent<HTMLElement>) {
    if (start.current === null) return;
    const distance = e.clientY - start.current;
    dragged.current = Math.abs(distance) > 5;
    start.current = null;
    dialog.current!.style.removeProperty("transition");
    dialog.current!.style.removeProperty("translate");
    if (e.type === "pointerup" && distance > 70) props.dismiss();
  }

  return <dialog ref={dialog} className="task-sheet" aria-label="Вкладки и история"
    onCancel={e => { e.preventDefault(); props.dismiss(); }}
    onClick={e => { if (e.target === e.currentTarget && e.clientY < e.currentTarget.getBoundingClientRect().top) props.dismiss(); }}>
    <header onPointerDown={e => {
      if (!e.isPrimary || e.button !== 0 || (e.target as Element).closest(".task-new")) return;
      dragged.current = false;
      start.current = e.clientY;
      (e.target as Element).setPointerCapture(e.pointerId);
      dialog.current!.style.transition = "none";
    }} onPointerMove={e => {
      if (start.current !== null && e.isPrimary) dialog.current!.style.translate = "0 " + Math.max(0, e.clientY - start.current) + "px";
    }} onPointerUp={release} onPointerCancel={release}>
      <button className="task-handle" aria-label="Скрыть историю" onClick={e => { if (!e.detail || !dragged.current) props.dismiss(); }} />
      <h2>Открытые вкладки</h2>
      <button className="task-new" aria-label="Новая вкладка" onClick={props.create}><Plus size={22} /></button>
    </header>
    <div className="task-scroll" ref={list}>
      <div className="task-grid">
        {props.tabs.map(tab => {
          const title = tab.submitted ? tab.title : tab.draft.trim() || tab.title;
          const {src, style, tint, label} = describeTask(title, props.identity(tab.id));
          return <div key={tab.id} className="task-card" data-active={props.active === tab.id}
            style={{backgroundImage: `radial-gradient(ellipse 76% 91% at 18% 0%, ${tint}, transparent)`}}>
            <button className="task-open" aria-current={props.active === tab.id} onClick={() => {
              props.select(tab.id);
              props.dismiss();
            }}>
              <img src={src} style={style} alt="" draggable={false} />
              <b>{title}</b>
              <small>{tab.busy ? "В работе" : !tab.submitted ? "Черновик" : label && title !== label ? label : "Вкладка"}</small>
            </button>
            <button className="task-close" aria-label={`Закрыть «${title}»`} onClick={() => props.close(tab.id)}><X size={16}/></button>
          </div>;
        })}
      </div>
      <h3>История</h3>
      {props.error && <p role="status">{props.error}</p>}
      {!props.history.length && !props.error && <p>Здесь появятся сохранённые задачи.</p>}
      {props.history.map(item => {
        const {src, style, label} = describeTask(item.title, item.id);
        return <button className="task-row" key={item.id} onClick={async () => {
          if (await props.reopen(item.id)) props.dismiss();
        }}>
          <img src={src} style={style} alt="" loading="lazy" />
          <span><b>{item.title}</b>{label && label !== item.title && <small>{label}</small>}</span>
          <ChevronRight size={17} />
        </button>;
      })}
    </div>
  </dialog>;
}
