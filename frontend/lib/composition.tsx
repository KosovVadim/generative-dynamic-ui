"use client";

import { createComponentImplementation } from "@a2ui/react";
import { CommonSchemas as C } from "@a2ui/web_core/v1_0";
import type { ComponentContext } from "@a2ui/web_core";
import { ArrowUpRight } from "lucide-react";
import { StreamText } from "./stream-text";
import { wikiPhoto } from "./wiki-photo";
import { useEffect, useState, type MouseEvent } from "react";
import { z } from "zod";
import assets from "./media.json";
import { bindingPath } from "./a2ui-fields";
import {
  activeRows,
  collection,
  money,
  options,
  quantity,
  resizeGroup,
  summary,
  toggleItem,
  type Collection,
} from "./collection";

const text = C.DynamicString;
const data = C.DynamicValue;
const target = z.string().optional();
const source = (id: string) => (Object.hasOwn(assets, id) ? assets[id as keyof typeof assets] : undefined);

// Targets are component IDs in this surface. A model cannot pass a selector or URL.
function jump(event: MouseEvent, id?: string) {
  if (!id) return;
  const surface = event.currentTarget.closest(".generated-surface");
  const block = Array.from(surface?.querySelectorAll<HTMLElement>("[data-block]") ?? []).find(
    (el) => el.dataset.block === id,
  );
  const scroll = surface?.closest(".canvas-scroll");
  if (block && scroll) {
    const motion =
      !scroll.closest("[data-motion=false]") && !matchMedia("(prefers-reduced-motion: reduce)").matches;
    scroll.scrollTo({
      top: scroll.scrollTop + block.getBoundingClientRect().top - scroll.getBoundingClientRect().top -
        Math.max(24, parseFloat(getComputedStyle(scroll).scrollPaddingTop) || 0),
      behavior: motion ? "smooth" : "instant",
    });
    block.focus({ preventScroll: true });
  }
}

const Layout = createComponentImplementation(
  {
    name: "Layout",
    schema: z.object({
      children: C.ChildList,
      mode: z.enum(["stack", "row", "split", "pair", "grid"]).optional(),
      gap: z.enum(["none", "small", "normal", "large", "section"]).optional(),
      surface: z.enum(["plain", "paper", "tint"]).optional(),
      jumpTo: target,
    }),
  },
  ({ props, context, buildChild }) => (
    <div
      data-block={context.componentModel.id}
      tabIndex={-1}
      className="compose"
      data-mode={props.mode ?? "stack"}
      data-gap={props.gap ?? "normal"}
      data-surface={props.surface}
    >
      {props.children.map((child) =>
        typeof child === "string" ? buildChild(child) : buildChild(child.id, child.basePath),
      )}
      {props.jumpTo && (
        <button
          className="co-round co-jump"
          aria-label="Перейти к разделу"
          onClick={(e) => jump(e, props.jumpTo)}
        >
          →
        </button>
      )}
    </div>
  ),
);

const Typography = createComponentImplementation(
  {
    name: "Typography",
    schema: z.object({
      text,
      variant: z.enum(["display", "heading", "lead", "body", "caption", "pill", "accent"]).optional(),
      detail: text.optional(),
      jumpTo: target,
    }),
  },
  ({ props }) => {
    const Tag = props.jumpTo
      ? "button"
      : props.variant === "display"
        ? "h1"
        : props.variant === "heading"
          ? "h2"
          : "p";
    return (
      <Tag
        className="co-type"
        data-variant={props.variant}
        onClick={props.jumpTo ? (e) => jump(e, props.jumpTo) : undefined}
      >
        <StreamText text={props.text} />
        {props.detail && <> · {props.detail}</>}
        {props.jumpTo && " ↓"}
      </Tag>
    );
  },
);

function Photo({ asset, alt = "" }: { asset: string; alt?: string }) {
  const [failed, setFailed] = useState("");
  const [remote, setRemote] = useState<{ asset: string; url: string }>();
  useEffect(() => {
    if (!asset.startsWith("wiki|")) return;
    const controller = new AbortController();
    wikiPhoto(asset, controller.signal).then(url => {
      if (url && !controller.signal.aborted) setRemote({ asset, url });
    }).catch(() => undefined);
    return () => controller.abort();
  }, [asset]);
  const url = source(asset) ?? (remote?.asset === asset ? remote.url : undefined);
  return url && failed !== url ? (
    <img referrerPolicy="no-referrer" src={url} alt={alt} onError={() => setFailed(url)} />
  ) : (
    asset.startsWith("wiki|") ? null : <span className="co-placeholder">{alt}</span>
  );
}

