"use client";
import { Program } from "./program";

import { createComponentImplementation } from "@a2ui/react";
import { CommonSchemas as C } from "@a2ui/web_core/v1_0";
import type { ComponentContext } from "@a2ui/web_core";
import { useEffect, useRef, useState, type DragEvent } from "react";
import { z } from "zod";
import { bindingPath } from "./a2ui-fields";
import type { Model } from "./protocol";

const text = C.DynamicString;
const value = C.DynamicValue;
const dateFormat = new Intl.DateTimeFormat("ru-RU", { month: "long", year: "numeric", timeZone: "UTC" });
const dayFormat = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", timeZone: "UTC" });
const str = (v: unknown) => ["string", "number", "boolean"].includes(typeof v) ? String(v) : "";
const finite = (v: unknown, fallback = 0) => typeof v === "number" && Number.isFinite(v) ? v : fallback;
const isRecord = (row: unknown): row is Model => row !== null && typeof row === "object" && !Array.isArray(row);
const records = (v: unknown): Model[] => Array.isArray(v) ? v.filter(isRecord).slice(0, 200) : [];
const iso = (date: Date) => date.toISOString().slice(0, 10);
const today = () => iso(new Date());
const validDate = (date: string) => /^\d{4}-\d{2}-\d{2}$/.test(date) && Number.isFinite(Date.parse(date));
const addDays = (date: Date, count: number) => new Date(date.getTime() + count * 86_400_000);
const day = (date: string) => new Date(date + "T00:00:00Z");
const field = (key: unknown): key is string => typeof key === "string" && /^[A-Za-z][A-Za-z0-9_]{0,63}$/.test(key) && !["constructor", "prototype"].includes(key);

function listPath(context: ComponentContext, key: string) {
  const relative = bindingPath(context.componentModel.properties, key);
  return relative && context.dataContext.resolvePath(relative);
}

// Template fields update individual paths. A list prop can still hold the
// snapshot from before that edit when a move replaces the entire array.
function currentItems(context: ComponentContext, path: string | undefined): unknown[] {
  const items = path && context.dataContext.dataModel.get(path);
  return Array.isArray(items) ? items : [];
}

function boundRecords(value: unknown) {
  const all: unknown[] = Array.isArray(value) ? value : [];
  const visible = all.slice(0, 200).flatMap((record, index) => isRecord(record) ? [{ record, index }] : []);
  return { all, visible };
}

