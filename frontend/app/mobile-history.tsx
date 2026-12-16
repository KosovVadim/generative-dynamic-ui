import { Check, Plus, X } from "lucide-react";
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
  return <MobileSheet hideTitle className="tabs-sheet" visible={props.visible} dismiss={props.dismiss} title="Галерея задач"
    action={<button className="task-new" onClick={props.create}><Plus size={20} aria-hidden="true" />Новая задача</button>}>
      <div className="task-grid">
        {[
          ...[...props.tabs].reverse().map(tab => ({
            id: tab.id, tab, title: tab.submitted ? tab.title : tab.draft.trim() || tab.title,
          })),
          ...props.history.map(item => ({ ...item, tab: undefined })),
        ].map(({id, tab, title}) => {
          const {src, style, tint, label} = describeTask(title, tab ? props.identity(id) : id);
          const current = !!tab && props.active === id;
          return <div key={id} className="task-card"
            style={{backgroundImage: `radial-gradient(ellipse 76% 91% at 18% 0%, ${tint}, transparent)`}}>
            <button className="task-open" aria-current={current} onClick={async () => {
              if (tab) props.select(id);
              else if (!await props.reopen(id)) return;
              props.dismiss();
            }}>
              <img src={src} style={style} alt="" draggable={false} loading="lazy" />
              <b>{title}</b>
              <small>{tab?.busy ? "В работе" : tab && !tab.submitted ? "Черновик" : label && title !== label ? label : "Задача"}
                {current && <Check size={15} strokeWidth={2.5} aria-hidden="true" />}
              </small>
            </button>
            {tab && !tab.submitted && !tab.busy && <button className="task-close" aria-label={`Закрыть «${title}»`} onClick={() => props.close(id)}><X size={16}/></button>}
          </div>;
        })}
      </div>
      {props.error && <p role="status">{props.error}</p>}
  </MobileSheet>;
}
