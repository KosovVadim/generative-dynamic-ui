"use client";

import { createComponentImplementation } from "@a2ui/react";
import { Catalog, createFunctionImplementation, type DataContext } from "@a2ui/web_core";
import { basicCatalog } from "@a2ui/web_core/catalogs/basic/v1";
import { CommonSchemas as C } from "@a2ui/web_core/v1_0";
import { z } from "zod";
import dynamic from "next/dynamic";
import { useId, useState } from "react";
import { Bar, BarChart, CartesianGrid, Cell, Line, LineChart, Pie, PieChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { CatalogSpec, Model } from "./protocol";
import { keys } from "./protocol";
import { bindingPath, fieldComponents } from "./a2ui-fields";
import { composition } from "./composition";
import { collection, options, money, quantity, summary } from "./collection";
import { widgetComponents } from "./a2ui-widgets";

const MapView = dynamic(() => import("./map"), { ssr: false });
const text = C.DynamicString;
const number = C.DynamicNumber;
const flag = C.DynamicBoolean;
const data = C.DynamicValue;
const rows = (value: unknown): Model[] => Array.isArray(value)
  ? value.filter((row): row is Model => !!row && typeof row === "object" && !Array.isArray(row))
  : [];
const str = (value: unknown) => ["string", "number", "boolean"].includes(typeof value) ? String(value) : "";
const safeField = (field: unknown) => typeof field === "string" && !["__proto__", "constructor", "prototype"].includes(field) ? field : "";
const displayNumber = (value: unknown) => typeof value === "number" && Number.isFinite(value) ? value : 0;

const Grid = createComponentImplementation({
  name: "Grid", schema: z.object({ children: C.ChildList, columns: z.number().optional(), minColumnWidth: z.number().optional(), gap: z.enum(["compact", "normal", "wide"]).optional() }),
}, ({ props, buildChild }) => (
  <div className="generated-grid" style={{
    gridTemplateColumns: props.columns
      ? `repeat(${Math.min(12, Math.max(1, props.columns))}, minmax(0, 1fr))`
      : `repeat(auto-fit, minmax(min(100%, ${Math.max(80, Math.min(640, props.minColumnWidth ?? 240))}px), 1fr))`,
    gap: props.gap === "wide" ? 22 : props.gap === "compact" ? 8 : 14,
  }}>{props.children.map(child => typeof child === "string" ? buildChild(child) : buildChild(child.id, child.basePath))}</div>
));

const Conditional = createComponentImplementation({
  name: "Conditional", schema: z.object({ condition: flag, whenTrue: C.ComponentId, whenFalse: C.ComponentId.optional() }),
}, ({ props, buildChild }) => {
  const child = props.condition ? props.whenTrue : props.whenFalse;
  return child ? <>{buildChild(child)}</> : null;
});

const Metric = createComponentImplementation({
  name: "Metric", schema: z.object({ label: text, value: text, detail: text.optional(), tone: z.string().optional() }),
}, ({ props }) => <section className="generated-metric"><span>{props.label}</span><strong>{props.value}</strong>{props.detail && <small>{props.detail}</small>}</section>);

const Badge = createComponentImplementation({
  name: "Badge", schema: z.object({ label: text, tone: z.string().optional() }),
}, ({ props }) => <span className="generated-badge" data-tone={props.tone}>{props.label}</span>);

const NumberInput = createComponentImplementation({
  name: "NumberInput", schema: z.object({ label: text, value: number, min: number.optional(), max: number.optional(), step: number.optional(), "@checks": C.Checkable.shape["@checks"] }),
}, function NumberInputView({ props, context, accessibilityRef, validationErrorsRef }) {
  const inputId = useId();
  const [dirty, setDirty] = useState(false);
  const readOnly = !bindingPath(context.componentModel.properties, "value");
  const invalid = dirty && props.isValid === false;
  const value = props.value;
  const step = (props.step ?? 0) > 0 ? props.step! : 1;
  const increment = (direction: number) => {
    const next = value == null ? direction > 0 ? props.min ?? step : props.max ?? -step : value + direction * step;
    if (Number.isFinite(next)) props.setValue(Math.min(props.max ?? Infinity, Math.max(props.min ?? -Infinity, Number(next.toPrecision(15)))));
  };
  return <div className="generated-field" data-invalid={invalid}>
    <label className="ui-field-label" htmlFor={inputId}>{props.label}</label>
      <div className="ui-number-control">
        <button type="button" aria-label={`Уменьшить: ${props.label}`} disabled={readOnly || (value != null && props.min != null && value <= props.min)} onClick={() => increment(-1)}>−</button>
        <input id={inputId} ref={accessibilityRef} type="number" value={value ?? ""} min={props.min} max={props.max}
          readOnly={readOnly} aria-invalid={invalid || undefined} step={props.step ?? "any"} onBlur={() => setDirty(true)}
          onChange={event => {
            const input = event.currentTarget;
            if (input.validity.valid) props.setValue(input.value === "" ? null : input.valueAsNumber);
          }} />
        <button type="button" aria-label={`Увеличить: ${props.label}`} disabled={readOnly || (value != null && props.max != null && value >= props.max)} onClick={() => increment(1)}>+</button>
      </div>
    {invalid && !!props.validationErrors?.length && <small ref={validationErrorsRef}>{props.validationErrors.join(". ")}</small>}
  </div>;
});

const Select = createComponentImplementation({
  name: "Select", schema: z.object({ label: text, value: text, options: z.union([z.array(z.object({ id: z.string(), label: text })), data]), placeholder: text.optional(), "@checks": C.Checkable.shape["@checks"] }),
}, function SelectView({ props, context, accessibilityRef, validationErrorsRef }) {
  const [dirty, setDirty] = useState(false);
  const invalid = dirty && props.isValid === false;
  return <label className="generated-field ui-select" data-invalid={invalid}>
    <span>{props.label}</span>
    <select ref={accessibilityRef} value={props.value ?? ""} data-placeholder={!props.value}
      disabled={!bindingPath(context.componentModel.properties, "value")} aria-invalid={invalid || undefined}
      onBlur={() => setDirty(true)} onChange={event => props.setValue(event.currentTarget.value)}>
      <option value="">{props.placeholder || "Выберите вариант"}</option>
      {rows(props.options).map(option => <option key={str(option.id)} value={str(option.id)}>{str(option.label)}</option>)}
    </select>
    {invalid && !!props.validationErrors?.length && <small ref={validationErrorsRef}>{props.validationErrors.join(". ")}</small>}
  </label>;
});

const Table = createComponentImplementation({
  name: "Table", schema: z.object({ rows: data, columns: data, selectedId: text.optional(), sortable: z.boolean().optional(), emptyText: text.optional() }),
}, function TableView({ props }) {
  // Native table semantics keep navigation and text selection available.
  const [sort, setSort] = useState<{ key: string; direction: number }>();
  const columns = rows(props.columns).slice(0, 24);
  const items = rows(props.rows).slice(0, 200);
  if (sort) {
    items.sort((a, b) => {
      const first = a[sort.key], second = b[sort.key];
      return sort.direction * (typeof first === "number" && typeof second === "number"
        ? first - second : str(first).localeCompare(str(second), "ru", { numeric: true }));
    });
  }
  return <div className="table-scroll"><table className="generated-table" data-sortable={!!props.sortable} role="table"><thead role="rowgroup"><tr role="row">{columns.map(column => {
    const key = safeField(column.key);
    return <th role="columnheader" key={key} scope="col" aria-sort={sort?.key === key ? sort.direction > 0 ? "ascending" : "descending" : undefined}>
      {props.sortable ? <button onClick={() => setSort({ key, direction: sort?.key === key ? -sort.direction : 1 })}>{str(column.label)}</button> : str(column.label)}
    </th>;
  })}</tr></thead><tbody role="rowgroup">{items.map((item, index) => <tr role="row" key={str(item.id) || index} data-selected={item.id === props.selectedId}>{columns.map((column, i) => <td role="cell" key={str(column.key)}><span className="mobile-cell-label" aria-hidden="true">{str(column.label)}</span><div className="mobile-cell-value">
    {i === 0 && props.setSelectedId ? <button onClick={() => props.setSelectedId?.(str(item.id))}>{str(item[safeField(column.key)])}</button> : str(item[safeField(column.key)])}
  </div></td>)}</tr>)}</tbody></table>{!items.length && <p className="table-empty">{props.emptyText || "Нет данных"}</p>}</div>;
});

const Timeline = createComponentImplementation({
  name: "Timeline", schema: z.object({ children: C.ChildList, orientation: z.string().optional() }),
}, ({ props, buildChild }) => <ol className="generated-timeline" data-orientation={props.orientation}>{props.children.map((child, i) => <li key={typeof child === "string" ? child : i}>{typeof child === "string" ? buildChild(child) : buildChild(child.id, child.basePath)}</li>)}</ol>);

const palette = ["#5d677a", "#a9b5c5", "#d4d9e1", "#b8c5b4", "#d9d3be", "#8e879e"];
const chartSchema = z.object({ series: data, xLabel: text.optional(), yLabel: text.optional(), legend: flag.optional(), selectedCategory: text.optional() });
function Chart({ series, line, xLabel, yLabel, legend, select }: { series?: unknown; line: boolean; xLabel?: string; yLabel?: string; legend?: boolean; select?: (category: string) => void }) {
  const sets = rows(series).slice(0, 12);
  const points = new Map<string, Model>();
  sets.forEach((set, index) => rows(set.points).slice(0, 200).forEach(point => {
    const name = str(point.category);
    const row = points.get(name) ?? { category: name };
    row[`series${index}`] = displayNumber(point.value);
    points.set(name, row);
  }));
  const items = [...points.values()];
  const formatTick = new Intl.NumberFormat("ru-RU", { notation: "compact", maximumFractionDigits: 1 });
  const axes = <>
    <CartesianGrid vertical={false} stroke="var(--a2ui-line)" />
    <XAxis dataKey="category" axisLine={false} tickLine={false} tick={{ fontSize: 12 }} tickMargin={8} minTickGap={12} />
    <YAxis width="auto" axisLine={false} tickLine={false} tick={{ fontSize: 12 }} tickMargin={8} tickFormatter={value => formatTick.format(value)} />
    <Tooltip />
  </>;
  const choose = (event: { activeLabel?: unknown }) => { if (typeof event.activeLabel === "string") select?.(event.activeLabel); };
  return <div className="generated-chart"><ResponsiveContainer width="100%" height={200}>
    {line ? <LineChart data={items} onClick={choose}>{axes}{sets.map((set, i) => <Line key={i} name={str(set.label || set.id)} dataKey={`series${i}`} stroke={palette[i % palette.length]} strokeWidth={2} dot={{ r: 3 }} />)}</LineChart>
      : <BarChart data={items} onClick={choose}>{axes}{sets.map((set, i) => <Bar key={i} name={str(set.label || set.id)} dataKey={`series${i}`} fill={palette[i % palette.length]} radius={[5, 5, 0, 0]} />)}</BarChart>}
  </ResponsiveContainer>
  {(xLabel || yLabel) && <div className="chart-caption">{[xLabel, yLabel].filter(Boolean).join(" · ")}</div>}
  {legend && <div className="chart-legend">{sets.map((set, i) => <span key={i}><i style={{ background: palette[i % palette.length] }} />{str(set.label || set.id)}</span>)}</div>}</div>;
}
const Bars = createComponentImplementation({ name: "BarChart", schema: chartSchema }, ({ props }) => <Chart {...props} select={props.setSelectedCategory} line={false} />);
const Lines = createComponentImplementation({ name: "LineChart", schema: chartSchema }, ({ props }) => <Chart {...props} select={props.setSelectedCategory} line />);
const PieView = createComponentImplementation({
  name: "PieChart", schema: z.object({ slices: data, legend: flag.optional(), selectedId: text.optional() }),
}, ({ props }) => {
  const slices = rows(props.slices).slice(0, 30).map(row => ({ id: str(row.id), label: str(row.label), value: Math.max(0, displayNumber(row.value)) }));
  const total = slices.reduce((sum, slice) => sum + slice.value, 0);
  return <div className="generated-chart generated-pie" data-legend={!!props.legend}><ResponsiveContainer width="100%" height={176}><PieChart><Tooltip /><Pie data={slices} nameKey="label" dataKey="value" innerRadius="57%" outerRadius="83%" onClick={slice => props.setSelectedId?.(slice?.payload.id)}>
    {slices.map((slice, index) => <Cell key={slice.id} fill={palette[index % palette.length]} />)}
  </Pie></PieChart></ResponsiveContainer>{props.legend && <div className="chart-legend">{slices.map((slice, i) => <span key={slice.id}><i style={{ background: palette[i % palette.length] }} />{slice.label}{total > 0 && ` · ${Math.round(slice.value / total * 100)}%`}</span>)}</div>}</div>;
});
const Routes = createComponentImplementation({
  name: "Map", schema: z.object({ markers: data, routes: data.optional(), center: data.optional(), zoom: number.optional(), selectedId: text.optional() }),
}, ({ props }) => <MapView markers={rows(props.markers)} routes={rows(props.routes)} center={props.center} zoom={props.zoom} selected={props.selectedId} select={props.setSelectedId} />);

const components = new Map<string, typeof Grid>([Grid, Conditional, Metric, Badge, NumberInput, Select, Table, Timeline, Bars, Lines, PieView, Routes, ...fieldComponents, ...widgetComponents, ...composition]
  .map(component => [component.name, component as unknown as typeof Grid]));
const baseNames = ["Column", "Row", "Tabs", "Text", "List"];
const baseFunctions = ["formatCurrency", "formatNumber", "and", "or", "not", "required", "numeric"];
const initial = new WeakMap<object, Model>();
export function rememberInitial(model: object, state: Model) {
  initial.set(model, structuredClone(state));
}

const readPath = (state: Model, path: string): unknown => keys(path).reduce<unknown>((current, key) => {
  if (!current || typeof current !== "object" || !Object.hasOwn(current, key)) return undefined;
  return (current as Model)[key];
}, state);
function targetPath(target: string) {
  return /^\/user\/.+/.test(target) && keys(target).length <= 16;
}
const items = z.array(z.record(z.unknown())).max(200);
function writable(context: DataContext, target: string, value: unknown) {
  if (targetPath(target)) context.dataModel.set(target, value, true);
}

function local<T extends z.ZodRawShape, R extends "string" | "number" | "boolean" | "array" | "object" | "any" | "void">(
  name: string, returnType: R, shape: T, run: Parameters<typeof createFunctionImplementation<z.ZodObject<T>, R>>[1],
  wireShape: z.ZodRawShape = shape,
) {
  return createFunctionImplementation({
    name, returnType, schema: z.object(Object.fromEntries(
      Object.entries(wireShape).map(([key, field]) => [key, z.union([field, C.DataBinding, C.FunctionCall])]),
    )), allowedCallers: "rendererOnly", requiresUserActivation: returnType === "void",
  }, (args, context, signal) => run(z.object(shape).parse(args), context, signal));
}
const itemScalar = z.union([z.string().max(4096), z.number(), z.boolean(), z.null()]);
// The SDK resolves bindings inside a record before invoking the local action.
const itemExpression = z.record(z.union([itemScalar, C.DataBinding, C.FunctionCall]));
// SDK validators such as required return { valid, ... }, not a boolean.
const condition = z.union([z.boolean(), z.object({ valid: z.boolean() })])
  .transform(value => typeof value === "boolean" ? value : value.valid);
const functions = [
  local("collectionLabel","string",{
    collection:z.unknown(), items:z.unknown().optional(), compact:z.string().optional(), kind:z.enum(["units","count","group","total","next","hint"]),
    unit:z.string(), group:z.string().optional(), prefix:z.string().optional(), suffix:z.string().optional(),
  },a=>{
    const c=collection.safeParse(a.collection), list=options.safeParse(a.items??[]);
    if(!c.success||!list.success)return "—";
    if(a.kind==="hint")return c.data.groups.some(g=>g.length===1)?a.compact??a.unit:a.unit;
    const totals=summary(c.data,list.data);
    const g=c.data.groups.find(g=>g.id===a.group);
    if((a.kind==="group"||a.kind==="next")&&!g)return "—";
    const end = c.data.groups.slice(0,c.data.groups.indexOf(g!)+1).reduce((n,entry)=>n+entry.length,0);
    const value=a.kind==="total"?money(totals.total,a.unit):
      quantity(a.kind==="group"?g!.length:a.kind==="next"?end+1:totals[a.kind],a.unit);
    return (a.prefix??"")+value+(a.suffix??"");
  }),
  local("sumBy", "number", { items, field: z.string() }, a => a.items.reduce((sum, row) => sum + displayNumber(row[safeField(a.field)]), 0)),
  local("countItems", "number", { items: z.array(z.unknown()).max(200) }, a => a.items.length),
  local("filterRows", "array", { items, field: z.string(), op: z.enum(["equals", "contains"]), value: z.unknown() }, a => a.items.filter(row => a.op === "equals" ? row[safeField(a.field)] === a.value : str(row[safeField(a.field)]).toLowerCase().includes(str(a.value).toLowerCase()))),
  local("sortRows", "array", { items, field: z.string(), order: z.enum(["asc", "desc"]) }, a => [...a.items].sort((first, second) => {
    const x = first[safeField(a.field)], y = second[safeField(a.field)];
    return (a.order === "asc" ? 1 : -1) * (typeof x === "number" && typeof y === "number" ? x - y : str(x).localeCompare(str(y), "ru", { numeric: true }));
  })),
  local("chooseText", "string", { condition, whenTrue: z.string(), whenFalse: z.string() }, a => a.condition ? a.whenTrue : a.whenFalse),
  local("equals", "boolean", { left: z.unknown(), right: z.unknown() }, a => a.left === a.right),
  local("arithmetic", "number", { op: z.enum(["add", "subtract", "multiply", "divide", "min", "max"]), left: z.number(), right: z.number() }, a => {
    const l = displayNumber(a.left), r = displayNumber(a.right);
    if (a.op === "add") return l + r;
    if (a.op === "subtract") return l - r;
    if (a.op === "multiply") return l * r;
    if (a.op === "divide") return r === 0 ? 0 : l / r;
    if (a.op === "min") return Math.min(l, r);
    return Math.max(l, r);
  }),
  local("openUrl", "void", { url: z.string().max(2048) }, a => {
    try {
      const target = new URL(a.url);
      if (["https:", "http:"].includes(target.protocol) && !target.username && !target.password) {
        window.open(target.href, "_blank", "noopener,noreferrer");
      }
    } catch { /* Ignore invalid URL. */ }
  }),
  local("greaterThan", "boolean", { left: z.number(), right: z.number() }, a => a.left > a.right),
  local("makeItem", "object", { title: z.string().trim().min(1).max(200) }, a => ({ title: a.title })),
  local("numberMatches", "boolean", { answer: z.string(), expected: z.number(), tolerance: z.number().nonnegative() }, a => /^[-+]?(?:\d+(?:[.,]\d+)?|[.,]\d+)$/.test(a.answer.trim()) && Math.abs(Number(a.answer.replace(",", ".")) - a.expected) <= a.tolerance),
  local("itemField", "any", { items, index: z.number().int(), field: z.string(), fallback: z.unknown() }, a => a.items[a.index]?.[safeField(a.field)] ?? a.fallback),
  local("stepIndex", "void", { target: z.string(), items, delta: z.union([z.literal(-1), z.literal(1)]) }, (a, c) => {
    if (targetPath(a.target)) writable(c, a.target, Math.max(0, Math.min(a.items.length - 1, displayNumber(c.dataModel.get(a.target)) + a.delta)));
  }),
  local("setValue", "void", { target: z.string(), value: z.unknown() }, (a, c) => writable(c, a.target, a.value)),
  local("appendItem", "void", { target: z.string(), item: z.record(itemScalar) }, (a, c) => {
    if (!targetPath(a.target)) return;
    const existing = rows(c.dataModel.get(a.target));
    if (existing.length < 200) writable(c, a.target, [...existing, { ...a.item, id: crypto.randomUUID() }]);
  }, { target: z.string(), item: itemExpression }),
  local("removeItem", "void", { target: z.string(), id: z.string() }, (a, c) => {
    if (targetPath(a.target)) writable(c, a.target, rows(c.dataModel.get(a.target)).filter(item => item.id !== a.id));
  }),
  local("updateItem", "void", { target: z.string(), id: z.string(), field: z.string(), value: z.union([z.string().max(4096), z.number(), z.boolean(), z.null()]) }, (a, c) => {
    const field = safeField(a.field);
    if (targetPath(a.target) && field && field !== "id") writable(c, a.target, rows(c.dataModel.get(a.target)).map(item => item.id === a.id ? { ...item, [field]: a.value } : item));
  }),
  local("resetValue", "void", { target: z.string() }, (a, c) => {
    const snapshot = initial.get(c.dataModel);
    if (snapshot && targetPath(a.target)) writable(c, a.target, readPath(snapshot, a.target));
  }),
  local("applyAssignments", "void", { steps: z.array(z.object({ target: z.string(), value: z.unknown(), when: condition.optional() })).max(8) }, (a, c) => {
    if (a.steps.some(step => !targetPath(step.target))) return;
    const user = structuredClone(c.dataModel.get("/user") ?? {}) as Model;
    for (const step of a.steps.filter(step => step.when !== false)) {
      let cursor = user;
      const path = keys(step.target).slice(1);
      for (const key of path.slice(0, -1)) {
        if (!Object.hasOwn(cursor, key)) cursor[key] = {};
        if (!cursor[key] || typeof cursor[key] !== "object") return;
        cursor = cursor[key] as Model;
      }
      cursor[path.at(-1)!] = step.value;
    }
    c.dataModel.set("/user", user, true);
  }),
];

export function createCatalog(spec: CatalogSpec) {
  const allowedComponents = [...baseNames.map(name => basicCatalog.components.get(name)!), ...components.values()];
  return new Catalog(
    spec.catalogId, "1.0",
    allowedComponents.filter(component => Object.hasOwn(spec.components, component.name)),
    [...baseFunctions.map(name => basicCatalog.functions.get(name)!), ...functions].filter(func => Object.hasOwn(spec.functions, func.name)),
  );
}

export function demoCatalog(catalogId: string): CatalogSpec {
  return {
    catalogId,
    components: Object.fromEntries([...baseNames, ...components.keys()].map(name => [name, true])),
    functions: Object.fromEntries([...baseFunctions, ...functions.map(func => func.name)].map(name => [name, true])),
  };
}