const Calendar = createComponentImplementation({
  name: "Calendar", schema: z.object({ events: value, selectedDate: text.optional(), view: z.enum(["month", "week", "agenda"]).optional() }),
}, function CalendarView({ props, context }) {
  const bound = !!bindingPath(context.componentModel.properties, "selectedDate");
  const [picked, setPicked] = useState("");
  const selected = bound ? props.selectedDate ?? "" : picked;
  const [anchor, setAnchor] = useState(() => validDate(selected) ? selected : today());
  useEffect(() => { if (validDate(selected)) setAnchor(selected); }, [selected]);
  const date = day(anchor);
  const week = props.view === "week";
  const agenda = props.view === "agenda";
  const first = week ? date : new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), 1));
  const start = addDays(first, -((first.getUTCDay() + 6) % 7));
  const days = Array.from({ length: week ? 7 : 42 }, (_, i) => addDays(start, i));
  const events = records(props.events).filter(e => validDate(str(e.date))).sort((a, b) => str(a.date).localeCompare(str(b.date)));
  const onDate = (key: string) => events.filter(e => str(e.date) <= key && key <= (str(e.endDate) || str(e.date)));
  function move(direction: number) {
    if (week) setAnchor(iso(addDays(date, direction * 7)));
    else setAnchor(iso(new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + direction, 1))));
  }
  function select(key: string) {
    setAnchor(key);
    if (bound) props.setSelectedDate(key);
    else setPicked(key);
  }
  const visibleEvents = agenda
    ? events.filter(e => str(e.date).slice(0, 7) === anchor.slice(0, 7))
    : selected ? onDate(selected) : [];
  return <section className="ui-panel ui-calendar" aria-label="Календарь">
    <header className="ui-between"><strong>{week ? `${dayFormat.format(start)} – ${dayFormat.format(addDays(start, 6))}` : dateFormat.format(date)}</strong>
      <span className="ui-actions">
        <button type="button" className="ui-button ui-icon" aria-label="Предыдущий период" onClick={() => move(-1)}>‹</button>
        <button type="button" className="ui-button ui-icon" aria-label="Следующий период" onClick={() => move(1)}>›</button>
      </span>
    </header>
    {!agenda && <div className="ui-calendar-grid">
      {["Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс"].map(name => <span key={name}>{name}</span>)}
      {days.map(date => {
        const key = iso(date);
        const count = onDate(key).length;
        return <button type="button" key={key} aria-pressed={key === selected} aria-label={`${dayFormat.format(date)}${count ? `, событий: ${count}` : ""}`}
          data-quiet={!week && date.getUTCMonth() !== first.getUTCMonth()}
          data-event={count > 0} onClick={() => select(key)}>{date.getUTCDate()}</button>;
      })}
    </div>}
    {(agenda || visibleEvents.length > 0) && <ul className="ui-event-list">
      {visibleEvents.length ? visibleEvents.map(e => <li key={str(e.id)}>
        {agenda ? <button className="ui-button" type="button" onClick={() => select(str(e.date))} aria-pressed={str(e.date) === selected}>{dayFormat.format(day(str(e.date)))}</button> :
          <small>{dayFormat.format(day(str(e.date)))}</small>} {str(e.label)}
      </li>) : <li>Нет событий</li>}
    </ul>}
  </section>;
});

const ProgressBar = createComponentImplementation({
  name: "ProgressBar", schema: z.object({ value: C.DynamicNumber, max: C.DynamicNumber, label: text.optional() }),
}, ({ props }) => {
  const max = Math.max(1, finite(props.max, 1));
  const current = Math.min(max, Math.max(0, finite(props.value)));
  return <section className="ui-panel ui-progress"><div className="ui-between"><strong>{props.label || "Прогресс"}</strong><output>{Math.round(current * 100 / max)}%</output></div>
    <progress aria-label={props.label ?? "Прогресс"} max={max} value={current} />
  </section>;
});

const Stepper = createComponentImplementation({
  name: "Stepper", schema: z.object({ steps: value, activeIndex: C.DynamicNumber, linear: C.DynamicBoolean.optional(), completed: C.DynamicStringList.optional() }),
}, ({ props, context }) => {
  const steps = records(props.steps);
  const current = Math.min(steps.length - 1, Math.max(0, Math.trunc(finite(props.activeIndex))));
  const canEdit = !!bindingPath(context.componentModel.properties, "activeIndex");
  if (!steps.length) return null;
  const complete = !!props.completed && steps.every(step => props.completed?.includes(str(step.id)));
  return <section className="ui-panel ui-stepper" aria-label="Шаги">
    <div className="ui-between"><span className="ui-chip" role="status">{complete ? "Готово" : `Шаг ${current + 1} из ${steps.length}`}</span></div>
    <ol>{steps.map((step, index) => {
      const completed = props.completed ? props.completed.includes(str(step.id)) : index < current;
      const disabled = !canEdit || props.linear && index > current + 1;
      return <li key={str(step.id)} data-completed={completed}>
        <button type="button" disabled={disabled} aria-current={!complete && index === current ? "step" : undefined} onClick={() => props.setActiveIndex(index)}>
          <span aria-hidden="true">{completed ? "✓" : index + 1}</span><b>{str(step.label)}</b>
        </button>
      </li>;
    })}</ol>
  </section>;
});

