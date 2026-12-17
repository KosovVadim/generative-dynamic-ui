import { ArrowLeft, ChevronRight, Layers, SlidersHorizontal, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Api, errorText, type BYOK, type ContextOptions, type MemoryItem } from "../lib/api";
import { MobileSheet } from "./mobile-sheet";

const storage = "forma-context-v1";
export function useContextOptions() {
  const [options, set] = useState<ContextOptions>({use_memory:true, use_documents:true});
  useEffect(() => {
    try {
      const flags = JSON.parse(localStorage.getItem(storage) ?? "{}");
      set({use_memory:flags.use_memory !== false, use_documents:flags.use_documents !== false});
    } catch { /* Storage is optional. */ }
  }, []);
  return [options, (flags: ContextOptions) => {
    set(flags);
    try { localStorage.setItem(storage, JSON.stringify(flags)); } catch { /* Keep in session. */ }
  }] as const;
}

type Props = {
  api: Api; mobile: boolean; visible: boolean; demo: boolean; dismiss: () => void;
  active?: BYOK; apply: (settings?: BYOK) => void;
  options: ContextOptions; update: (flags: ContextOptions) => void;
  sources: {title:string; url:string}[];
};

const titles = {root:"Настройки", generation:"Генерация", memory:"Память и знания"};

export function Settings(props: Props) {
  const {visible, api, demo, options, update, active, dismiss} = props;
  const [page, go] = useState<keyof typeof titles>("root");
  const [items, setItems] = useState<MemoryItem[]>();
  const [docs, setDocs] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [reload, retry] = useState(0);
  useEffect(() => {
    if (!visible) {
      // Keep the previous page intact while the sheet slides away.
      const timer = window.setTimeout(() => go("root"), 530);
      return () => window.clearTimeout(timer);
    }
    if (demo || page === "root") return;
    let live = true;
    setError("");
    setItems(undefined);
    api.memory().then(rows => { if (live) setItems(rows); })
      .catch(e => { if (live) setError(errorText(e)); });
    if (page === "memory") api.knowledge().then(rows => { if (live) setDocs(rows); })
      .catch(e => { if (live) setError(errorText(e)); });
    return () => { live = false; };
  }, [visible, demo, api, page, reload]);

  const records = (instructions: boolean) => <>
    {error && <p role="alert">{error} <button onClick={() => retry(reload+1)}>Повторить</button></p>}
    {items ? <MemoryEditor api={api} instructions={instructions}
      items={items.filter(i => (i.category === "instructions") === instructions)}
      refresh={() => retry(x=>x+1)} /> : !error && <p role="status">Загрузка…</p>}
  </>;
  const action = <button className="task-new" aria-label={page==="root"?"Закрыть настройки":"Назад"}
    onClick={page==="root"?dismiss:()=>go("root")}>{page==="root"?<X size={19}/>:<ArrowLeft size={20}/>}</button>;
  const content = <div className="settings-page" data-page={page} key={page}>
    {page==="root" ? <>
      <button className="settings-link" onClick={()=>go("generation")}><SlidersHorizontal/>
        <span>Генерация<small>{active?.model ?? "Модель и инструкции"}</small></span><ChevronRight/></button>
      <button className="settings-link" onClick={()=>go("memory")}><Layers/>
        <span>Память и знания<small>Сведения и документы</small></span><ChevronRight/></button>
    </> : <>
      {demo && <p>Настройки генерации и памяти доступны в основной версии Forma.</p>}
      {!demo && (page==="generation" ? <>
        <ProviderSettings active={active} apply={props.apply}/>
        {records(true)}
      </> : <>
        <section>
          <label className="context-toggle">Использовать память<input type="checkbox" role="switch" checked={options.use_memory}
            onChange={e=>update({...options,use_memory:e.target.checked})}/></label>
          <p>Учитывать сохранённые сведения в новых запросах. Инструкции действуют отдельно.</p>
          <label className="context-toggle">Поиск по документам<input type="checkbox" role="switch" checked={options.use_documents}
            onChange={e=>update({...options,use_documents:e.target.checked})}/></label>
          <p>Искать ответы в базе знаний Forma. Оба переключателя действуют в этом браузере.</p>
        </section>
        {records(false)}
        {!!docs.length && <section><h3>База знаний Forma</h3>{docs.map(doc=><div className="guide-name" key={doc}>{doc}</div>)}</section>}
      </>)}
      {page==="memory" && !!props.sources.length && <section><h3>Источники этой задачи</h3>
        {props.sources.map(({url,title})=><a className="guide-name" key={url} href={url} target="_blank" rel="noreferrer">{title}</a>)}</section>}
    </>}
  </div>;
  return props.mobile
    ? <MobileSheet visible={visible} dismiss={dismiss} title={titles[page]} action={page === "root" ? undefined : action} className="settings-sheet">{content}</MobileSheet>
    : <aside className="side-panel right-panel settings-panel" aria-label="Настройки" inert={!visible}>
        <header><h2>{titles[page]}</h2>{action}</header>{content}
      </aside>;
}

