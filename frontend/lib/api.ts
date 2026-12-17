import type { CatalogSpec, Clarification, Message, Model, Proposal, Source, WebReport, Workspace } from "./protocol";

type LayoutMode = "compact" | "wide";

function displayContext() {
  const panel = document.querySelector<HTMLElement>(".canvas-task:not([hidden])");
  const width = panel?.clientWidth || document.documentElement.clientWidth;
  return {
    width: Math.max(1, Math.min(1000, width) - 8),
    layout: matchMedia("(max-width: 670px)").matches ? "compact" : "wide",
    pointer: matchMedia("(pointer: coarse)").matches ? "touch" : "fine",
  };
}

type ChatResponse = Workspace & {
  history?: { layout?: LayoutMode; message: string; sources?: Source[]; answer?: string; clarification?: Clarification; questions_left?: number; web_report?: WebReport }[];
};
type Run = { run_id: string; events: string };
export type RunEvent = {
  layout?: LayoutMode;
  stage: "started" | "analyzing" | "searching" | "generating" | "preview" | "a2ui" |
    "sources" | "confirmation_required" | "completed" | "cancelled" | "error";
  a2ui?: Message[];
  message?: Message;
  sources?: Source[];
  action?: Proposal;
  revision?: number;
  base_revision?: number;
  code?: string;
  answer?: string;
  clarification?: Clarification;
  questions_left?: number;
  web_report?: WebReport;
};

export type MemoryItem = { id: string; category: string; value: string; revision: number };
export type ContextOptions = { use_memory: boolean; use_documents: boolean };

export type BYOK = {
  base_url: string;
  model: string;
  api_key: string;
};

const errors: Record<string, string> = {
  busy: "Сервер занят. Попробуйте ещё раз.",
  timeout: "Генерация заняла слишком много времени.",
  invalid_ui: "Сервер не смог применить изменения к холсту.",
  invalid_model_json: "Модель вернула неполный или некорректный ответ. Отправьте запрос ещё раз.",
  stale_revision: "Задача изменилась. Откройте её заново из истории.",
  revision_conflict: "Задача изменилась. Откройте её заново из истории.",
  budget_exceeded: "Превышен лимит генерации. Попробуйте упростить запрос.",
  provider_auth: "Провайдер отклонил ключ или доступ. Проверьте настройки модели.",
  provider_limit: "Провайдер ограничил запросы или исчерпан баланс.",
  provider_model: "Провайдер отклонил запрос. Проверьте ID модели и поддержку JSON.",
  provider_unavailable: "Не удалось связаться с провайдером модели.",
  search_unavailable: "Не удалось открыть базу знаний. Повторите поиск позже.",
  model_error: "Не удалось получить ответ от модели. Проверьте провайдера в настройках.",
  byok_endpoint_not_allowed: "Base URL должен вести на публичный HTTPS API. Проверьте адрес и DNS.",
  byok_unavailable: "На этом сервере личные ключи пока недоступны.",
  invalid_request: "Сервер отклонил параметры запроса.",
  agent_unavailable: "Агент пока недоступен.",
};
export function errorText(error: unknown) {
  if (error instanceof Error && errors[error.message]) return errors[error.message];
  if (error instanceof Error && error.message === "403") return "Нет доступа к задаче.";
  if (error instanceof Error && error.message === "404") return "Задача больше недоступна.";
  return "Не удалось выполнить запрос. Попробуйте ещё раз.";
}
export function localRoute(path: string, prefix: string) {
  return path.startsWith(prefix) && !path.includes("\\") ? path : undefined;
}

export class Api {
  private session?: Promise<string>;

  private token() {
    this.session ??= fetch("/api/session", { credentials: "include" })
      .then(async response => {
        if (!response.ok) throw new Error(String(response.status));
        return (await response.json() as { csrf: string }).csrf;
      })
      .catch(error => {
        this.session = undefined;
        throw error;
      });
    return this.session;
  }

  private async request<T>(path: string, method = "GET", data?: object): Promise<T> {
    const token = await this.token();
    for (let attempt = 0; attempt < 2; attempt++) {
      const csrf = attempt ? await this.token() : token;
      const response = await fetch(path, {
        method, credentials: "include",
        headers: data ? { "Content-Type": "application/json", "X-CSRF-Token": csrf } : {},
        body: data ? JSON.stringify(data) : undefined,
      });
      if (response.status === 401 && attempt === 0) {
        this.session = undefined;
        continue;
      }
      const result = await response.json().catch(() => undefined);
      if (!response.ok) throw new Error(result?.error ?? String(response.status));
      return result as T;
    }
    throw new Error("401");
  }

  plugins = <T,>(path = "", data?: object) => this.request<T>("/api/plugins" + path, data ? "POST" : "GET", data);
  private catalogRequest?: Promise<CatalogSpec>;
  catalog = () => {
    // The startup preload and a quick first submission can overlap.
    this.catalogRequest ??= this.request<CatalogSpec>("/api/catalog")
      .finally(() => { this.catalogRequest = undefined; });
    return this.catalogRequest;
  };
  list = () => this.request<Pick<Workspace, "id" | "title" | "revision">[]>("/api/chats");
  create = (title: string) => this.request<Workspace>("/api/chats", "POST", { title });