const Flashcard = createComponentImplementation({
  name: "Flashcard", schema: z.object({ front: C.ComponentId, back: C.ComponentId, flipped: C.DynamicBoolean.optional() }),
}, function FlashcardView({ props, context, buildChild }) {
  const [local, setLocal] = useState(false);
  const bound = !!bindingPath(context.componentModel.properties, "flipped");
  const back = bound ? !!props.flipped : local;
  return <section className="ui-panel ui-flashcard">
    <span className="ui-chip">{back ? "Ответ" : "Карточка"}</span>
    <div className="ui-flashcard-content" aria-live="polite">
      <div hidden={back}>{buildChild(props.front)}</div>
      <div hidden={!back}>{buildChild(props.back)}</div>
    </div>
    <button className="ui-button" type="button" data-variant="primary" onClick={() => bound ? props.setFlipped(!back) : setLocal(!back)}>
      {back ? "К вопросу" : "Показать ответ"}
    </button>
  </section>;
});

const Timer = createComponentImplementation({
  name: "Timer", schema: z.object({ durationMs: C.DynamicNumber, state: value, label: text.optional(), onComplete: C.Action.optional() }),
}, function TimerView({ props, context }) {
  const state = props.state && typeof props.state === "object" && !Array.isArray(props.state) ? props.state as Model : {};
  const duration = Math.max(0, Math.min(86_400_000, finite(props.durationMs)));
  const initialElapsed = Math.min(duration, Math.max(0, finite(state.elapsedMs)));
  const running = state.status === "running";
  const canEdit = !!bindingPath(context.componentModel.properties, "state");
  const [elapsed, setElapsed] = useState(initialElapsed);
  const set = useRef(props.setState);
  set.current = props.setState;
  const startRef = useRef(0);

  useEffect(() => {
    setElapsed(initialElapsed);
    if (!running || !canEdit) return;
    startRef.current = Date.now() - initialElapsed;
    function tick() {
      const time = Math.min(duration, Math.max(0, Date.now() - startRef.current));
      setElapsed(time);
      if (time === duration) set.current({ status: "completed", elapsedMs: duration });
    }
    const timer = setInterval(tick, 200);
    tick();
    return () => clearInterval(timer);
  }, [duration, initialElapsed, running, canEdit]);
  const seconds = Math.ceil(Math.max(0, duration - elapsed) / 1000);
  const time = [Math.floor(seconds / 60), seconds % 60].map(n => String(n).padStart(2, "0")).join(":");
  const complete = state.status === "completed" || seconds === 0;
  return <section className="ui-panel ui-timer">
    <strong>{props.label || "Таймер"}</strong>
    <div className="ui-between"><output aria-label="Оставшееся время">{time}</output>
      <div className="ui-actions">
        <button className="ui-button" type="button" data-variant="primary" disabled={!canEdit || !duration}
          onClick={() => props.setState(running
            ? { status: "paused", elapsedMs: Math.max(0, Math.min(duration, Date.now() - startRef.current)) }
            : { status: "running", elapsedMs: complete ? 0 : elapsed })}>
          {running ? "Пауза" : state.status === "paused" ? "Продолжить" : complete ? "Сначала" : "Начать"}
        </button>
        {complete && !!props.onComplete && <button className="ui-button" type="button" onClick={() => void props.onComplete?.()}>Продолжить</button>}
      </div>
    </div>
    <small role="status">{complete ? "Время вышло" : state.status === "paused" ? "Отсчёт приостановлен" : "Обратный отсчёт"}</small>
  </section>;
});

function allowDrop(event: DragEvent) {
  if (event.dataTransfer.types.includes("application/x-a2ui-row")) event.preventDefault();
}