const MediaTile = createComponentImplementation(
  {
    name: "MediaTile",
    schema: z.object({
      asset: text,
      title: text,
      subtitle: text.optional(),
      detail: text.optional(),
      selectedId: text.optional(),
      value: z.string().optional(),
      jumpTo: target,
    }),
  },
  ({ props }) => {
    const Tag = props.jumpTo || props.value ? "button" : "div";
    return (
      <Tag
        className="co-tile"
        onClick={(e) => {
          if (props.value && props.selectedId !== undefined) props.setSelectedId(props.value);
          jump(e, props.jumpTo);
        }}
      >
        <Photo asset={props.asset} />
        <span>
          <strong>{props.title}</strong>
          {props.subtitle}
          {props.detail && <> · {props.detail}</>}
          {props.jumpTo && <ArrowUpRight size={16} aria-hidden="true" />}
        </span>
      </Tag>
    );
  },
);

const pins = z
  .array(
    z.object({
      id: z.string(),
      label: z.string(),
      x: z.number().min(0).max(100),
      y: z.number().min(0).max(100),
    }),
  )
  .max(40);
const Pinboard = createComponentImplementation(
  {
    name: "Pinboard",
    schema: z.object({ asset: text, description: text, pins: data, selectedId: text, jumpTo: target }),
  },
  ({ props }) => {
    const points = pins.safeParse(props.pins);
    return (
      <div className="co-pinboard">
        <Photo asset={props.asset} alt={props.description} />
        {points.success &&
          points.data.map((pin) => (
            <button
              key={pin.id}
              className="co-pin"
              style={{ left: pin.x + "%", top: pin.y + "%" }}
              aria-pressed={props.selectedId === pin.id}
              onClick={(e) => {
                props.setSelectedId(pin.id);
                jump(e, props.jumpTo);
              }}
            >
              {pin.label}
            </button>
          ))}
      </div>
    );
  },
);

// Re-read at the gesture boundary so rapid clicks and nested field edits never overwrite a newer snapshot.
function edit(context: ComponentContext, change: (draft: Collection) => void) {
  const binding = bindingPath(context.componentModel.properties, "collection");
  if (!binding) return;
  const path = context.dataContext.resolvePath(binding);
  if (!path.startsWith("/user/")) return;
  const model = context.dataContext.dataModel;
  const parsed = collection.safeParse(model.get(path));
  if (!parsed.success) return;
  change(parsed.data);
  if (collection.safeParse(parsed.data).success) model.set(path, parsed.data, true);
}
const invalid = <p className="workspace-note">Проверь данные коллекции.</p>;
const GroupSize = createComponentImplementation(
  {
    name: "GroupSize",
    schema: z.object({ collection: data, group: z.string(), unit: z.string(), selectedId: text.optional() }),
  },
  ({ props, context }) => {
    const c = collection.safeParse(props.collection);
    const g = c.success && c.data.groups.find((v) => v.id === props.group);
    if (!g) return invalid;
    return (
      <div className="co-size">
        <b>{g.label}</b>
        <div>
          {([-1, 1] as const).map((d) => (
            <button
              key={d}
              aria-label={(d < 0 ? "Уменьшить: " : "Увеличить: ") + g.label}
              disabled={d < 0 ? g.length <= (g.minimum ?? 1) : g.length >= (g.slots.length || g.maximum || 0)}
              onClick={() => {
                edit(context, (draft) => {
                  const group = draft.groups.find((v) => v.id === g.id);
                  if (group) resizeGroup(group, d);
                });
                if (props.selectedId !== undefined) props.setSelectedId(g.id);
              }}
            >
              {d < 0 ? "−" : "+"}
            </button>
          ))}
          <span>{quantity(g.length, props.unit)}</span>
        </div>
      </div>
    );
  },
);

