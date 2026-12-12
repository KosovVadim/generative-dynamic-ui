import examples from "./demo/examples.json";
import collection from "./demo/collection.json";
import budget from "./demo/budget.json";
import flights from "./demo/flights.json";
import sequence from "./demo/sequence.json";
import organizer from "./demo/organizer.json";
import controls from "./demo/controls.json";
import planning from "./demo/planning.json";
import practice from "./demo/practice.json";
import { apply, type Canvas, type Message } from "./protocol";

export const demoCatalogId = budget[0].createSurface.catalogId;
export function getSample(query: string): Canvas | null {
  const fixture = /календар|канбан|таймлайн|поездк.*карт/i.test(query) ? planning
    : /таймер|флеш.?карт|прогресс/i.test(query) ? practice
    : /форма|слайдер|переключател|селект/i.test(query) ? controls
    : /перел[её]т|билет|рейс/i.test(query) ? flights
    : /тренаж|логарифм|егэ/i.test(query) ? sequence
      : /задач|организатор/i.test(query) ? organizer : budget;
  return (fixture as Message[]).reduce<Canvas | null>(apply, null);
}

const samples: Record<string, { title: string; messages: Message[] }> = {
  collection: { title: "Из Праги в Вену", messages: collection as Message[] },
  ...examples as unknown as Record<string, { title: string; messages: Message[] }>,
};

export function getExample(id: string | null) {
  if (!id || !Object.hasOwn(samples, id)) return null;
  const { title, messages } = samples[id];
  return { id, title, canvas: messages.reduce<Canvas | null>(apply, null) };
}
