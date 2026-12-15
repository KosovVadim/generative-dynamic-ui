"use client";

import { ProgramStatus, prepareProgram } from "../lib/program-start";
import { ArrowUp, Check, StopCircle, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import dynamic from "next/dynamic";
import { flushSync } from "react-dom";
import { localRoute, type BYOK } from "../lib/api";
import { demoCatalogId } from "../lib/demo";
import { demoCatalog } from "../lib/catalog";
import type { Source, WebReport } from "../lib/protocol";
import { useWorkspaces, type Tab } from "../lib/workspaces";
import { Scenarios } from "./scenarios";
import { AttachmentComposer, type Attachment } from "./attachments";

const Surface = dynamic(() => import("../lib/surface"), { ssr: false });
const demoSpec = demoCatalog(demoCatalogId);

function webLink(value: string) {
  try {
    const url = new URL(value);
    if (["https:", "http:"].includes(url.protocol) && !url.username && !url.password) return url;
  } catch { /* Invalid URL in saved history. */ }
}

function sourceLink(source: Source) {
  return source.kind === "web" ? webLink(source.url)?.href : localRoute(source.url, "/sources/");
}

const webStatusText: Record<WebReport["status"], string> = {
  ok: "Варианты по открытым источникам",
  partial: "Варианты по прочитанным источникам",
  empty: "Поиск не нашёл страниц по этому запросу. Попробуйте изменить условия.",
  unreadable: "Поиск нашёл страницы, но сервер не смог прочитать их содержимое.",
  unavailable: "Сервис веб-поиска недоступен. Попробуйте отправить запрос позже.",
  unconfigured: "Веб-поиск пока не настроен на сервере.",
  unconfirmed: "Не удалось подтвердить варианты, которые подходят под ваши условия.",
};

function WebResults({ report, sources, collapsible = false }: { report: WebReport; sources: Source[]; collapsible?: boolean }) {
  const links = (report.unverified_links ?? []).flatMap(value => {
    const url = webLink(value);
    return url ? [url] : [];
  });
  const count = report.findings.length || links.length;
  const body = <>
    <p role="status">{webStatusText[report.status]}</p>
    {links.length > 0 && <>
      <p><strong>Ссылки из выдачи · не проверены</strong></p>
      <ul>{links.map(url => <li key={url.href}>
        <a href={url.href} target="_blank" rel="noreferrer">{url.hostname}{url.pathname === "/" ? "" : url.pathname}</a>
      </li>)}</ul>
    </>}
    {report.findings.length > 0 && <ul>{report.findings.map(row => {
      const source = sources.find(item => item.id === row.source_id);
      const href = source && sourceLink(source);
      const title = row.title || source?.title || "Источник";
      const fields = [row.capacity, row.price, row.availability];
      return <li key={row.source_id}>
        <h3>{href ? <a href={href} target="_blank" rel="noreferrer">{title}</a> : title}</h3>
        {(!report.venues || !fields.includes(row.quote)) && <blockquote>{row.quote}</blockquote>}
        {!report.venues && row.price && row.price !== row.quote && <p>{row.price}</p>}
        {report.venues && <dl>
          <div><dt>Вместимость</dt><dd>{row.capacity || "Уточнить у площадки"}</dd></div>
          <div><dt>Цена</dt><dd>{row.price || "Уточнить у площадки"}</dd></div>
          <div><dt>Доступность</dt><dd>{row.availability || "Уточнить у площадки"}</dd></div>
        </dl>}
      </li>;
    })}</ul>}
  </>;
  if (collapsible) {
    return <details className="clarification web-results web-results-collapsible" aria-label="Результаты веб-поиска">
      <summary>{report.findings.length > 0 ? `Проверенные источники (${count})` : `Источники и ссылки (${count})`}</summary>
      {body}
    </details>;
  }
  return <section className="clarification web-results" aria-label="Результаты веб-поиска">{body}</section>;
}

function Icon({ name }: { name: string }) {
  // Individual vector icons are extracted from the supplied Figma export.
  // eslint-disable-next-line @next/next/no-img-element
  return <img alt="" aria-hidden="true" draggable="false" src={`/icons/${name}.svg`} />;
}

function Circle({ label, icon, pressed, children, onClick, className = "" }: {
  label: string; icon?: string; pressed?: boolean; children?: ReactNode; onClick: () => void; className?: string;
}) {
  return <button type="button" className={`circle ${className}`} aria-label={label} aria-pressed={pressed} onClick={onClick}>
    {icon ? <Icon name={icon} /> : children}
  </button>;
}

function TabBar({ ids, tabs, active, select, close, add, move }: {
  ids: string[]; tabs: Record<string, Tab>; active: string;
  select: (id: string) => void; close: (id: string) => void; add: () => string;
  move: (id: string, index: number) => void;
}) {
  const track = useRef<HTMLDivElement>(null);
  const plus = useRef<HTMLButtonElement>(null);
  const opening = useRef<{ id: string; left: number } | null>(null);
  const drag = useRef<{ id: string; pointer: number; x: number; started: boolean } | null>(null);
  const moved = useRef(false);
  const previous = useRef<Map<string, number>>(new Map());
  const [dragging, setDragging] = useState<string>();

  function tabElements() {
    return Array.from(track.current?.querySelectorAll<HTMLElement>("[data-tab-id]") ?? []);
  }

  useLayoutEffect(() => {
    const rail = track.current;
    if (!rail?.getClientRects().length) {
      previous.current.clear();
      opening.current = null;
      return;
    }
    const animate = rail.closest("[data-motion]")?.getAttribute("data-motion") !== "false"
      && !window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const elements = tabElements();
    const positions = new Map(elements.map(element => [element.dataset.tabId!, element.offsetLeft]));
    if (animate) {
      const timing = { duration: 230, easing: "cubic-bezier(.22, 1, .32, 1)" };
      for (const element of elements) {
        const id = element.dataset.tabId!;
        const before = previous.current.get(id);
        if (before !== undefined && before !== element.offsetLeft) {
          for (const animation of element.getAnimations()) animation.cancel();
          element.animate([{ transform: `translateX(${before - element.offsetLeft}px)` }, { transform: "none" }], timing);
        }
      }
      const entry = opening.current;
      if (entry && plus.current) {
        const offset = entry.left - plus.current.offsetLeft;
        const background = elements.find(element => element.dataset.tabId === entry.id)?.querySelector(".tab-background");
        if (offset) plus.current.animate([{ translate: `${offset}px` }, { translate: "0" }], timing);
        background?.animate([{ transform: "scaleX(.12)", opacity: .4 }, { transform: "scaleX(1)", opacity: 1 }], timing);
      }
    }
    opening.current = null;
    previous.current = positions;
  }, [ids]);

  function finish() {
    drag.current = null;
    setDragging(undefined);
  }

  return <div className="tab-track" ref={track}
    onPointerMove={event => {
      const gesture = drag.current;
      if (!gesture || gesture.pointer !== event.pointerId) return;
      if (event.pointerType === "mouse" && !(event.buttons & 1)) return finish();
      if (!gesture.started) {
        if (Math.abs(event.clientX - gesture.x) < 6) return;
        event.currentTarget.setPointerCapture(event.pointerId);
        gesture.started = true;
        moved.current = true;
        setDragging(gesture.id);
      }
      const group = event.currentTarget.querySelector(".tab-items");
      if (!group) return;
      const x = event.clientX - group.getBoundingClientRect().left;
      const index = tabElements().filter(tab => tab.dataset.tabId !== gesture.id && x > tab.offsetLeft + tab.offsetWidth / 2).length;
      if (ids[index] !== gesture.id) move(gesture.id, index);
    }}
    onPointerUp={finish} onPointerCancel={finish} onLostPointerCapture={finish}
    onClickCapture={event => {
      if (event.detail && moved.current) {
        moved.current = false;
        event.preventDefault();
        event.stopPropagation();
      }
    }}>
    <div className="tab-items" role="tablist" aria-label="Открытые задачи">
      {ids.map((id, i) => <div key={id} className="tab" data-tab-id={id} data-active={id === active}
        data-dragging={dragging === id} data-divider={i < ids.length - 1 && id !== active && ids[i + 1] !== active}>
        <span className="tab-background" aria-hidden="true" />
        <button id={`tab-${id}`} className="tab-label" role="tab" aria-selected={id === active} aria-controls={`panel-${id}`} tabIndex={id === active ? 0 : -1}
          onPointerDown={event => {
            moved.current = false;
            if (event.button === 0 && event.isPrimary) drag.current = { id, pointer: event.pointerId, x: event.clientX, started: false };
          }}
          onClick={() => select(id)} onKeyDown={event => {
            if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
              event.preventDefault();
              const direction = event.key === "ArrowRight" ? 1 : -1;
              if (event.altKey) {
                move(id, i + direction);
                requestAnimationFrame(() => document.getElementById(`tab-${id}`)?.focus());
                return;
              }
              const next = ids[(i + direction + ids.length) % ids.length];
              select(next);
              document.getElementById(`tab-${next}`)?.focus();
            }
          }}>
          {tabs[id].busy && <span className="tab-loading" />}
          <span>{tabs[id].title}</span>
        </button>
        <button className="tab-close" aria-label={`Закрыть «${tabs[id].title}»`} onPointerDown={() => { moved.current = false; }} onClick={() => close(id)}><Icon name="close" /></button>
      </div>)}
    </div>
    <button ref={plus} className="tab-add" aria-label="Новая вкладка" onPointerDown={() => { moved.current = false; }}
      onClick={event => { opening.current = { left: event.currentTarget.offsetLeft, id: add() }; }}><Icon name="plus" /></button>
  </div>;
}