const linked = { collection: data, items: data };
const ItemGallery = createComponentImplementation(
  {
    name: "ItemGallery",
    schema: z.object({ ...linked, selectedId: text, title: text, unit: z.string(), currency: z.string() }),
  },
  function Gallery({ props, context }) {
    const [filter, setFilter] = useState({ group: props.selectedId, value: "" });
    if (filter.group !== props.selectedId) setFilter({ group: props.selectedId, value: "" });
    const c = collection.safeParse(props.collection),
      list = options.safeParse(props.items);
    if (!c.success || !list.success) return invalid;
    const groups = c.data.groups;
    const current = groups.find((g) => g.id === props.selectedId) ?? groups[0];
    if (c.data.groups.some(g => !g.slots.length)) return invalid;
    const rows = activeRows(c.data);
    const items = list.data.filter((i) => i.group === current.id);
    const categories = ["", ...new Set(items.flatMap((i) => (i.category ? [i.category] : [])))];
    const active = filter.group === current.id ? filter.value : "";
    return (
      <section className="co-gallery">
        <div className="co-line">
          <h2 className="co-type" data-variant="heading">
            {props.title}
          </h2>
          <div className="co-tabs">
            {groups.map((g) => (
              <button
                key={g.id}
                aria-pressed={current.id === g.id}
                onClick={() => {
                  props.setSelectedId(g.id);
                  setFilter({ group: g.id, value: "" });
                }}
              >
                {g.label}
              </button>
            ))}
          </div>
        </div>
        <p>{(current.length === 1 && current.shortDescription) || current.description}</p>
        {categories.length > 1 && (
          <div className="co-filters">
            {categories.map((t) => (
              <button
                key={t}
                aria-pressed={active === t}
                onClick={() => setFilter({ group: current.id, value: t })}
              >
                {t || "Все"}
              </button>
            ))}
          </div>
        )}
        <div className="co-grid">
          {items
            .filter((x) => !active || x.category === active)
            .map((item) => {
              const index = rows.findIndex((r) => r.slot.itemIds.includes(item.id));
              return (
                <article className="co-item" key={item.id}>
                  {item.mediaId && <Photo asset={item.mediaId} alt={item.title} />}
                  <button
                    className="co-round"
                    aria-pressed={index >= 0}
                    aria-label={(index >= 0 ? "Убрать: " : "Добавить: ") + item.title}
                    onClick={() => edit(context, (draft) => toggleItem(draft, item))}
                  >
                    {index >= 0 ? "✓" : "+"}
                  </button>
                  <div>
                    <b>{item.title}</b>
                    <p>{item.description}</p>
                    <small>
                      {[
                        item.detail,
                        item.price === undefined
                          ? ""
                          : item.price
                            ? "≈ " + money(item.price, props.currency)
                            : "Бесплатно",
                        index >= 0 ? props.unit + " " + (index + 1) : "",
                      ]
                        .filter(Boolean)
                        .join(" · ")}
                    </small>
                  </div>
                </article>
              );
            })}
        </div>
      </section>
    );
  },
);

const SlotEditor = createComponentImplementation(
  {
    name: "SlotEditor",
    schema: z.object({ ...linked, unit: z.string() }),
  },
  ({ props, context }) => {
    const c = collection.safeParse(props.collection),
      list = options.safeParse(props.items);
    if (!c.success || !list.success) return invalid;
    if (c.data.groups.some(g => !g.slots.length)) return invalid;
    const rows = activeRows(c.data);
    const reorderGroups = c.data.reorderGroups && c.data.groups.every(g => g.length === 1);
    return (
      <div className="co-sheet">
        {rows.map(({ slot, group, index }, i) => {
          const label = props.unit + " " + (i + 1);
          return (
            <div key={slot.id} className="co-slot">
              <div>
                <b>{label}</b>
                <small>{group.label}</small>
              </div>
              <div>
                {!index && group.intro && <small>{group.intro}</small>}
                <input
                  aria-label={label}
                  maxLength={160}
                  value={slot.title}
                  onChange={(e) =>
                    edit(context, (draft) => {
                      const row = activeRows(draft).find((r) => r.slot.id === slot.id);
                      if (row) row.slot.title = e.target.value;
                    })
                  }
                />
                {slot.itemIds.map((id) => {
                  const item = list.data.find((x) => x.id === id);
                  return (
                    item && (
                      <button
                        className="co-tag"
                        key={id}
                        onClick={() => edit(context, (draft) => toggleItem(draft, item))}
                        aria-label={"Убрать " + item.title}
                      >
                        {item.title} ×
                      </button>
                    )
                  );
                })}
              </div>
              <div>
                {[-1, 1].map((delta) => (
                  <button
                    key={delta}
                    className="co-round"
                    disabled={reorderGroups ? i + delta < 0 || i + delta >= rows.length : index + delta < 0 || index + delta >= group.length}
                    aria-label={label + (delta < 0 ? " раньше" : " позже")}
                    onClick={() =>
                      edit(context, (draft) => {
                        if (reorderGroups) {
                          const pos = draft.groups.findIndex(x => x.id === group.id);
                          const next = pos + delta;
                          if (pos >= 0 && next >= 0 && next < draft.groups.length)
                            [draft.groups[pos], draft.groups[next]] = [draft.groups[next], draft.groups[pos]];
                          return;
                        }
                        const g = draft.groups.find((x) => x.id === group.id);
                        if (!g) return;
                        const pos = g.slots.findIndex((s) => s.id === slot.id),
                          next = pos + delta;
                        if (pos >= 0 && next >= 0 && next < g.length)
                          [g.slots[pos], g.slots[next]] = [g.slots[next], g.slots[pos]];
                      })
                    }
                  >
                    {delta < 0 ? "↑" : "↓"}
                  </button>
                ))}
              </div>
            </div>
          );
        })}
        {c.data.tail !== undefined && (
          <div className="co-slot">
            <div>
              <b>
                {props.unit} {rows.length + 1}
              </b>
              <small>{c.data.groups.at(-1)?.label}</small>
            </div>
            <div>
              <input
                value={c.data.tail}
                aria-label="Последняя строка"
                maxLength={160}
                onChange={(e) =>
                  edit(context, (d) => {
                    d.tail = e.target.value;
                  })
                }
              />
            </div>
          </div>
        )}
      </div>
    );
  },
);

