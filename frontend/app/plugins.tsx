import { ArrowLeft, Check, ChevronRight, Copy, Plus, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { Api } from "../lib/api";
import { describeTask } from "../lib/task-icon";
import { MobileSheet } from "./mobile-sheet";
import { SourceRows, SourceView, sources } from "./personal-context";
import "./plugins.css";

type Table = {
  id: string;
  title: string;
  fields: { key: string; label: string }[];
  append: boolean;
  fingerprint: string;
};
type Grant = {
  id: string;
  name: string;
  chat: string;
  append: boolean;
  expires: number;
  fingerprint: string;
};
type Inventory = {
  notion?: boolean;
  googleClient?: string;
  connected: boolean;
  apps: Table[];
  grants: Grant[];
};
type Project = { name: string; id: string };
type Props = {
  api: Api;
  demo: boolean;
  mobile: boolean;
  callback: string;
  dismiss: () => void;
  existing: string;
  draft: (text: string, append?: boolean) => void;
};

function CopyValue({ label, value }: { label: string; value: string }) {
  const [copied, set] = useState(false);
  return (
    <label className="plug-copy">
      {label}
      <span>
        <input readOnly value={value} onFocus={(e) => e.target.select()} />
        <button
          aria-label={"Скопировать " + label}
          onClick={async (e) => {
            const input = e.currentTarget.parentElement?.querySelector("input");
            try {
              await navigator.clipboard.writeText(value);
              set(true);
            } catch {
              input?.select();
            }
          }}
        >
          {copied ? <Check size={18} /> : <Copy size={18} />}
        </button>
      </span>
    </label>
  );
}

export function Plugins({ api, demo, mobile, callback, dismiss, draft, existing }: Props) {
  const [mine, select] = useState(false);
  const [page, go] = useState(callback.split("-")[0]);
  const [data, set] = useState<Inventory>({ connected: false, apps: [], grants: [] });
  const [error, warn] = useState(
    callback.endsWith("-failed") ? "Подключение отменено или истекло. Попробуйте ещё раз." : "",
  );
  const [busy, wait] = useState(false);
  const [projects, list] = useState<Project[]>([]);
  const [name, rename] = useState("");
  const [write, allow] = useState(false);
  const [secret, reveal] = useState("");
  const app = data.apps.find((a) => a.id === page);
  const grants = data.grants.filter((g) => g.chat === page);
  const disabled = busy || demo;
  async function load() {
    set(await api.plugins<Inventory>());
  }
  async function run(action: () => Promise<void>) {
    if (disabled) return;
    warn("");
    wait(true);
    try {
      await action();
    } catch (e) {
      warn(
        e instanceof Error && e.message === "grant_limit"
          ? "Достигнут лимит ключей. Отзовите неиспользуемые."
          : "Не удалось выполнить действие. Проверьте подключение и повторите.",
      );
    } finally {
      wait(false);
    }
  }
  useEffect(() => {
    if (demo) return;
    let live = true;
    wait(true);
    api
      .plugins<Inventory>()
      .then((v) => {
        if (live) set(v);
      })
      .catch(() => {
        if (live) warn("Не удалось загрузить плагины. Закройте панель и попробуйте снова.");
      })
      .finally(() => {
        if (live) wait(false);
      });
    return () => {
      live = false;
    };
  }, [api, demo]);
  function connect() {
    void run(async () => {
      const result = await api.plugins<{ url: string }>("/zamysel/start", {});
      location.assign(result.url);
    });
  }
  function back() {
    go("");
    warn("");
    reveal("");
    rename("");
    allow(false);
    list([]);
  }
  const source = Object.hasOwn(sources, page) ? (page as keyof typeof sources) : undefined;
  const title = source ? sources[source].title : (app?.title ?? (page === "zamysel" ? "Замысел" : "Плагины"));
  return (
    <MobileSheet
      visible
      title={title}
      className="plugins"
      dismiss={dismiss}
      action={
        page ? (
          <button className="task-new" aria-label="Назад" onClick={back} disabled={busy}>
            <ArrowLeft size={20} />
          </button>
        ) : !mobile ? (
          <button className="task-new" aria-label="Закрыть" onClick={dismiss}>
            <X size={19} />
          </button>
        ) : undefined
      }
    >
      {!page && (
        <div className="plug-switch" data-mine={mine}>
          <button aria-pressed={!mine} onClick={() => select(false)}>
            Интеграции
          </button>
          <button aria-pressed={mine} onClick={() => select(true)}>
            Создано мной
          </button>
        </div>
      )}
      {demo && <p>Подключения доступны в основной версии Forma.</p>}
      {error && <p role="alert">{error}</p>}
      {busy && <p role="status">Загрузка…</p>}
      <div key={page + mine} className="plug-body">
        {!page && !mine && (
          <div className="plug-row">
            <button onClick={() => go("zamysel")}>
              <span className="plug-mark">З</span>
              <span>
                Замысел<small>{data.connected ? "Подключён" : "Проекты и контекст"}</small>
              </span>
            </button>
            <button
              aria-label={data.connected ? "Открыть Замысел" : "Подключить Замысел"}
              disabled={disabled}
              onClick={data.connected ? () => go("zamysel") : connect}
            >
              {data.connected ? <Check size={21} /> : <Plus size={22} />}
            </button>
          </div>
        )}
        {!page && !mine && <SourceRows open={go} notion={!!data.notion} />}
        {source && (
          <SourceView
            existing={existing}
            kind={source}
            api={api}
            client={data.googleClient}
            notion={!!data.notion}
            refresh={load}
            draft={draft}
            demo={demo}
          />
        )}
        {!page && mine && (
          <>
            <p>Дайте внешнему агенту доступ к данным выбранного приложения через MCP.</p>
            {data.apps.map((a) => {
              const icon = describeTask(a.title, a.id);
              const count = data.grants.filter(
                (g) => g.chat === a.id && g.fingerprint === a.fingerprint,
              ).length;
              return (
                <div key={a.id} className="plug-row">
                  <button onClick={() => go(a.id)}>
                    <img alt="" src={icon.src} style={icon.style} />
                    <span>
                      {a.title}
                      <small>{count ? "Активных ключей · " + count : "Доступ закрыт"}</small>
                    </span>
                    <ChevronRight size={18} />
                  </button>
                </div>
              );
            })}
            {!busy && !data.apps.length && !demo && (
              <div className="plug-card">
                Здесь появятся приложения с совместимой таблицей, доской или списком.
                <button
                  className="plug-primary"
                  onClick={() =>
                    draft("Создай реестр книг с доступом через MCP. Поля — название, автор и моя заметка.")
                  }
                >
                  Попробовать на библиотеке
                </button>
              </div>
            )}
            {data.grants
              .filter((g) => !data.apps.some((a) => a.id === g.chat))
              .map((g) => (
                <div className="plug-card" key={g.id}>
                  {g.name} · Приложение изменилось
                  <button
                    className="plug-danger"
                    disabled={busy}
                    onClick={() =>
                      run(async () => {
                        await api.plugins("/revoke/" + g.id, {});
                        await load();
                      })
                    }
                  >
                    Отозвать ключ
                  </button>
                </div>
              ))}
          </>
        )}
        {page === "zamysel" && (
          <>
            <div className="plug-card">
              Перенесите описание проекта из Замысла в новую задачу.
              <p>Forma читает список проектов и файл context.md. Вы увидите текст до отправки модели.</p>
              {!data.connected ? (
                <button className="plug-primary" disabled={disabled} onClick={connect}>
                  Подключить Замысел
                </button>
              ) : (
                <button
                  className="plug-primary"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const items = await api.plugins<Project[]>("/zamysel/projects");
                      list(items);
                      if (!items.length) warn("Нет доступных проектов.");
                    })
                  }
                >
                  Выбрать проект
                </button>
              )}
            </div>
            {projects.map((p) => (
              <div className="plug-row" key={p.id}>
                <button
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      const doc = await api.plugins<{ text: string; truncated: boolean }>(
                        "/zamysel/projects/" + encodeURIComponent(p.id),
                      );
                      draft(
                        "Контекст проекта «" +
                          p.name.slice(0, 100) +
                          "» из Замысла" +
                          (doc.truncated ? " (фрагмент)" : "") +
                          "\n" +
                          doc.text +
                          "\n\nЗадача: ",
                      );
                    })
                  }
                >
                  <span>{p.name}</span>
                  <ChevronRight size={18} />
                </button>
              </div>
            ))}
            {data.connected && (
              <button
                className="plug-danger"
                disabled={busy}
                onClick={() =>
                  run(async () => {
                    await api.plugins("/zamysel/disconnect", {});
                    list([]);
                    await load();
                  })
                }
              >
                Отключить Замысел
              </button>
            )}
          </>
        )}
        {app && (
          <>
            <div className="plug-card">
              Доступные поля<p>{app.fields.map((f) => f.label + " (" + f.key + ")").join(" · ")}</p>
              <CopyValue label="Адрес MCP · Streamable HTTP" value={location.origin + "/api/mcp"} />
              <p>Чтение всех строк · list_records{app.append ? " · Можно разрешить add_record" : ""}</p>
            </div>
            {secret ? (
              <div className="plug-card">
                <CopyValue label="Заголовок Authorization" value={"Bearer " + secret} />
                <p>Скопируйте сейчас. После закрытия ключ больше не показывается. Срок — до 30 дней.</p>
                <button className="plug-primary" onClick={() => reveal("")}>
                  Готово
                </button>
              </div>
            ) : (
              <form
                className="plug-card"
                onSubmit={(e) => {
                  e.preventDefault();
                  void run(async () => {
                    const result = await api.plugins<{ token: string }>("/grants", {
                      chat: app.id,
                      fingerprint: app.fingerprint,
                      name: name.trim(),
                      append: write,
                    });
                    reveal(result.token);
                    rename("");
                    allow(false);
                    await load();
                  });
                }}
              >
                <input
                  aria-label="Имя агента"
                  placeholder="Имя агента"
                  required
                  maxLength={64}
                  value={name}
                  onChange={(e) => rename(e.target.value)}
                />
                {app.append && (
                  <label>
                    <input type="checkbox" checked={write} onChange={(e) => allow(e.target.checked)} />{" "}
                    Разрешить добавлять строки
                  </label>
                )}
                <button className="plug-primary" disabled={disabled || !name.trim()}>
                  Выдать ключ
                </button>
              </form>
            )}
            {grants.map((g) => (
              <div className="plug-card" key={g.id}>
                {g.name}
                <p>
                  {g.fingerprint !== app.fingerprint
                    ? "Поля изменились. Ключ заблокирован"
                    : g.append
                      ? "Чтение и добавление"
                      : "Только чтение"}{" "}
                  · до {new Date(g.expires * 1000).toLocaleDateString("ru")}
                </p>
                <button
                  className="plug-danger"
                  disabled={busy}
                  onClick={() =>
                    run(async () => {
                      await api.plugins("/revoke/" + g.id, {});
                      reveal("");
                      await load();
                    })
                  }
                >
                  Отозвать доступ
                </button>
              </div>
            ))}
          </>
        )}
      </div>
    </MobileSheet>
  );
}