type Recognition = {
  lang: string; onresult: ((event: { results: ArrayLike<ArrayLike<{ transcript: string }>> }) => void) | null;
  onend: (() => void) | null; onerror: (() => void) | null; start(): void; abort(): void;
};
const MAX_PROMPT_LINES = 9;

function Composer({ first, mobile, tab, change, send, cancel, files, addFiles, removeFile }: {
  first: boolean; mobile: boolean; tab: Tab; change: (value: string) => void; send: () => void; cancel: () => void;
  files: Attachment[]; addFiles: (files: File[]) => void; removeFile: (id: string) => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const [attachmentsOpen, setAttachmentsOpen] = useState(false);
  const [recording, setRecording] = useState(false);
  const [voiceError, setVoiceError] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);
  const base = useRef<HTMLSpanElement>(null);
  const editButton = useRef<HTMLButtonElement>(null);
  const measure = useRef<HTMLDivElement>(null);
  const box = useRef<HTMLDivElement>(null);
  const recognition = useRef<Recognition | null>(null);
  const hideTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    recognition.current?.abort();
    if (hideTimer.current) clearTimeout(hideTimer.current);
  }, []);
  const editing = !!tab.editPrompt;
  const [dismissed, setDismissed] = useState<Tab["clarification"]>();
  const shown = editing || (!tab.busy && (first || expanded || attachmentsOpen || (!!tab.clarification && (!tab.canvas || dismissed !== tab.clarification))));
  const thread = useRef<HTMLDivElement>(null);
  const wasEditing = useRef(false);
  const readyBeforeEdit = useRef(tab.generationReady);
  useLayoutEffect(() => {
    if (wasEditing.current && !editing) {
      const updated = tab.generationReady !== readyBeforeEdit.current;
      setExpanded(!updated || !!tab.draft || !!tab.clarification || !!tab.error);
      if (!updated && !tab.draft && !tab.clarification && !tab.error) {
        hideTimer.current = setTimeout(() => {
          if (!box.current?.contains(document.activeElement) && (mobile || !box.current?.matches(":hover"))) setExpanded(false);
        }, 3300);
      }
    }
    if (!editing) readyBeforeEdit.current = tab.generationReady;
    wasEditing.current = editing;
  }, [editing, mobile, tab.generationReady, tab.draft, tab.clarification, tab.error]);
  useLayoutEffect(() => {
    if (shown && thread.current) thread.current.scrollTop = editing || tab.edits?.length ? thread.current.scrollHeight : 0;
  }, [shown, tab.edits, editing, tab.generationStage]);
  const promptLabel = tab.clarification ? "Ответьте на вопрос"
    : tab.web_report ? "Уточните запрос" : first ? "Опишите задачу" : "Что добавим?";
  useEffect(() => {
    if (first || !shown || attachmentsOpen) return;
    function dismiss(event: PointerEvent) {
      if (event.target instanceof Node && !box.current?.contains(event.target)) {
        input.current?.blur();
        setDismissed(tab.clarification);
        setExpanded(false);
      }
    }
    document.addEventListener("pointerdown", dismiss);
    return () => document.removeEventListener("pointerdown", dismiss);
  }, [first, shown, attachmentsOpen, tab.clarification]);
  useLayoutEffect(() => {
    const anchor = box.current;
    const field = input.current;
    const baseWidth = base.current;
    const mirror = measure.current;
    if (!anchor || !field || !baseWidth || !mirror || !shown) return;

    function resize() {
      if (!anchor || !field || !baseWidth || !mirror) return;
      const style = getComputedStyle(field);
      const lineHeight = parseFloat(style.lineHeight);
      const viewport = field.parentElement!;
      // Measure the final text column independently of the animated capsule.
      const controls = parseFloat(getComputedStyle(anchor).width) - parseFloat(getComputedStyle(viewport).width);
      const initial = baseWidth.getBoundingClientRect().width;
      const available = Math.max(1, initial - controls);
      mirror.style.width = "max-content";
      mirror.textContent = field.value + "\u200b";
      const maxExtra = mobile ? 0 : Math.min(168, Math.max(0, window.innerWidth - 24 - initial));
      const extra = Math.min(maxExtra, Math.max(0, Math.ceil(mirror.getBoundingClientRect().width - available + 2)));
      const previous = parseFloat(anchor.style.getPropertyValue("--composer-extra-width")) || 0;
      const width = Math.floor(available + extra);
      mirror.style.width = `${width}px`;
      const lines = Math.max(1, Math.round(mirror.scrollHeight / lineHeight));
      anchor.style.setProperty("--composer-grow-delay", extra > previous && lines > 1 ? "100ms" : "0ms");
      anchor.style.setProperty("--composer-extra-width", `${extra}px`);
      anchor.style.setProperty("--composer-text-width", `${width}px`);
      anchor.style.setProperty("--composer-text-height", `${Math.min(MAX_PROMPT_LINES, lines) * lineHeight}px`);
      field.dataset.scroll = String(lines > MAX_PROMPT_LINES);
      if (lines <= MAX_PROMPT_LINES) field.scrollTop = 0;
      else if (field.selectionStart === field.value.length) field.scrollTop = field.scrollHeight;
    }

    resize();
    const observer = new ResizeObserver(resize);
    observer.observe(baseWidth);
    document.fonts.addEventListener("loadingdone", resize);
    return () => {
      observer.disconnect();
      document.fonts.removeEventListener("loadingdone", resize);
    };
  }, [tab.draft, shown, mobile]);
  const open = (focus = false) => {
    if (hideTimer.current) clearTimeout(hideTimer.current);
    setExpanded(true);
    if (focus) requestAnimationFrame(() => input.current?.focus());
  };

  function dictate() {
    if (recording) {
      recognition.current?.abort();
      return;
    }
    const browser = window as Window & { SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition };
    const Speech = browser.SpeechRecognition ?? browser.webkitSpeechRecognition;
    if (!Speech) {
      setVoiceError("Голосовой ввод недоступен в этом браузере.");
      return;
    }
    const mic = new Speech();
    recognition.current = mic;
    mic.lang = "ru-RU";
    mic.onresult = ({ results }) => {
      change([tab.draft, results[0]?.[0]?.transcript].filter(Boolean).join(" "));
      input.current?.focus();
    };
    mic.onend = () => setRecording(false);
    mic.onerror = () => { setRecording(false); setVoiceError("Не удалось распознать речь."); };
    try {
      mic.start();
      setVoiceError("");
      setRecording(true);
    } catch { setVoiceError("Микрофон недоступен."); }
  }

  function submit(event: FormEvent) {
    event.preventDefault();
    if (tab.busy || !tab.draft.trim()) return;
    setAttachmentsOpen(false);
    setExpanded(false);
    input.current?.blur();
    send();
  }

  return <>
    <div className="attachment-backdrop" data-open={attachmentsOpen && mobile} aria-hidden="true" onClick={() => {
      box.current?.querySelector<HTMLButtonElement>(".composer-add")?.focus({ preventScroll: true });
      setAttachmentsOpen(false);
    }} />
    <div ref={box} className="composer-anchor" data-editing={editing} data-chat={!!tab.canvas && shown} data-generating={!!tab.busy} data-first={first} data-open={shown} data-attachments-open={attachmentsOpen}
      onPointerEnter={event => { if (!mobile && !tab.busy && !first && event.pointerType === "mouse") open(); }}
      onPointerLeave={() => {
        if (!mobile && !first && !attachmentsOpen) hideTimer.current = setTimeout(() => {
          if (!box.current?.contains(document.activeElement) && !recording) setExpanded(false);
        }, 160);
      }}
      onBlur={event => {
        if (!first && !(attachmentsOpen && mobile) && !event.currentTarget.contains(event.relatedTarget) && !recording) setExpanded(false);
      }}
      onKeyDown={event => {
        if (!first && event.key === "Escape") {
          input.current?.blur();
          setDismissed(tab.clarification);
          setExpanded(false);
          if (mobile) requestAnimationFrame(() => editButton.current?.focus());
        }
      }}>
      {first && <Scenarios mobile={mobile}
        visible={!tab.draft && !attachmentsOpen && !files.length && !recording && !tab.clarification && !tab.error}
        choose={prompt => {
          flushSync(() => change(prompt));
          input.current?.focus({ preventScroll: true });
          input.current?.select();
        }} />}
      <span className="composer-base" ref={base} aria-hidden="true" />
      <div className="composer-measure" ref={measure} aria-hidden="true" />
      <div className="composer-morph" />
      <button className="composer-trigger" type="button" aria-label={tab.web_report ? "Уточнить запрос" : "Изменить интерфейс"}
        hidden={first || shown || tab.busy} onClick={() => open(true)} />
      {mobile && !first && !editing && <button ref={editButton} type="button" className="circle mobile-edit"
        aria-label={tab.busy ? "Остановить генерацию" : "Дополнительные правки"}
        aria-expanded={tab.busy ? undefined : shown} inert={shown}
        onClick={() => {
          if (tab.busy) return cancel();
          // Focus in the tap handler so iOS can open the keyboard.
          flushSync(() => setExpanded(true));
          input.current?.focus({ preventScroll: true });
        }}>{tab.busy ? <StopCircle /> : <img src="/icons/mysl-edit.svg" alt="" />}</button>}
      <form className="composer-form" inert={!shown} onSubmit={submit}>
        {tab.canvas && !attachmentsOpen && <div className="edit-thread" role="log" aria-label="Диалог о правках" ref={thread}>
          {tab.originalPrompt && <p className="edit-user">
            <span className="original-label">Исходный запрос</span>
            {tab.originalPrompt}
          </p>}
          {tab.edits?.map(({ prompt, reply }, index) => <div key={index + prompt}>
            <p className="edit-user">{prompt}</p>
            {reply && <p>{reply}</p>}
          </div>)}
          {!editing && tab.clarification && !tab.edits?.length && <p>{tab.clarification.question}</p>}
          {editing && <div>
            <p className="edit-user">{tab.editPrompt}</p>
            <p key={tab.generationStage}>{tab.generationStage === "generating" ? "Вношу правки…" :
              tab.generationStage === "searching" ? "Ищу материалы…" : "Разбираю правку…"}</p>
          </div>}
        </div>}
        <AttachmentComposer open={attachmentsOpen} touch={mobile} onOpen={setAttachmentsOpen} files={files} onAdd={addFiles} onRemove={removeFile}>
          <div className="composer-viewport">
            <textarea disabled={editing} ref={input} rows={1} value={tab.draft} aria-label={promptLabel}
              aria-describedby={tab.clarification && !tab.canvas ? `clarification-${tab.id}` : undefined}
              placeholder={editing ? "Можно остановить правку" : promptLabel} maxLength={4000} autoComplete="off"
              onChange={event => change(event.currentTarget.value)} onKeyDown={event => {
                if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
                  event.preventDefault();
                  event.currentTarget.form?.requestSubmit();
                }
              }} />
          </div>
          {editing ? <button className="composer-end send" type="button" aria-label="Остановить генерацию" onClick={cancel}><StopCircle /></button>
            : tab.draft.trim() && !recording
            ? <button className="composer-end send" type="submit" aria-label="Отправить"><ArrowUp /></button>
            : <button className="composer-end" type="button" aria-label={recording ? "Остановить запись" : "Голосовой ввод"}
                aria-pressed={recording} onClick={dictate}>{recording ? <StopCircle /> : <Icon name="mic" />}</button>}
        </AttachmentComposer>
      </form>
      {voiceError && shown && <span className="voice-error" role="status">{voiceError}</span>}
    </div>
  </>;
}

