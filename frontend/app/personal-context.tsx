import { useState } from "react";
import { Check, ChevronRight, Plus } from "lucide-react";
import type { Api } from "../lib/api";

export const sources = {
  calendar: {
    title: "Google Календарь",
    caption: "События и планы",
    help: "Выберите встречи на ближайшую неделю или откройте файл .ics. Для повторяющихся встреч в файле показывается начало серии.",
  },
  drive: {
    title: "Google Диск",
    caption: "Документы и файлы",
    help: "Выберите текстовый документ .txt, .md или .csv. На телефоне откройте Диск в приложении «Файлы».",
  },
  notion: {
    title: "Notion",
    caption: "Страницы и базы знаний",
    help: "Дайте Forma доступ в Notion, затем вставьте ссылку на нужную страницу. Forma запрашивает только её содержимое.",
  },
  obsidian: {
    title: "Obsidian",
    caption: "Личные заметки",
    help: "Выберите заметки Markdown из хранилища Obsidian. Файлы читаются на устройстве.",
  },
};
type Source = keyof typeof sources;
type Google = "drive" | "calendar";
type Item = { id: string; name: string; text?: string; mimeType?: string };
type Access = { access_token: string; expires_in: number; error?: string };
type OAuth = {
  initTokenClient: (options: {
    client_id: string;
    scope: string;
    include_granted_scopes: boolean;
    callback: (value: Access) => void;
    error_callback: () => void;
  }) => { requestAccessToken: () => void };
  revoke: (token: string, done: () => void) => void;
};
const scopes = { calendar: "calendar.events.readonly", drive: "drive.readonly" };
const tokens: Partial<Record<Google, { key: string; until: number }>> = {};
function googleSDK() {
  return (window as Window & { google?: { accounts: { oauth2: OAuth } } }).google?.accounts.oauth2;
}
function valid(k: Google) {
  return (tokens[k]?.until ?? 0) > Date.now();
}
function connect(k: Google, client: string) {
  return new Promise<void>((resolve, reject) => {
    const start = () => {
      const oauth = googleSDK();
      if (!oauth) return reject();
      oauth
        .initTokenClient({
          client_id: client,
          scope: "https://www.googleapis.com/auth/" + scopes[k],
          include_granted_scopes: false,
          error_callback: () => reject(),
          callback: (r) => {
            if (r.error || !r.access_token) return reject();
            tokens[k] = { key: r.access_token, until: Date.now() + 1000 * (r.expires_in - 45) };
            resolve();
          },
        })
        .requestAccessToken();
    };
    if (googleSDK()) start();
    else {
      const script = document.createElement("script");
      script.src = "https://accounts.google.com/gsi/client";
      script.onload = start;
      script.onerror = () => reject();
      document.head.append(script);
    }
  });
}
async function google(k: Google, path: string) {
  if (!valid(k)) throw Error("Подключите Google заново.");
  const r = await fetch("https://www.googleapis.com/" + path, {
    headers: { Authorization: "Bearer " + tokens[k]!.key },
    credentials: "omit",
    redirect: "error",
  });
  if (!r.ok) {
    if (r.status === 401) delete tokens[k];
    throw Error("Не удалось прочитать данные Google. Проверьте доступ.");
  }
  return r;
}
function dateLabel(d: string) {
  return d.length === 10 ? d : new Date(d).toLocaleString("ru", { dateStyle: "short", timeStyle: "short" });
}
async function loadGoogle(k: Google): Promise<Item[]> {
  if (k === "calendar") {
    const now = Date.now();
    const q = new URLSearchParams({
      timeMin: new Date(now).toISOString(),
      timeMax: new Date(now + 7 * 86400000).toISOString(),
      singleEvents: "true",
      orderBy: "startTime",
      maxResults: "100",
      fields: "items(id,start,end,summary)",
    });
    const { items = [] } = await (await google(k, "calendar/v3/calendars/primary/events?" + q)).json();
    return items.map(
      (e: {
        id: string;
        start: { dateTime: string; date: string };
        end: { dateTime: string };
        summary: string;
      }) => {
        const name =
          dateLabel(e.start.dateTime || e.start.date) +
          (e.end.dateTime ? " — " + dateLabel(e.end.dateTime) : "") +
          " · " +
          (e.summary || "Занято");
        return { id: e.id, name, text: name };
      },
    );
  }
  const q = new URLSearchParams({
    q: "trashed=false and (mimeType='application/vnd.google-apps.document' or mimeType='text/plain' or mimeType='text/markdown' or mimeType='text/csv')",
    orderBy: "modifiedTime desc",
    pageSize: "100",
    fields: "files(id,name,mimeType,size)",
  });
  const { files = [] } = await (await google(k, "drive/v3/files?" + q)).json();
  return files.filter((f: { size?: string }) => !f.size || Number(f.size) <= 2000000);
}
async function readDrive(item: Item) {
  if (!/^[\w-]+$/.test(item.id)) throw Error("Некорректный файл.");
  const doc = item.mimeType === "application/vnd.google-apps.document";
  return (
    await google(
      "drive",
      "drive/v3/files/" + item.id + (doc ? "/export?mimeType=text%2Fplain" : "?alt=media"),
    )
  ).text();
}
async function localFiles(files: File[], k: Source) {
  if (files.length > 20 || files.reduce((n, f) => n + f.size, 0) > 5000000)
    throw Error("Выберите до 20 файлов общим размером до 5 МБ.");
  const content: Item[] = [];
  for (const f of files) {
    const text = await f.text();
    if (k === "calendar") {
      if (!/BEGIN:VCALENDAR/i.test(text)) throw Error("Выберите календарь .ics.");
      const { default: ICAL } = await import("ical.js");
      const calendar = new ICAL.Component(ICAL.parse(text));
      for (const c of calendar.getAllSubcomponents("vevent")) {
        const e = new ICAL.Event(c);
        if (!c.hasProperty("dtstart") || c.getFirstPropertyValue("status") === "CANCELLED") continue;
        const name =
          (e.startDate.isDate ? e.startDate.toString() : dateLabel(e.startDate.toString())) +
          " · " +
          (e.summary || "Занято") +
          (e.isRecurring() ? " (серия)" : "");
        content.push({ id: String(content.length), name, text: name });
      }
    } else {
      if (!/\.(md|markdown|txt|csv)$/i.test(f.name) || text.includes("\0"))
        throw Error("Нужен текстовый файл .md, .txt или .csv.");
      content.push({ id: String(content.length), name: f.name, text: f.name + "\n" + text });
    }
  }
  return content;
}
function pageId(link: string) {
  const url = new URL(link);
  if (url.protocol !== "https:" || !/(^|\.)notion\.(so|site|com)$/.test(url.hostname)) throw Error();
  const id = (url.searchParams.get("p") || url.pathname.replace(/\/$/, "").split("/").pop() || "")
    .replaceAll("-", "")
    .match(/[a-f0-9]{32}$/i);
  if (!id) throw Error();
  return id[0];
}
function Mark({ kind }: { kind: Source }) {
  return (
    <span aria-hidden className={"plug-mark mark-" + kind}>
      {kind === "calendar" ? (
        "31"
      ) : kind === "notion" ? (
        "N"
      ) : kind === "drive" ? (
        <svg width="34" height="31" viewBox="0 0 34 31">
          <path d="M1 21L12 2H22L11 21Z" fill="#1ba768" />
          <path d="M12 2H22L33 21H23Z" fill="#fbbc04" />
          <path d="M1 21H33L28 29H6Z" fill="#4285f4" />
        </svg>
      ) : (
        <svg width="30" height="34" viewBox="0 0 30 34">
          <path fill="#7445df" d="M16 1L27 9L24 30L12 33L2 22L6 11Z" />
          <path fill="#a886fc" d="M16 1L27 9L14 15L2 22L6 11Z" />
          <path fill="#5233ab" d="M14 15L24 30L12 33Z" />
        </svg>
      )}
    </span>
  );
}
export function SourceRows({ open, notion }: { open: (s: string) => void; notion: boolean }) {
  return (
    <>
      {(Object.keys(sources) as Source[]).map((k) => {
        const connected = k === "notion" ? notion : k !== "obsidian" && valid(k);
        return (
          <div key={k} className="plug-row">
            <button onClick={() => open(k)}>
              <Mark kind={k} />
              <span>
                {sources[k].title}
                <small>{connected ? "Подключено" : sources[k].caption}</small>
              </span>
            </button>
            <button aria-label={"Открыть " + sources[k].title} onClick={() => open(k)}>
              {connected ? <Check size={20} /> : <Plus size={22} />}
            </button>
          </div>
        );
      })}
    </>
  );
}
export function SourceView({
  existing,
  kind: k,
  api,
  client,
  notion,
  refresh,
  draft,
  demo,
}: {
  existing: string;
  kind: Source;
  api: Api;
  client?: string;
  notion: boolean;
  refresh: () => Promise<void>;
  draft: (s: string, append?: boolean) => void;
  demo: boolean;
}) {
  const [items, set] = useState<Item[]>([]),
    [text, preview] = useState<string | null>(null),
    [url, link] = useState(""),
    [busy, wait] = useState(false),
    [error, warn] = useState(""),
    [selected, select] = useState<string[]>([]),
    [query, search] = useState("");
  const [truncated, trim] = useState(false);
  const googleKind = k === "calendar" || k === "drive" ? k : null;
  async function run(action: () => Promise<void>) {
    wait(true);
    warn("");
    try {
      await action();
    } catch (e) {
      warn(
        e instanceof Error && /^(Нужен|Выберите|Подключите|Не удалось|Вставьте)/.test(e.message)
          ? e.message
          : "Не получилось прочитать источник. Проверьте разрешения и повторите.",
      );
    } finally {
      wait(false);
    }
  }
  function show(value: string, cut = false) {
    preview(value.slice(0, 3000));
    trim(cut || value.length > 3000);
    if (!value.trim()) warn("Нет текста для импорта.");
  }
  function fill(list: Item[]) {
    set(list);
    select([]);
    search("");
    if (!list.length) warn("Нет доступных записей.");
    else if (list.length === 1 && list[0].text) show(list[0].text);
  }
  if (text !== null) {
    const prefix = sources[k].title + "\n";
    const combined = prefix + text.trim() + "\n\n" + (existing.trim() ? existing : "Задача: ");
    const fits = combined.length <= 4000;
    return (
      <div className="plug-card">
        Контекст задачи
        <p>
          {truncated ? "Показан фрагмент. " : ""}Можно убрать лишнее. Модель получит этот текст только после
          отправки задачи.
        </p>
        <textarea
          aria-label="Контекст"
          value={text}
          maxLength={3000}
          onChange={(e) => preview(e.target.value)}
        />
        {!fits && (
          <p role="alert">Сократите текст на {combined.length - 4000} симв. или создайте отдельную задачу.</p>
        )}
        <button
          className="plug-primary"
          disabled={!text.trim() || !fits}
          onClick={() => draft(combined, true)}
        >
          {existing.trim() ? "Добавить в черновик" : "В черновик"}
        </button>
        {existing.trim() && (
          <button
            className="context-back"
            disabled={!text.trim()}
            onClick={() => draft(prefix + text.trim() + "\n\nЗадача: ")}
          >
            В отдельную задачу
          </button>
        )}
        <button
          className="context-back"
          onClick={() => {
            preview(null);
            trim(false);
          }}
        >
          Выбрать другое
        </button>
      </div>
    );
  }
  return (
    <>
      {error && <p role="alert">{error}</p>}
      <div className="plug-card">
        {sources[k].help}
        {googleKind && !client && <p>Сейчас доступен импорт из файла. Вход через Google пока не настроен.</p>}
        {googleKind && client && (
          <>
            <p>
              {k === "calendar"
                ? "Доступ к событиям только для чтения. Используем основной календарь."
                : "Google запросит чтение Диска. Покажем до 100 последних текстовых документов."}{" "}
              Подключение действует в этой вкладке.
            </p>
            <button
              disabled={busy || demo}
              className="plug-primary"
              onClick={() =>
                run(async () => {
                  if (!valid(googleKind)) await connect(googleKind, client);
                  fill(await loadGoogle(googleKind));
                })
              }
            >
              {valid(googleKind) ? "Обновить список" : "Подключить Google"}
            </button>
            {valid(googleKind) && (
              <button
                className="plug-danger"
                onClick={() => {
                  googleSDK()?.revoke(tokens[googleKind]!.key, () => {});
                  delete tokens.drive;
                  delete tokens.calendar;
                  set([]);
                }}
              >
                Отключить Google
              </button>
            )}
          </>
        )}
        {k !== "notion" && (
          <label className="pick-file">
            {k === "calendar" ? "Открыть .ics" : k === "obsidian" ? "Выбрать заметки" : "Выбрать файлы"}
            <input
              type="file"
              multiple
              disabled={busy}
              accept={k === "calendar" ? ".ics,text/calendar" : ".md,.markdown,.txt,.csv"}
              onChange={(e) => {
                const files = Array.from(e.target.files || []);
                e.target.value = "";
                if (files.length) void run(async () => fill(await localFiles(files, k)));
              }}
            />
          </label>
        )}
        {k === "notion" &&
          (!notion ? (
            <button
              className="plug-primary"
              disabled={busy || demo}
              onClick={() =>
                run(async () => {
                  const r = await api.plugins<{ url: string }>("/notion/start", {});
                  location.assign(r.url);
                })
              }
            >
              Подключить Notion
            </button>
          ) : (
            <>
              <label>
                Ссылка на страницу
                <input
                  type="url"
                  placeholder="https://…"
                  value={url}
                  onChange={(e) => link(e.target.value)}
                />
              </label>
              <button
                className="plug-primary"
                disabled={busy || !url.trim()}
                onClick={() =>
                  run(async () => {
                    let id;
                    try {
                      id = pageId(url.trim());
                    } catch {
                      throw Error("Вставьте ссылку на страницу Notion.");
                    }
                    const r = await api.plugins<{ text: string; truncated: boolean }>("/notion/page", {
                      page_id: id,
                    });
                    show(r.text, r.truncated);
                  })
                }
              >
                Посмотреть текст
              </button>
              <button
                disabled={busy}
                className="plug-danger"
                onClick={() =>
                  run(async () => {
                    await api.plugins("/notion/disconnect", {});
                    await refresh();
                  })
                }
              >
                Отключить в Forma
              </button>
              <p>Для полного отзыва прав удалите подключение и в Notion.</p>
            </>
          ))}
      </div>
      {busy && <p role="status">Загрузка…</p>}
      {!!items.length && (
        <div className="plug-card">
          <input
            placeholder="Поиск"
            aria-label="Поиск"
            value={query}
            onChange={(e) => search(e.target.value)}
          />
          {items
            .filter((i) => i.name.toLowerCase().includes(query.toLowerCase()))
            .slice(0, 100)
            .map((i) => (
              <button
                className="context-item"
                key={i.id}
                disabled={busy}
                aria-pressed={selected.includes(i.id)}
                onClick={() => {
                  if (i.text === undefined) {
                    void run(async () => show(i.name + "\n" + (await readDrive(i))));
                    return;
                  }
                  select(
                    selected.includes(i.id) ? selected.filter((id) => id !== i.id) : [...selected, i.id],
                  );
                }}
              >
                {i.name}
                {selected.includes(i.id) ? <Check size={18} /> : <ChevronRight size={18} />}
              </button>
            ))}
          {!!selected.length && (
            <button
              className="plug-primary"
              onClick={() =>
                show(
                  items
                    .filter((i) => selected.includes(i.id))
                    .map((i) => i.text)
                    .join("\n\n"),
                )
              }
            >
              Посмотреть выбор · {selected.length}
            </button>
          )}
        </div>
      )}
    </>
  );
}