const SortableList = createComponentImplementation({
  name: "SortableList", schema: z.object({ items: value, templates: C.ChildList, direction: z.enum(["horizontal", "vertical"]).optional() }),
}, function SortableView({ props, context, buildChild }) {
  const path = listPath(context, "items");
  const { visible } = boundRecords(props.items);
  const drag = useRef(-1);
  const [dropTarget, setDropTarget] = useState(-1);
  function endDrag() {
    drag.current = -1;
    setDropTarget(-1);
  }
  function move(from: number, to: number) {
    const all = currentItems(context, path);
    if (from < 0 || from >= all.length || to < 0 || to >= all.length || from === to) return;
    const updated = [...all];
    updated.splice(to, 0, ...updated.splice(from, 1));
    props.setItems(updated);
  }
  return <ol className="ui-panel ui-sortable" data-direction={props.direction}>
    {visible.map(({ record, index }, position) => {
      const child = props.templates[index];
      const previous = visible[position - 1];
      const next = visible[position + 1];
      return <li key={str(record.id) || index} data-drop-target={dropTarget === index || undefined} onDragOver={event => {
        if (drag.current < 0) return;
        allowDrop(event);
        setDropTarget(index);
      }} onDrop={event => {
        if (drag.current < 0) return;
        event.preventDefault();
        move(drag.current, index);
        endDrag();
      }}>
        {path && <span className="ui-grip" draggable onDragStart={event => {
          drag.current = index; setDropTarget(index);
          event.dataTransfer.setData("application/x-a2ui-row", "row"); event.dataTransfer.effectAllowed = "move";
        }} onDragEnd={endDrag} aria-hidden="true">⠿</span>}
        <div className="ui-sortable-content">{typeof child === "string" ? buildChild(child) : child && buildChild(child.id, child.basePath)}</div>
        {path && <div className="ui-actions">
          <button className="ui-button ui-icon" type="button" aria-label={`Переместить элемент ${position + 1} раньше`} disabled={!previous} onClick={() => move(index, previous.index)}>{props.direction === "horizontal" ? "‹" : "↑"}</button>
          <button className="ui-button ui-icon" type="button" aria-label={`Переместить элемент ${position + 1} позже`} disabled={!next} onClick={() => move(index, next.index)}>{props.direction === "horizontal" ? "›" : "↓"}</button>
        </div>}
      </li>;
    })}
  </ol>;
});

const Kanban = createComponentImplementation({
  name: "Kanban", schema: z.object({ items: value, groups: value, groupField: z.string(), templates: C.ChildList }),
}, function KanbanView({ props, context, buildChild }) {
  const path = listPath(context, "items");
  const { visible } = boundRecords(props.items);
  const groups = records(props.groups);
  const groupField = props.groupField;
  const [mobileGroup, setMobileGroup] = useState<string>();
  const drag = useRef(-1);
  function move(index: number, group: string) {
    const all = currentItems(context, path);
    const card = all[index];
    if (!path || !isRecord(card) || !field(groupField) || groupField === "id" ||
        !groups.some(g => g.id === group) || card[groupField] === group) return;
    props.setItems(all.map((item, i) => i === index ? { ...card, [groupField]: group } : item));
  }
  if (!field(groupField)) return null;
  const known = new Set(groups.map(group => group.id));
  const cols = visible.some(({ record }) => !known.has(record[groupField]))
    ? [...groups, { id: "", label: "Без группы" }] : groups;
  const activeGroup = mobileGroup !== undefined && cols.some(group => str(group.id) === mobileGroup)
    ? mobileGroup : str(cols[0]?.id);
  return <div className="ui-kanban-board">
    {cols.length > 1 && <div className="ui-kanban-switcher" role="group" aria-label="Статус карточек">
      {cols.map(group => {
        const id = str(group.id);
        return <button key={id} type="button" aria-pressed={id === activeGroup}
          onClick={() => setMobileGroup(id)}>{str(group.label)}</button>;
      })}
    </div>}
    <div className="ui-kanban">
      {cols.map(group => {
        const id = str(group.id);
        const groupItems = visible.filter(({ record }) => id ? record[groupField] === id : !known.has(record[groupField]));
        return <section className="ui-kanban-column" key={id} data-mobile-active={id === activeGroup} onDragOver={id ? allowDrop : undefined} onDrop={id ? event => {
          event.preventDefault(); move(drag.current, id); drag.current = -1;
        } : undefined}>
          <header className="ui-between"><strong>{str(group.label)}</strong><span className="ui-chip">{groupItems.length}</span></header>
          {groupItems.length ? groupItems.map(({ record, index }) => {
            const child = props.templates[index];
            return <article key={str(record.id) || index} draggable={!!path} onDragStart={event => {
              drag.current = index; event.dataTransfer.setData("application/x-a2ui-row", "row"); event.dataTransfer.effectAllowed = "move";
            }} onDragEnd={() => { drag.current = -1; }}>
              {typeof child === "string" ? buildChild(child) : child && buildChild(child.id, child.basePath)}
              {path && groups.length > 1 && <select className="ui-input" aria-label={`Группа карточки ${index + 1}`} value={id} onChange={event => move(index, event.currentTarget.value)}>
                {!id && <option value="" disabled>Переместить в группу</option>}
                {groups.map(group => <option key={str(group.id)} value={str(group.id)}>{str(group.label)}</option>)}
              </select>}
            </article>;
          }) : <p>Нет карточек</p>}
        </section>;
      })}
    </div>
  </div>;
});