const stageLabels = {
  analyzing: "Разбираю задачу",
  searching: "Ищу материалы",
  generating: "Собираю интерфейс",
};

function GenerationFeedback({ busy, ready, motion, canvas, stage, streaming }: {
  stage: Tab["generationStage"]; streaming: boolean;
  busy: boolean; ready?: number; motion: boolean; canvas: { current: HTMLDivElement | null };
}) {
  const seen = useRef(ready ?? 0);
  const edge = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (busy || ready === undefined || seen.current === ready) return;
    seen.current = ready;
    if (!motion || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    const glow = edge.current?.animate(
      [
        { opacity: 0, easing: "ease-out" },
        { opacity: 1, offset: .32, easing: "ease-in-out" },
        { opacity: 0 },
      ],
      { duration: 1450 },
    );
    const pulse = canvas.current?.animate(
      [{ transform: "scale(1)" }, { transform: "scale(1.004)", offset: .32 }, { transform: "scale(1)" }],
      { duration: 640, easing: "ease-in-out" },
    );
    return () => { glow?.cancel(); pulse?.cancel(); };
  }, [busy, ready, motion, canvas]);

  return <>
    <div className="generation-glow working" data-busy={busy} data-streaming={streaming} aria-hidden="true" />
    <div className="generation-glow" ref={edge} aria-hidden="true" />
    <div className="generation-status" role="status" aria-atomic="true">
      {Object.entries(stageLabels).map(([key, text]) =>
        <span key={key} aria-hidden={!busy || streaming || key !== stage}>{text}</span>
      )}
    </div>
  </>;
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
    <p role="status">{active ? `${active.base_url} · ${active.model}` : "Серверный провайдер"}</p>
    <label>Base URL<input type="url" required autoComplete="url" maxLength={300}
      value={baseUrl} placeholder="https://api.deepseek.com/v1" onChange={e => {
        setBaseUrl(e.target.value);
        setKey("");
      }} /></label>
    <label>ID модели<input value={model} placeholder="deepseek-chat" maxLength={160} required onChange={e => setModel(e.target.value)} /></label>
    <label>API-ключ<input type="password" autoComplete="off" value={key} maxLength={512} required onChange={e => setKey(e.target.value)} /></label>
    <p>Ключ действует в этой вкладке до перезагрузки. Запросы передаются на указанный адрес.</p>
    <button type="submit" disabled={!canApply}>Использовать ключ</button>
    {active && <button type="button" onClick={() => { apply(); setKey(""); }}>Вернуть серверного провайдера</button>}
  </form>;
}