function MemoryEditor({api, instructions, items, refresh}: {
  api: Api; instructions: boolean; items: MemoryItem[]; refresh: () => void;
}) {
  const [edit, setEdit] = useState<{item?:MemoryItem; value:string; remove?:boolean}>();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  async function commit() {
    if (!edit || saving) return;
    setSaving(true);
    try {
      await api.changeMemory(edit.item?.category ?? (instructions?"instructions":"general"),
        edit.remove ? null : edit.value.trim(), edit.item);
      refresh();
    } catch(e) { setError(errorText(e)); }
    finally { setSaving(false); }
  }
  return <section>
    <h3>{instructions?"Пользовательские инструкции":"Сохранённые сведения"}</h3>
    {instructions && <p>Как учитывать ваши предпочтения при генерации. Инструкции передаются выбранной модели.</p>}
    {!instructions && !items.length && <p>Здесь появятся сведения, которые вы разрешите запомнить.</p>}
    {items.map(item=><div key={item.id} className="memory-entry">
      {item.value}
      {!edit && <div><button onClick={()=>setEdit({item,value:item.value})}>Изменить</button>
        <button onClick={()=>setEdit({item,value:item.value,remove:true})}>Удалить</button></div>}
    </div>)}
    {error && <p role="alert">{error}</p>}
    {edit ? <>
      {edit.remove ? <p>Удалить «{edit.value}» из памяти?</p>
        : <textarea aria-label={instructions?"Инструкция":"Сведения"} maxLength={400} rows={4} value={edit.value}
            onChange={e=>setEdit({...edit,value:e.target.value})}/>}
      <div className="memory-actions">
        <button disabled={saving} onClick={()=>{setEdit(undefined);setError("");}}>Отмена</button>
        <button disabled={saving || !edit.value.trim()} onClick={commit}>{edit.remove?"Подтвердить удаление":"Сохранить"}</button>
      </div>
    </> : <button className="memory-add" onClick={()=>setEdit({value:""})}>{instructions?"Добавить инструкцию":"Добавить сведения"}</button>}
  </section>;
}

function ProviderSettings({ active, apply }: { active?: BYOK; apply: (settings?: BYOK) => void }) {
  const [baseUrl, setBaseUrl] = useState(active?.base_url ?? "");
  const [model, setModel] = useState(active?.model ?? "");
  const [key, setKey] = useState("");
  const canApply = baseUrl.trim().startsWith("https://") && key.trim().length >= 8
    && /^[a-zA-Z0-9._:/-]+$/.test(model.trim());

  return <form className="provider-settings" onSubmit={event => {
    event.preventDefault();
    if (!canApply) return;
    apply({ base_url: baseUrl.trim(), model: model.trim(), api_key: key.trim() });
    setKey("");
  }}>
    <h3>Модель генерации</h3>
    <p role="status">{active ? `${active.base_url} · ${active.model}` : "Модель по умолчанию"}</p>
    <label>Base URL<input type="url" required autoComplete="url" maxLength={300}
      value={baseUrl} placeholder="https://api.deepseek.com/v1" onChange={e => {
        setBaseUrl(e.target.value);
        setKey("");
      }} /></label>
    <label>ID модели<input autoCapitalize="none" spellCheck={false} value={model} placeholder="deepseek-chat" maxLength={160} required onChange={e => setModel(e.target.value)} /></label>
    <label>API-ключ<input type="password" autoComplete="off" value={key} maxLength={512} required onChange={e => setKey(e.target.value)} /></label>
    <p>Ключ действует до перезагрузки вкладки. Запросы, инструкции и включённый контекст передаются на указанный адрес.</p>
    <button type="submit" disabled={!canApply}>Использовать ключ</button>
    {active && <button type="button" onClick={() => { apply(); setKey(""); }}>Вернуть модель по умолчанию</button>}
  </form>;
}
