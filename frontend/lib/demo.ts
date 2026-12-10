import budget from "./demo/budget.json";
import flights from "./demo/flights.json";
import sequence from "./demo/sequence.json";
import organizer from "./demo/organizer.json";
import { apply, type Canvas, type Message } from "./protocol";

export const demoCatalogId = budget[0].createSurface.catalogId;
export function getSample(query: string): Canvas | null {
  const fixture = /перел[её]т|билет|рейс/i.test(query) ? flights
    : /тренаж|логарифм|егэ/i.test(query) ? sequence
      : /задач|организатор/i.test(query) ? organizer : budget;
  return (fixture as Message[]).reduce<Canvas | null>(apply, null);
}
