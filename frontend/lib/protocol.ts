export type Model = Record<string, unknown>;
export type Node = Model & { id: string; component: string };
export type Canvas = {
  version: string;
  surfaceId: string;
  catalogId: string;
  components: Record<string, Node>;
  state: Model;
};

export type Message = { version: string } & (
  | { createSurface: { surfaceId: string; catalogId: string; components?: Node[]; dataModel?: Model } }
  | { updateComponents: { surfaceId: string; components: Node[] } }
  | { updateDataModel: { surfaceId: string; path?: string; value: unknown } }
  | { deleteSurface: { surfaceId: string } }
);

export type Source = { id?: string; kind?: "web"; url: string; title: string; excerpt?: string };
export type WebReport = {
  status: "ok" | "partial" | "empty" | "unreadable" | "unavailable" | "unconfigured" | "unconfirmed";
  venues: boolean;
  unverified_links?: string[];
  findings: {
    source_id: string; title?: string | null; quote: string;
    capacity?: string | null; price?: string | null; availability?: string | null;
  }[];
};
export type Proposal = { id: string; kind: string; target: string; payload?: Model };
export type Clarification = { plan: string; question: string; options?: string[]; multiple?: boolean };
export type Workspace = {
  id: string;
  title: string;
  revision: number;
  canvas: Canvas | null;
  sources?: Source[];
  answer?: string;
  clarification?: Clarification;
  web_report?: WebReport;
  generatedLayout?: "compact" | "wide";
  originalPrompt?: string;
  originalQuestion?: string;
  questionsLeft?: number;
  edits?: { prompt: string; reply: string }[];
  submitted?: boolean;
};
export type CatalogSpec = { catalogId: string; components: Model; functions: Model };

const reserved = new Set(["__proto__", "prototype", "constructor"]);
export function keys(path: string) {
  if (!path || path === "/") return [];
  const values = path.split("/").slice(1).map(key => key.replaceAll("~1", "/").replaceAll("~0", "~"));
  if (!path.startsWith("/") || values.some(key => !key || reserved.has(key))) {
    throw new Error("Недопустимый путь данных");
  }
  return values;
}

export function assign(state: Model, path: string, value: unknown): Model {
  const segments = keys(path);
  if (!segments.length) {
    if (!value || Array.isArray(value) || typeof value !== "object") throw new Error("Некорректная модель данных");
    return structuredClone(value) as Model;
  }
  const root = structuredClone(state);
  let cursor: Model = root;
  for (const key of segments.slice(0, -1)) {
    if (!Object.hasOwn(cursor, key)) cursor[key] = {};
    if (!cursor[key] || typeof cursor[key] !== "object") throw new Error("Недопустимый путь данных");
    cursor = cursor[key] as Model;
  }
  const key = segments.at(-1)!;
  if (value === null && Array.isArray(cursor)) cursor.splice(Number(key), 1);
  else if (value === null) delete cursor[key];
  else cursor[key] = structuredClone(value);
  return root;
}

export function apply(canvas: Canvas | null, message: Message): Canvas | null {
  if ("createSurface" in message) {
    const { surfaceId, catalogId, components = [], dataModel = {} } = message.createSurface;
    return {
      version: message.version, surfaceId, catalogId,
      components: Object.fromEntries(components.map(node => [node.id, node])),
      state: structuredClone(dataModel),
    };
  }
  if (!canvas) return null;
  if ("deleteSurface" in message) return message.deleteSurface.surfaceId === canvas.surfaceId ? null : canvas;
  if ("updateComponents" in message && message.updateComponents.surfaceId === canvas.surfaceId) {
    return {
      ...canvas,
      components: { ...canvas.components, ...Object.fromEntries(message.updateComponents.components.map(node => [node.id, node])) },
    };
  }
  if ("updateDataModel" in message && message.updateDataModel.surfaceId === canvas.surfaceId) {
    const { path, value } = message.updateDataModel;
    return { ...canvas, state: assign(canvas.state, path ?? "/", value) };
  }
  return canvas;
}
