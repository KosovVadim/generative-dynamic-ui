"use client";

import { useEffect, useRef, useState } from "react";
import type { ActionPayload } from "@a2ui/web_core";
import { Api, errorText, type BYOK, type ContextOptions } from "./api";
import { getExample, getSample } from "./demo";
import { apply, type Canvas, type CatalogSpec, type Model, type Proposal, type Workspace } from "./protocol";

export type Tab = Workspace & {
  draft: string; busy?: boolean; preview?: Canvas | null; error?: string;
  editPrompt?: string;
  generationStage?: "analyzing" | "searching" | "generating";
  epoch: number; generationReady?: number; showGuide?: boolean; proposal?: Proposal;
};

type Store = { tabs: Record<string, Tab>; open: string[]; active: string };
type Job = { controller: AbortController; remote?: string; cancelled?: boolean };
type Save = { timer?: ReturnType<typeof setTimeout>; request?: Promise<void>; pending?: Model };

const fresh = (id: string): Tab => ({ id, title: "Новая задача", revision: 0, canvas: null, draft: "", epoch: 0 });
const empty = (): Store => ({ tabs: { "local-start": fresh("local-start") }, open: ["local-start"], active: "local-start" });

function restore(key: string) {
  try {
    const data = JSON.parse(localStorage.getItem(key) ?? "null") as Store | null;
    if (data?.open.length && data.open.every(id => data.tabs[id]) && data.tabs[data.active]) return data;
  } catch { /* Corrupt or unavailable browser storage. */ }
  return empty();
}