export default function Workspace({ demo }: { demo: boolean }) {
  const app = useWorkspaces(demo);
  const { active, open, tabs } = app.store;
  const tab = tabs[active];
  const [rendered, setRendered] = useState<Record<string, boolean>>({});
  const programKey = (item: Tab) => item.id + ":" + item.epoch;
  const isProgram = Object.values(tab.canvas?.components ?? {}).some(node => node.component === "CodeBlock");
  const status = rendered[programKey(tab)];
  const [byok, setByok] = useState<BYOK>();
  const [focused, setFocused] = useState(false);
  const [mobile, setMobile] = useState(false);
  const workbench = useRef<HTMLElement>(null);

  useEffect(() => {
    const query = window.matchMedia("(max-width: 670px)");
    const viewport = window.visualViewport;
    const sync = () => setMobile(query.matches);
    const resize = () => {
      if (!viewport) return;
      const inset = viewport.scale === 1 ? Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop) : 0;
      workbench.current?.style.setProperty("--mobile-keyboard", `${inset}px`);
    };
    sync();
    resize();
    query.addEventListener("change", sync);
    viewport?.addEventListener("resize", resize);
    viewport?.addEventListener("scroll", resize);
    return () => {
      query.removeEventListener("change", sync);
      viewport?.removeEventListener("resize", resize);
      viewport?.removeEventListener("scroll", resize);
    };
  }, []);

  function send() {
    if (mobile) {
      setLeft(false);
      setRight(false);
    }
    if (!demo && !tab.canvas && tab.draft.trim()) prepareProgram();
    void app.submit(active, byok);
  }

  const [left, setLeft] = useState(false);
  const [right, setRight] = useState(false);
  const [motion, setMotion] = useState(true);
  const canvas = useRef<HTMLDivElement>(null);
  const [attachmentDrafts, setAttachmentDrafts] = useState<Record<string, Attachment[]>>({});
  const spec = demo ? demoSpec : app.catalog;
  const visibleHistory = app.history.filter(item => !app.isOpen(item.id));


  function create() {
    const id = app.openNew();
    if (mobile) setLeft(false);
    return id;
  }

  function toggleLeft() {
    if (!left) void app.loadHistory();
    setLeft(!left);
  }

  function close(id: string) {
    app.close(id);
    setAttachmentDrafts(drafts => {
      if (!drafts[id]) return drafts;
      const next = { ...drafts };
      delete next[id];
      return next;
    });
  }

  function addFiles(files: File[]) {
    const selection = files.map(file => ({ id: crypto.randomUUID(), file }));
    setAttachmentDrafts(drafts => ({ ...drafts, [active]: [...(drafts[active] ?? []), ...selection] }));
  }

  function removeFile(id: string) {
    setAttachmentDrafts(drafts => ({ ...drafts, [active]: (drafts[active] ?? []).filter(item => item.id !== id) }));
  }

  return <main ref={workbench} className="workbench" data-focus={focused} data-motion={motion} data-left={left && !focused} data-right={right && !focused}>
    <header className="chrome" inert={focused}>
      <Circle label="История" icon="history" pressed={left} onClick={toggleLeft} />
      <TabBar ids={open} tabs={tabs} active={active} select={app.select} close={close} add={create} move={app.move} />
      <Circle label="Настройки" icon="settings" pressed={right} onClick={() => setRight(!right)} />
    </header>

    <aside className="side-panel left-panel" aria-label="История" inert={!left || focused}>
      {mobile && <section className="mobile-task-list" aria-label="Открытые задачи">
        <h2>Открытые задачи</h2>
        <div className="mobile-task-grid">
          {open.map(id => <div className="mobile-tile" key={id} data-active={id === active}>
            <button onClick={() => { app.select(id); setLeft(false); }}>{tabs[id].title}</button>
            <button aria-label={`Закрыть «${tabs[id].title}»`} onClick={() => close(id)}><X /></button>
          </div>)}
          <button className="mobile-tile mobile-add" aria-label="Новая вкладка" onClick={create}><Icon name="plus" /></button>
        </div>
      </section>}
      <h2>История</h2>
      {app.historyError && <p role="status">{app.historyError}</p>}
      {visibleHistory.length
        ? <ul>{visibleHistory.map(item => <li key={item.id}><button onClick={() => { void app.reopen(item.id); if (mobile) setLeft(false); }}>{item.title}</button></li>)}</ul>
        : <p>Здесь появятся сохранённые задачи.</p>}
    </aside>
    <aside className="side-panel right-panel" aria-label="Настройки" inert={!right || focused}>
      <h2>Настройки</h2>
      <label className="setting">Анимация<input type="checkbox" checked={motion} onChange={event => setMotion(event.currentTarget.checked)} /></label>
      {!demo && <ProviderSettings active={byok} apply={setByok} />}
      {tab.sources?.some(sourceLink) && <><h2>Источники</h2><ul>{tab.sources.map(source => {
        const path = sourceLink(source);
        return path ? <li key={path}><a href={path} target="_blank" rel="noreferrer">{source.title}</a></li> : null;
      })}</ul></>}
    </aside>

    <div className="canvas" ref={canvas}>
      {Object.values(tabs).filter(item => item.canvas || item.id === active).map(item => (
        <section key={item.id} id={`panel-${item.id}`} aria-label={item.title} role="tabpanel" hidden={item.id !== active}
          className="canvas-task" aria-busy={!!item.busy}>
          {(item.canvas || item.preview || item.clarification || item.answer) && <div className="canvas-scroll">
            {!item.busy && !item.canvas && item.clarification && <div className="clarification" role="status" id={`clarification-${item.id}`}>
              <p>{item.clarification.plan}</p>
              <p><strong>{item.clarification.question}</strong></p>
            </div>}
            {!item.busy && item.web_report && !item.canvas && <WebResults report={item.web_report} sources={item.sources ?? []} />}
            {!item.busy && !item.canvas && !item.clarification && !item.web_report && item.answer && <p className="clarification">{item.answer}</p>}
            {(item.canvas || item.preview) && spec && <div className="canvas-content" data-loading={!!item.canvas && !!item.busy}>
              {item.canvas ?
              <ProgramStatus.Provider value={ok => {
                const key = programKey(item);
                setRendered(prev => prev[key] === ok ? prev : { ...prev, [key]: ok });
              }}>
              <Surface key={item.epoch} canvas={item.canvas} guide={item.showGuide} spec={spec} inert={!!item.busy}
                onEdit={user => app.edit(item.id, user)} onAction={action => void app.action(item.id, action)} /></ProgramStatus.Provider>
                : item.preview && <Surface key={item.preview.surfaceId} canvas={item.preview} spec={spec} streaming inert />}
            </div>}
            {!item.busy && item.web_report && item.canvas && <WebResults report={item.web_report} sources={item.sources ?? []} collapsible />}
          </div>}
        </section>
      ))}
    </div>

    <span className="circle tools-toggle" aria-hidden="true"><Icon name="tools" /></span>
    <Circle label={focused ? "Вернуть панели" : "Режим фокуса"} icon={focused ? "restore" : "focus"} className="focus-toggle" pressed={focused}
      onClick={() => setFocused(value => !value)} />

    <GenerationFeedback key={`ready-${active}`} busy={!!tab.busy} stage={tab.editPrompt ? undefined : tab.generationStage}
      streaming={!!tab.preview && !tab.canvas && !!spec} ready={isProgram && !status ? undefined : tab.generationReady ?? 0} motion={motion} canvas={canvas} />
    {tab.busy && !tab.editPrompt && !mobile && <button type="button" className="cancel-run" aria-label="Остановить генерацию" onClick={() => app.cancel(active)}><StopCircle /></button>}
    <Composer key={active} mobile={mobile} first={!tab.busy && !tab.canvas && !tab.submitted && (mobile || !focused)} tab={tab} change={value => app.setDraft(active, value)}
        files={attachmentDrafts[active] ?? []} addFiles={addFiles} removeFile={removeFile}
        send={send} cancel={() => app.cancel(active)} />

    {tab.proposal && <div className="confirmation-backdrop"><section className="confirmation" role="dialog" aria-modal="true" aria-label="Подтверждение">
      {tab.proposal.kind === "save_memory" ? <>
        <h2>Сохранить в памяти?</h2>
        <p>{typeof tab.proposal.payload?.value === "string" ? tab.proposal.payload.value : "Эта информация будет доступна в следующих чатах."}</p>
      </> : <>
        <h2>Очистить интерфейс?</h2>
        <p>Все элементы и данные на этом холсте будут удалены.</p>
      </>}
      <div><button onClick={() => void app.decide(active, false)}>Отмена</button><button onClick={() => void app.decide(active, true)}><Check /> Подтвердить</button></div>
    </section></div>}
    {tab.error && <div className="error-toast" role="alert">{tab.error}<button aria-label="Закрыть уведомление" onClick={() => app.dismissError(active)}><X /></button></div>}
  </main>;
}
