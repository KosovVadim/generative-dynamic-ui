// Reusable grouped records. Only active slots participate in numbering and totals.
import { z } from "zod";

const id = z.string().min(1).max(128);
const price = z.number().finite().min(0).max(999999);
const slot = z.object({ id, title: z.string(), itemIds: z.array(id).max(200) }).passthrough();
const group = z
  .object({
    id,
    label: z.string(),
    length: z.number().int().positive(),
    rate: price.optional(),
    slots: z.array(slot).max(60).default([]),
    minimum: z.number().int().positive().optional(),
    maximum: z.number().int().positive().max(9999).optional(),
    intro: z.string().optional(),
    description: z.string().optional(),
    shortDescription: z.string().optional(),
  })
  .passthrough()
  .refine((g) => g.length >= (g.minimum ?? 1) && g.length <= (g.slots.length || g.maximum || 0));
const fee = z
  .object({ label: z.string(), rate: price, basis: z.enum(["unit", "fixed"]), detail: z.string().optional() })
  .passthrough();
export const collection = z
  .object({
    groups: z.array(group).min(1).max(30),
    tail: z.string().optional(),
    reorderGroups: z.boolean().optional(),
    fees: z.array(fee).max(20).optional(),
  })
  .passthrough()
  .refine((c) => {
    const groups = c.groups.map((g) => g.id);
    const slots = c.groups.flatMap((g) => g.slots.map((s) => s.id));
    const ids = c.groups.flatMap((g) => g.slots.flatMap((s) => s.itemIds));
    return (
      [groups, slots, ids].every((a) => new Set(a).size === a.length) &&
      c.groups.every((g) => g.slots.slice(g.length).every((s) => !s.itemIds.length))
    );
  });
export const options = z
  .array(
    z.object({
      id,
      group: id,
      title: z.string(),
      description: z.string().optional(),
      category: z.string().optional(),
      mediaId: id.optional(),
      detail: z.string().optional(),
      price: price.optional(),
    }),
  )
  .max(200)
  .refine((a) => new Set(a.map((i) => i.id)).size === a.length);
export type Collection = z.infer<typeof collection>;
export type Options = z.infer<typeof options>;
export type Group = Collection["groups"][number];

export function activeRows(c: Collection) {
  return c.groups.flatMap((group) =>
    group.slots.slice(0, group.length).map((slot, index) => ({ group, slot, index })),
  );
}

export function resizeGroup(g: Group, delta: 1 | -1) {
  const next = g.length + delta;
  if (next < (g.minimum ?? 1) || next > (g.slots.length || g.maximum || 0)) return;
  if (delta < 0 && g.slots.length) {
    g.slots[next - 1].itemIds.push(...g.slots[next].itemIds);
    g.slots[next].itemIds = [];
  }
  g.length = next;
}

export function toggleItem(c: Collection, item: Options[number]) {
  const group = c.groups.find((g) => g.id === item.group);
  if (!group?.slots.length) return;
  const slots = group.slots.slice(0, group.length);
  const current = slots.find((s) => s.itemIds.includes(item.id));
  if (current) current.itemIds = current.itemIds.filter((id) => id !== item.id);
  else slots.reduce((a, b) => (a.itemIds.length <= b.itemIds.length ? a : b)).itemIds.push(item.id);
}

export function summary(c: Collection, items: Options) {
  const rows = activeRows(c);
  const count = c.groups.reduce((n, g) => n + g.length, 0);
  const units = count + Number(c.tail !== undefined);
  const selected = new Set(rows.flatMap((r) => r.slot.itemIds));
  const extras = items.reduce((sum, item) => sum + (selected.has(item.id) ? (item.price ?? 0) : 0), 0);
  const amounts = [
    ...c.groups.map((g) => g.length * (g.rate ?? 0)),
    ...(c.fees ?? []).map((f) => f.rate * (f.basis === "unit" ? units : 1)),
    extras,
  ].map((x) => Math.round(x * 100) / 100);
  return { units, count, amounts, total: amounts.reduce((x, y) => x + y, 0) };
}

const plural = new Intl.PluralRules("ru");
export function quantity(value: number, forms: string) {
  const [one, few = one, many = few] = forms.split("|");
  const rule = plural.select(value);
  return value + " " + (rule === "one" ? one : rule === "few" ? few : many);
}
export function money(value: number, currency: string) {
  return value.toLocaleString("ru-RU", { maximumFractionDigits: 2 }) + " " + currency;
}