const EditableDataGrid = createComponentImplementation({
  name: "EditableDataGrid", schema: z.object({ rows: value, columns: value, addAction: C.Action.optional(), removeAction: C.Action.optional() }),
}, ({ props, context }) => {
  const path = listPath(context, "rows");
  const { all, visible } = boundRecords(props.rows);
  const cols = records(props.columns).filter(column => field(column.key)).slice(0, 24);
  const remove = context.componentModel.properties.removeAction;
  const quantity = cols.find(c => c.factor === "quantity" && c.format === "number");
  const valueColumn = cols.find(c => c.factor === "value" && c.format === "number");
  const calc = quantity && valueColumn;
  const amounts = calc ? visible.map(({record}) => {
    const product = finite(record[str(quantity?.key)]) * finite(record[str(valueColumn?.key)]);
    return Math.round(Number(product.toPrecision(15)) * 100);
  }) : [];
  const total = amounts.reduce((a,b) => a + b, 0);
  const format = (cents: number) => !Number.isSafeInteger(cents) ? "Вне диапазона" : (cents / 100).toLocaleString("ru-RU", {maximumFractionDigits: 2}) + " " + str(calc?.resultUnit);
  const remaining = typeof calc?.limit === "number" ? Math.round(calc.limit * 100) - total : null;
  const intervalKey = (role: string) => str(cols.find(c => c.intervalRole === role)?.key);
  const resource = intervalKey("resource"), start = intervalKey("start"), end = intervalKey("end");
  const issues = new Map<number, string>();
  if (resource && start && end) {
    const times = visible.map(({ record, index }) => ({
      index, name: str(record[resource]).trim().toLowerCase(), from: str(record[start]), to: str(record[end])
    }));
    const clock = /^([01]\d|2[0-3]):[0-5]\d$/;
    const valid = times.filter(t => {
      if (!t.name && !t.from && !t.to) return false;
      if (t.name && clock.test(t.from) && clock.test(t.to) && t.from < t.to) return true;
      issues.set(t.index, "Укажите ресурс и время начала и конца в пределах дня");
      return false;
    });
    for (const a of valid) {
      const hits = valid.filter(b => a.index !== b.index && a.name === b.name && a.from < b.to && b.from < a.to);
      if (hits.length) issues.set(a.index, "Пересечение со строкой " + hits.map(b => b.index + 1).join(", "));
    }
  }
  function edit(index: number, key: string, value: string | number | boolean | null) {
    const row = all[index];
    if (isRecord(row)) props.setRows(all.map((item, i) => i === index ? { ...row, [key]: value } : item));
  }
  function removeRow(index: number) {
    if (!path || !remove || typeof remove !== "object" || !("functionCall" in remove)) return;
    // The local action is resolved in the same row scope as the rendered cells.
    context.dataContext.nested(`${path}/${index}`, index).resolveAction(remove as Record<string, unknown>, { userActivation: true });
  }
  const canRemove = !!path && !!remove && typeof remove === "object" && "functionCall" in remove;
  return <section className="ui-panel ui-datagrid">
    {calc && <div className="ui-actions" role="status">
      <strong>Итого {format(total)}</strong>
      {remaining !== null && <span>Лимит {format(Math.round(finite(calc.limit) * 100))}</span>}
      {remaining !== null && <span>{remaining < 0 ? "Превышение" : "Остаток"} {format(Math.abs(remaining))}</span>}
    </div>}
    {resource && start && end && <div role="status">{issues.size ? Array.from(issues, ([i, message]) =>
      <div key={i}>Строка {i + 1} · {message}</div>) : "Пересечений нет"}</div>}
    {props.addAction && <div className="ui-actions"><button className="ui-button" type="button" onClick={() => void props.addAction?.()}>Добавить строку</button></div>}
    <div className="table-scroll"><table className="generated-table" role="table"><thead role="rowgroup"><tr role="row">{cols.map(col => <th role="columnheader" scope="col" key={str(col.key)}>{str(col.label)}</th>)}{calc && <th role="columnheader" scope="col">Сумма</th>}{canRemove && <th role="columnheader" scope="col">Действия</th>}</tr></thead>
      <tbody role="rowgroup">{visible.map(({ record: entry, index: i }, rowIndex) => <tr role="row" key={str(entry.id) || i}>{cols.map(col => {
        const key = str(col.key);
        const current = entry[key];
        const label = `${str(col.label)}, строка ${i + 1}`;
        return <td role="cell" key={key}><span className="mobile-cell-label" aria-hidden="true">{str(col.label)}</span><div className="mobile-cell-value">{path && col.editable && key !== "id"
          ? col.format === "boolean"
            ? <input type="checkbox" aria-label={label} checked={!!current} onChange={event => edit(i, key, event.currentTarget.checked)} />
            : <input className="ui-input" aria-label={label} type={col.format === "number" ? "number" : col.format === "date" ? "date" : "text"}
                step={col.format === "number" ? "any" : undefined} value={str(current)} onChange={event => {
                  const input = event.currentTarget;
                  if (col.format !== "number") edit(i, key, input.value);
                  else if (!input.value) edit(i, key, null);
                  else if (Number.isFinite(input.valueAsNumber)) edit(i, key, input.valueAsNumber);
                }} />
          : typeof current === "boolean" ? current ? "Да" : "Нет" : str(current)}</div></td>;
      })}{calc && <td role="cell"><span className="mobile-cell-label" aria-hidden="true">Сумма</span>{format(amounts[rowIndex])}</td>}{canRemove && <td role="cell" className="mobile-cell-action"><button className="ui-button" type="button" onClick={() => removeRow(i)}>Удалить</button></td>}</tr>)}</tbody>
    </table>{!visible.length && <p className="table-empty">Нет данных</p>}</div>
  </section>;
});

const CodeBlock = createComponentImplementation({
  name: "CodeBlock", schema: z.object({ source: z.string().max(16000), selectedId: text.optional(), state: text }),
}, ({ props, context }) => listPath(context, "state") === "/user/app"
  ? <Program selectedId={props.selectedId} source={props.source} state={props.state} save={props.setState} /> : null);

export const widgetComponents = [CodeBlock, Calendar, ProgressBar, Stepper, Flashcard, Timer, SortableList, Kanban, EditableDataGrid];