  async read(id: string): Promise<Workspace> {
    const { history, ...chat } = await this.request<ChatResponse>(`/api/chats/${id}`);
    const latest = history?.at(-1);
    return {
      ...chat,
      generatedLayout: history?.findLast(turn => turn.layout)?.layout,
      originalPrompt: history?.[0]?.message,
      originalQuestion: history?.[0]?.clarification?.question,
      edits: history?.slice(1).map(turn => ({
        prompt: turn.message,
        reply: turn.clarification?.question || turn.answer?.trim() || "",
      })),
      canvas: chat.canvas?.surfaceId ? chat.canvas : null,
      sources: history?.findLast(turn => !turn.clarification)?.sources,
      answer: latest?.answer,
      clarification: latest?.clarification,
      questionsLeft: latest?.questions_left,
      web_report: latest?.web_report,
      submitted: !!latest,
    };
  }

  save = (id: string, revision: number, user: Model) =>
    this.request<{ revision: number }>(`/api/chats/${id}/canvas`, "PATCH", { revision, state: { user } });

  memory = () => this.request<MemoryItem[]>("/api/memory");
  knowledge = () => this.request<string[]>("/api/knowledge");
  async changeMemory(category: string, value: string | null, item?: MemoryItem) {
    const { id } = await this.request<{id: string}>("/api/actions", "POST", {
      kind: value === null ? "delete_memory" : "save_memory", category,
      target: item?.id, revision: item?.revision ?? 0, value,
    });
    await this.decide(id, true);
  }

  turn = (id: string, revision: number, message: string, byok?: BYOK, options?: ContextOptions) =>
    this.request<Run>("/api/turn", "POST", { chat_id: id, revision, request_id: crypto.randomUUID(), message, byok, display: displayContext(), ...options });

  cancel = (runId: string) => this.request("/api/cancel", "POST", { run_id: runId });
  decide = (id: string, approve: boolean) => this.request("/api/decision", "POST", { id, choice: approve ? "approve" : "reject" });

  flights = (id: string, revision: number, component: string, date: string) =>
    this.request<{ revision: number; a2ui?: Message[]; tool?: {status: string} }>(`/api/chats/${id}/actions/search_flights`, "POST", { revision, component_id: component, date });

  stream(path: string, onEvent: (event: RunEvent) => void, signal: AbortSignal) {
    return new Promise<void>((resolve, reject) => {
      const route = localRoute(path, "/api/runs/");
      if (!route || signal.aborted) return reject(new Error("cancelled"));
      const feed = new EventSource(route, { withCredentials: true });
      let lastPreview = 0;
      let fallback: ReturnType<typeof setTimeout>;
      const pending = new AbortController();
      // A stalled EventSource may still deliver its entire backlog at the end.
      // Compare server event IDs so a late frame cannot rewind the canvas.
      const pollPreview = async () => {
        try {
          const endpoint = route.replace(/\/events$/, "/preview");
          const result = await fetch(endpoint + "?after=" + lastPreview, {
            signal: pending.signal, cache: "no-store",
          });
          if (result.status === 200) {
            const frame = await result.json();
            if (!pending.signal.aborted && frame.index > lastPreview) {
              lastPreview = frame.index;
              onEvent({ stage: "preview", a2ui: frame.a2ui });
            }
          }
        } catch {
          // EventSource retains ownership of final results and error handling.
        }
        if (!pending.signal.aborted) fallback = setTimeout(pollPreview, 700);
      };
      fallback = setTimeout(pollPreview, 2500);
      const cleanup = () => {
        clearTimeout(fallback);
        pending.abort();
        clearTimeout(timeout);
        signal.removeEventListener("abort", abort);
        feed.close();
      };
      const abort = () => { cleanup(); reject(new Error("cancelled")); };
      const timeout = setTimeout(() => { cleanup(); reject(new Error("timeout")); }, 125_000);
      signal.addEventListener("abort", abort, { once: true });
      const stages: RunEvent["stage"][] = ["started", "analyzing", "searching", "generating", "preview", "a2ui", "sources", "confirmation_required", "completed", "cancelled", "error"];
      for (const stage of stages) {
        feed.addEventListener(stage, event => {
          if (!(event instanceof MessageEvent)) {
            if (feed.readyState === EventSource.CLOSED) {
              cleanup();
              reject(new Error("agent_unavailable"));
            }
            return;
          }
          try {
            if (stage === "preview") {
              clearTimeout(fallback);
              fallback = setTimeout(pollPreview, 2500);
              const index = Number(event.lastEventId);
              if (index && index <= lastPreview) return;
              lastPreview = index;
            }
            const data = JSON.parse(event.data);
            onEvent({ ...data, stage });
            if (stage === "error") {
              cleanup();
              const code = data.code === "invalid_ui" && data.validation_layer === "model_json"
                ? "invalid_model_json"
                : data.code;
              reject(new Error(code));
            } else if (stage === "completed" || stage === "cancelled") {
              cleanup();
              resolve();
            }
          } catch (error) {
            cleanup();
            reject(error);
          }
        });
      }
    });
  }
}