export function useWorkspaces(demo: boolean) {
  const [store, setStore] = useState(empty);
  const [catalog, setCatalog] = useState<CatalogSpec>();
  const [history, setHistory] = useState<Pick<Workspace, "id" | "title" | "revision">[]>([]);
  const [historyError, setHistoryError] = useState("");
  const ref = useRef(store);
  const api = useRef(new Api()).current;
  const jobs = useRef(new Map<string, Job>()).current;
  const saves = useRef(new Map<string, Save>()).current;
  const remoteIds = useRef(new Map<string, string>()).current;
  const key = useRef(demo ? "gdu-demo-v1" : "gdu-workspaces-v1");

  function change(update: (state: Store) => Store) {
    const next = update(ref.current);
    ref.current = next;
    setStore(next);
    try {
      const tabs = Object.fromEntries(Object.entries(next.tabs).map(([id, tab]) => [id, {
        ...(demo ? tab : fresh(id)),
        title: tab.title, draft: tab.draft, revision: tab.revision,
        busy: false, showGuide: false, error: undefined, preview: undefined, proposal: undefined,
      }]));
      localStorage.setItem(key.current, JSON.stringify({ ...next, tabs }));
      if (!demo) localStorage.setItem("gdu-server-ids-v1", JSON.stringify([...remoteIds]));
    } catch { /* Private browsing can disable local storage. */ }
  }

  function patch(id: string, update: Partial<Tab> | ((tab: Tab) => Partial<Tab>)) {
    change(state => {
      const tab = state.tabs[id];
      if (!tab) return state;
      return { ...state, tabs: { ...state.tabs, [id]: { ...tab, ...(typeof update === "function" ? update(tab) : update) } } };
    });
  }

  function openNew() {
    const id = "local-" + crypto.randomUUID();
    change(state => ({ tabs: { ...state.tabs, [id]: fresh(id) }, open: [...state.open, id], active: id }));
    return id;
  }

  function select(id: string) {
    change(state => ({ ...state, open: state.open.includes(id) ? state.open : [...state.open, id], active: id }));
  }

  function move(id: string, index: number) {
    const from = ref.current.open.indexOf(id);
    if (from < 0 || from === index || index < 0 || index >= ref.current.open.length) return;
    change(state => {
      const open = state.open.filter(tab => tab !== id);
      open.splice(index, 0, id);
      return { ...state, open };
    });
  }

  function close(id: string) {
    change(state => {
      const at = state.open.indexOf(id);
      const open = state.open.filter(item => item !== id);
      if (!open.length) {
        const replacement = "local-" + crypto.randomUUID();
        return { ...state, tabs: { ...state.tabs, [replacement]: fresh(replacement) }, open: [replacement], active: replacement };
      }
      return { ...state, open, active: state.active === id ? open[Math.min(at, open.length - 1)] : state.active };
    });
  }

  async function loadHistory() {
    setHistoryError("");
    if (demo) return;
    try {
      setHistory(await api.list());
    } catch (error) {
      setHistoryError(errorText(error));
    }
  }

  async function reopen(id: string) {
    const local = [...remoteIds].find(([, remote]) => remote === id)?.[0] ?? id;
    if (ref.current.tabs[local] && (demo || ref.current.tabs[local].canvas || jobs.has(local))) {
      select(local);
      return true;
    }
    try {
      const live = await api.read(id);
      remoteIds.set(local, id);
      change(state => ({
        ...state, open: state.open.includes(local) ? state.open : [...state.open, local], active: local,
        tabs: { ...state.tabs, [local]: { ...fresh(local), ...live, id: local, draft: state.tabs[local]?.draft ?? "" } },
      }));
      return true;
    } catch (error) {
      setHistoryError(errorText(error));
      return false;
    }
  }

  useEffect(() => {
    const example = demo && getExample(new URLSearchParams(location.search).get("example"));
    if (example) key.current = "gdu-example-v1-" + example.id;
    ref.current = restore(key.current);
    if (example) {
      const id = example.id;
      const saved = ref.current.tabs[id];
      // Refresh example copy while keeping the user's edits to the same surface.
      if (saved?.canvas && example.canvas && saved.canvas.surfaceId === example.canvas.surfaceId) {
        saved.title = example.title;
        saved.canvas = { ...example.canvas, state: saved.canvas.state };
      }
      ref.current = saved ? { ...ref.current, active: id, open: [...new Set([...ref.current.open, id])] }
        : { active: id, open: [id], tabs: { [id]: { ...fresh(id), ...example, submitted: true } } };
    }
    setStore(ref.current);
    if (!demo) {
      try {
        for (const [local, remote] of JSON.parse(localStorage.getItem("gdu-server-ids-v1") ?? "[]")) {
          remoteIds.set(local, remote);
        }
      } catch { /* Session mapping may have expired. */ }
      void api.catalog().then(setCatalog).catch(() => undefined);
      for (const id of ref.current.open) {
        const remote = remoteIds.get(id);
        if (!remote) continue;
        void api.read(remote).then(live => {
          if (!jobs.has(id)) patch(id, tab => ({ ...live, id, epoch: tab.epoch + 1 }));
        }).catch(error => patch(id, { error: errorText(error) }));
      }
    }
    return () => {
      for (const job of jobs.values()) job.controller.abort();
      for (const entry of saves.values()) clearTimeout(entry.timer);
    };
  // Scope loading to the persistent store and backend session.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [demo]);

  const activeId = store.active;
  const surface = store.tabs[activeId]?.canvas?.surfaceId;
  useEffect(() => {
    if (demo || surface !== "records") return;
    let disposed = false;
    let fetching = false;
    function idle() {
      const save = saves.get(activeId);
      return !disposed && !document.hidden && !jobs.has(activeId) &&
        !save?.pending && !save?.request && !ref.current.tabs[activeId]?.proposal &&
        !document.activeElement?.matches("input,textarea,select,[contenteditable=true]");
    }
    const timer = window.setInterval(async () => {
      const remote = remoteIds.get(activeId);
      if (!remote || fetching || !idle()) return;
      fetching = true;
      try {
        const live = await api.read(remote);
        if (idle() && remoteIds.get(activeId) === remote &&
            live.revision > ref.current.tabs[activeId]?.revision) {
          patch(activeId, tab => ({ ...tab, canvas: live.canvas, revision: live.revision, epoch: tab.epoch + 1 }));
        }
      } catch { /* Retry transient connection failures on the next tick. */ }
      finally { fetching = false; }
    }, 2000);
    return () => { disposed = true; window.clearInterval(timer); };
  // patch reads the latest store through ref.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [demo, activeId, surface]);

  async function flush(id: string): Promise<void> {
    const state = saves.get(id);
    const remote = remoteIds.get(id);
    if (!state || !remote) return;
    clearTimeout(state.timer);
    if (state.request) await state.request;
    if (!state.pending) return;
    const user = state.pending;
    state.pending = undefined;
    state.request = api.save(remote, ref.current.tabs[id].revision, user)
      .then(({ revision }) => patch(id, { revision }))
      .catch(error => {
        state.pending ??= user;
        patch(id, { error: errorText(error) });
        throw error;
      })
      .finally(() => { state.request = undefined; });
    await state.request;
    if (state.pending) await flush(id);
  }

  function edit(id: string, user: Model) {
    patch(id, tab => ({
      canvas: tab.canvas ? { ...tab.canvas, state: { ...tab.canvas.state, user } } : null,
    }));
    if (demo) return;
    const entry = saves.get(id) ?? {};
    saves.set(id, entry);
    entry.pending = user;
    clearTimeout(entry.timer);
    entry.timer = setTimeout(() => { void flush(id).catch(() => undefined); }, 420);
  }

  async function submit(id: string, byok: BYOK | undefined, text: string, options: ContextOptions) {
    const prompt = text.trim();
    if (!prompt || jobs.has(id)) return;
    const job: Job = { controller: new AbortController() };
    jobs.set(id, job);
    const current = ref.current.tabs[id];
    const editing = !!current.canvas;
    const edits = current.edits ?? [];
    const reply = (text: string, originalQuestion?: string) => current.originalPrompt || editing
      ? { edits: [...edits, { prompt, reply: text }] }
      : { originalPrompt: prompt, originalQuestion };
    patch(id, { editPrompt: editing ? prompt : undefined, busy: true, generationStage: "analyzing", draft: "", error: "", proposal: undefined });
    try {
      if (demo) {
        await new Promise(resolve => setTimeout(resolve, 1350));
        if (!job.cancelled) patch(id, tab => ({ ...reply("Готово"), clarification: undefined, canvas: getSample(prompt), showGuide: true, title: tab.submitted ? tab.title : prompt, submitted: true, epoch: tab.epoch + 1, generationReady: (tab.generationReady ?? 0) + 1 }));
        return;
      }
      await flush(id);
      if (job.cancelled) return;
      const prepareChat = async () => {
        const remote = remoteIds.get(id);
        if (remote) return remote;
        const workspace = await api.create(prompt.slice(0, 100));
        remoteIds.set(id, workspace.id);
        patch(id, { title: workspace.title, revision: workspace.revision });
        return workspace.id;
      };
      // Wait for both even on failure so that a retry never races a late chat creation.
      const [chatResult, catalogResult] = await Promise.allSettled([prepareChat(), catalog ?? api.catalog()]);
      if (chatResult.status === "rejected") throw chatResult.reason;
      if (catalogResult.status === "rejected") throw catalogResult.reason;
      if (!catalog) setCatalog(catalogResult.value);
      if (job.cancelled) return;
      const remote = chatResult.value;
      const run = await api.turn(remote, ref.current.tabs[id].revision, prompt, byok, options);
      job.remote = run.run_id;
      if (job.cancelled) {
        await api.cancel(run.run_id);
        return;
      }
      let complete = ref.current.tabs[id].canvas;
      let preview = complete;
      let sources = ref.current.tabs[id].sources;
      let changed = false;
      await api.stream(run.events, event => {
        if (event.stage === "analyzing" || event.stage === "searching" || event.stage === "generating") {
          patch(id, { generationStage: event.stage });
        } else if (event.stage === "preview" && event.a2ui) {
          preview = event.a2ui.reduce(apply, preview);
          if (preview?.components.root) patch(id, { preview });
        } else if (event.stage === "a2ui" && event.message) {
          complete = apply(complete, event.message);
          changed = true;
        } else if (event.stage === "sources" && event.sources) {
          sources = event.sources;
        } else if (event.stage === "confirmation_required" && event.action) {
          patch(id, { proposal: event.action });
        } else if (event.stage === "completed") {
          patch(id, tab => ({
            ...(!job.cancelled && reply(event.clarification?.question || event.answer?.trim() ||
              (changed ? "Готово" : "Изменений нет"), event.clarification?.question)),
            canvas: complete,
            generatedLayout: event.layout ?? tab.generatedLayout,
            showGuide: !tab.canvas && changed && !job.cancelled,
            revision: event.revision ?? tab.revision,
            sources: event.clarification ? sources : event.sources ?? sources,
            submitted: true,
            answer: event.answer ?? tab.answer,
            clarification: event.clarification,
            questionsLeft: event.questions_left,
            web_report: event.answer ? event.web_report : tab.web_report,
            epoch: tab.epoch + Number(changed),
            generationReady: changed && complete && !job.cancelled ? (tab.generationReady ?? 0) + 1 : tab.generationReady,
          }));
        } else if (event.stage === "cancelled") {
          patch(id, { draft: prompt });
        }
      }, job.controller.signal);
      void loadHistory();
    } catch (error) {
      if (!job.cancelled) patch(id, { error: errorText(error), draft: prompt });
    } finally {
      jobs.delete(id);
      patch(id, { busy: false, editPrompt: undefined, preview: null, ...(job.cancelled ? { draft: prompt } : {}) });
    }
  }

  function cancel(id: string) {
    const job = jobs.get(id);
    if (!job) return;
    job.cancelled = true;
    if (!job.remote) return;
    const remote = job.remote;
    void api.cancel(remote).then(() => job.controller.abort()).catch(() => { job.cancelled = false; });
  }

  async function action(id: string, event: ActionPayload) {
    const remote = remoteIds.get(id);
    if (event.name !== "search_flights" || !remote || jobs.has(id)) {
      if (demo && event.name === "search_flights") return;
      patch(id, { error: "Это действие недоступно." });
      return;
    }
    if (typeof event.context.date !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(event.context.date)) {
      patch(id, { error: "Выберите дату вылета." });
      return;
    }
    patch(id, { error: "" });
    try {
      await flush(id);
      const tab = ref.current.tabs[id];
      const result = await api.flights(remote, tab.revision, event.sourceComponentId, event.context.date);
      if (result.tool) {
        patch(id, {error: result.tool.status === "no_results"
          ? "В демокаталоге доступен только перелёт Москва — Стамбул в одну сторону. Проверьте другие рейсы у перевозчика."
          : "Не удалось получить рейсы. Проверьте маршрут и повторите поиск."});
        return;
      }
      if (!result.a2ui?.length) throw new Error("invalid_ui");
      patch(id, { revision: result.revision, canvas: result.a2ui.reduce(apply, tab.canvas), epoch: tab.epoch + 1 });
    } catch (error) { patch(id, { error: errorText(error) }); }
  }

  async function decide(id: string, approve: boolean) {
    const tab = ref.current.tabs[id];
    const remote = remoteIds.get(id);
    if (!tab.proposal || !remote) return;
    try {
      await api.decide(tab.proposal.id, approve);
      const updated = await api.read(remote);
      patch(id, { ...updated, id, proposal: undefined, epoch: tab.epoch + 1, error: "" });
    } catch (error) { patch(id, { error: errorText(error) }); }
  }

  return {
    api, store, catalog, history: demo ? Object.values(store.tabs).filter(tab => !store.open.includes(tab.id) && tab.submitted) : history,
    historyError, loadHistory, openNew, select, close, move, reopen, submit, cancel, edit, action, decide,
    identity: (id: string) => remoteIds.get(id) ?? id,
    isOpen: (id: string) => store.open.some(local => local === id || remoteIds.get(local) === id),
    setDraft: (id: string, draft: string) => patch(id, { draft }),
    dismissError: (id: string) => patch(id, { error: "" }),
    retrySave: (id: string) => flush(id),
  };
}
