import { Check, ChevronRight, Plus, X } from "lucide-react";
import { MobileSheet } from "./mobile-sheet";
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
  return <MobileSheet hideTitle visible={props.visible} dismiss={props.dismiss} title="Открытые вкладки"
    action={<button className="task-new" aria-label="Новая вкладка" onClick={props.create}><Plus size={22} /></button>}>
      <div className="task-grid">
        {props.tabs.map(tab => {
          const title = tab.submitted ? tab.title : tab.draft.trim() || tab.title;
          const {src, style, tint, label} = describeTask(title, props.identity(tab.id));
          return <div key={tab.id} className="task-card"
            style={{backgroundImage: `radial-gradient(ellipse 76% 91% at 18% 0%, ${tint}, transparent)`}}>
            <button className="task-open" aria-current={props.active === tab.id} onClick={() => {
              props.select(tab.id);
              props.dismiss();
            }}>
              <img src={src} style={style} alt="" draggable={false} />
              <b>{title}</b>
              <small>{tab.busy ? "В работе" : !tab.submitted ? "Черновик" : label && title !== label ? label : "Вкладка"}
                {props.active === tab.id && <Check size={15} strokeWidth={2.5} aria-hidden="true" />}
              </small>
            </button>
            <button className="task-close" aria-label={`Закрыть «${title}»`} onClick={() => props.close(tab.id)}><X size={16}/></button>
          </div>;
        })}
      </div>
      <h3>История</h3>
      <HistoryRows {...props} />
  </MobileSheet>;
}

export function HistoryRows(props: Pick<Props, "history" | "error" | "reopen" | "dismiss">) {
  return <>
      {props.error && <p role="status">{props.error}</p>}
      {!props.history.length && !props.error && <p>Здесь появятся сохранённые задачи.</p>}
      {props.history.map(item => {
        const {src, style, label} = describeTask(item.title, item.id);
        return <button className="task-row" title={item.title} key={item.id} onClick={async () => {
          if (await props.reopen(item.id)) props.dismiss();
        }}>
          <img src={src} style={style} alt="" loading="lazy" />
          <span><b>{item.title}</b>{label && label !== item.title && <small>{label}</small>}</span>
          <ChevronRight size={17} />
        </button>;
      })}
  </>;
}