const CostBreakdown = createComponentImplementation(
  {
    name: "CostBreakdown",
    schema: z.object({
      ...linked,
      currency: z.string(),
      unit: z.string(),
      groupUnit: z.string(),
      caption: text,
      averageLabel: text,
      note: text,
      extrasLabel: text,
    }),
  },
  ({ props, context }) => {
    const parsed = collection.safeParse(props.collection),
      list = options.safeParse(props.items);
    if (!parsed.success || !list.success) return invalid;
    const c = parsed.data,
      { total, units, amounts } = summary(c, list.data);
    const lines = [
      ...c.groups.map((g) => ({ label: g.label, rate: g.rate, detail: quantity(g.length, props.groupUnit) })),
      ...(c.fees ?? []).map((f) => ({
        label: f.label,
        rate: f.rate,
        detail: f.basis === "unit" ? quantity(units, props.unit) : f.detail,
      })),
      { label: props.extrasLabel, rate: undefined, detail: "" },
    ];
    const colors = ["#344944", "#728f85", "#a6bcb3", "#ccad84", "#dfd3be"];
    return (
      <section className="co-sheet co-cost">
        <div>
          <small>
            {props.caption} · {quantity(units, props.unit)}
          </small>
          <strong>{money(total, props.currency)}</strong>
          {typeof c.budgetEUR === "number" && (
            <p role="status">{!["€", "EUR", "ЕВРО"].includes(props.currency.toUpperCase())
              ? "Лимит в евро, нужна конвертация"
              : total > c.budgetEUR
                ? "Сверх бюджета " + money(total - c.budgetEUR, "€")
                : "Остаток бюджета " + money(c.budgetEUR - total, "€")}</p>
          )}
          {typeof c.requestedNights === "number" && c.requestedNights !== units - 1 &&
            <p role="status">Ночей в плане — {units - 1}, запрошено — {c.requestedNights}</p>}
          <div className="co-bar" aria-hidden>
            {amounts.map((v, i) => v > 0 && <i key={i} style={{ flex: v, background: colors[i % 5] }} />)}
          </div>
          <b>
            ≈ {money(Math.round(total / units), props.currency)} {props.averageLabel}
          </b>
          <p>{props.note}</p>
        </div>
        <div>
          {lines.map((line, i) => (
            <div className="co-price" key={i}>
              <div>
                <i style={{ background: colors[i % 5] }} />
                {line.label}
                <small>{line.detail}</small>
              </div>
              {line.rate !== undefined && (
                <label>
                  <input
                    type="number"
                    min={0}
                    max={9999}
                    step={1}
                    aria-label={line.label + " · ставка"}
                    defaultValue={line.rate}
                    onBlur={(e) => {
                      e.currentTarget.value = String(line.rate);
                    }}
                    onChange={(e) => {
                      const input = e.currentTarget;
                      if (input.validity.valid && input.value !== "")
                        edit(context, (d) => {
                          const entry = d.groups[i] ?? d.fees?.[i - d.groups.length];
                          if (entry) entry.rate = input.valueAsNumber;
                        });
                    }}
                  />{" "}
                  {props.currency}
                </label>
              )}
              <b>{money(amounts[i], props.currency)}</b>
            </div>
          ))}
        </div>
      </section>
    );
  },
);

export const composition = [
  Layout,
  Typography,
  MediaTile,
  Pinboard,
  GroupSize,
  ItemGallery,
  SlotEditor,
  CostBreakdown,
];
