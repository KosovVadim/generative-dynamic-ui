"use client";

import { A2uiSurface, MarkdownComponentContext } from "@a2ui/react";
import { MessageProcessor, type ActionPayload, type ProcessableMessage } from "@a2ui/web_core";
import { useEffect, useRef, useState } from "react";
import { createCatalog, rememberInitial } from "./catalog";
import { Streaming, StreamText } from "./stream-text";
import { Guide } from "./guide";
import { bindingPath } from "./a2ui-fields";
import { keys, type Canvas, type CatalogSpec, type Model, type Node } from "./protocol";

// These subsets remain renderable after backward-compatible catalog additions.
const previousCatalogs = new Set(["fcf6a92da572134b", "8fb08245ac9a4fbe", "ee86bc39ac210cde", "99361bab7a1777c8"].map(
  id => `https://github.com/KosovVadim/generative-dynamic-ui/a2ui/catalog/full-preview/1/subset-${id}`,
));
const PlainText = ({ markdown }: { markdown: string }) => <StreamText text={markdown} />;

function rendererNode(node: Node): Node {
  const templateKey = node.component === "Kanban" ? "cardTemplate" : node.component === "SortableList" ? "itemTemplate" : undefined;
  if (!templateKey) return node;
  const { [templateKey]: componentId, ...properties } = node;
  const path = bindingPath(node, "items");
  // ChildList gives the SDK a separate data context for each template instance.
  return { ...properties, templates: path && typeof componentId === "string" ? { componentId, path } : [] };
}

export default function Surface({ canvas, spec, onEdit, onAction, streaming = false, inert = false, guide = false }: {
  canvas: Canvas; spec: CatalogSpec; onEdit?: (user: Model) => void; onAction?: (action: ActionPayload) => void; streaming?: boolean; inert?: boolean; guide?: boolean;
}) {
  const snapshot = useRef(canvas);
  const append = useRef<((next: Canvas) => void) | null>(null);
  const callbacks = useRef({ onEdit, onAction });
  callbacks.current = { onEdit, onAction };
  const [surface, setSurface] = useState<ReturnType<MessageProcessor<ReturnType<typeof createCatalog>["components"] extends ReadonlyMap<string, infer T> ? T : never>["model"]["surfacesMap"]["get"]>>();
  const [failed, setFailed] = useState(false);
  const compatible = canvas.catalogId === spec.catalogId || previousCatalogs.has(canvas.catalogId);

  useEffect(() => {
    const current = snapshot.current;
    if (current.version !== "1.0" || !compatible) return;
    const processor = new MessageProcessor([createCatalog({ ...spec, catalogId: current.catalogId })], action => callbacks.current.onAction?.(action));
    let unsubscribe: (() => void) | undefined;
    try {
      processor.processMessages([{
        version: "1.0",
        createSurface: { surfaceId: current.surfaceId, catalogId: current.catalogId, components: Object.values(current.components).map(rendererNode), dataModel: structuredClone(current.state) },
      }] as ProcessableMessage[]);
      const model = processor.model.surfacesMap.get(current.surfaceId);
      if (!model) throw new Error("Missing surface");
      rememberInitial(model.dataModel, current.state);
      if (streaming) {
        setSurface(model);
        append.current = next => {
          const previous = snapshot.current;
          const changed = Object.values(next.components).filter(node =>
            JSON.stringify(previous.components[node.id]) !== JSON.stringify(node));
          const surfaceId = next.surfaceId;
          const updates: ProcessableMessage[] = [];
          if (JSON.stringify(previous.state) !== JSON.stringify(next.state)) {
            updates.push({ version: "1.0", updateDataModel: { surfaceId, value: structuredClone(next.state) } });
          }
          if (changed.length) updates.push({ version: "1.0", updateComponents: {
            surfaceId, components: changed.map(rendererNode),
          } });
          if (updates.length) processor.processMessages(updates);
          snapshot.current = next;
        };
        return () => {
          append.current = null;
          processor.dispose();
        };
      }
      const data = model.dataModel;
      const nativeSet = data.set.bind(data);
      data.set = (path, value, preserveNull) => {
        const segments = keys(path);
        if (segments[0] !== "user" || !data.hasPath(path)) return data;
        const previous = data.get(path);
        if (value !== null && previous !== null && value !== undefined &&
            (typeof previous !== typeof value || Array.isArray(previous) !== Array.isArray(value))) return data;
        if (typeof value === "number" && !Number.isFinite(value)) return data;
        if (JSON.stringify(value)?.length > 160_000) return data;
        return nativeSet(path, value, preserveNull);
      };
      const subscription = data.subscribe<Model>("/user", value => {
        if (value && typeof value === "object") callbacks.current.onEdit?.(structuredClone(value));
      });
      unsubscribe = () => subscription.unsubscribe();
      setSurface(model);
    } catch (error) {
      console.warn("A2UI surface rejected", error);
      setFailed(true);
    }
    return () => {
      unsubscribe?.();
      processor.dispose();
    };
  }, [spec, compatible, streaming]);

  useEffect(() => {
    if (!streaming || snapshot.current === canvas) return;
    try {
      append.current?.(canvas);
    } catch (error) {
      console.warn("A2UI preview update skipped", error);
    }
  }, [canvas, streaming]);

  if (canvas.version !== "1.0" || !compatible || failed) {
    return <p className="workspace-note" role="status">Этот холст использует недоступные компоненты или версию каталога.</p>;
  }
  return <div className="generated-surface" inert={inert} aria-busy={!surface}>
    {surface && guide && !inert && <Guide canvas={snapshot.current} />}
    {surface && <Streaming.Provider value={streaming}><MarkdownComponentContext.Provider value={PlainText}><A2uiSurface surface={surface} /></MarkdownComponentContext.Provider></Streaming.Provider>}
    {surface && <PhotoSources canvas={canvas} />}
    {surface && Object.values(canvas.components).some(node => ["MediaTile", "Pinboard", "ItemGallery"].includes(node.component)) && <a className="co-credit" href="/media/credits.html" target="_blank" rel="noopener noreferrer">Авторы изображений ↗</a>}
  </div>;
}

function PhotoSources({ canvas }: { canvas: Canvas }) {
  const fixed = canvas.state.fixed as { items?: unknown } | undefined;
  const items = Array.isArray(fixed?.items) ? fixed.items : [];
  const assets = [...Object.values(canvas.components).map(node => node.asset), ...items.map(item => item?.mediaId)];
  const pages = new Set(assets.filter(asset => typeof asset === "string" && asset.startsWith("wiki|"))
    .map(asset => String(asset).split("|")[3]).filter(Boolean));
  if (!pages.size) return null;
  return <details className="co-credit">
    <summary>Фото из Википедии</summary>
    {Array.from(pages, page => <div key={page}>
      <a href={"https://en.wikipedia.org/wiki/" + encodeURIComponent(page)} target="_blank" rel="noopener noreferrer">{page} ↗</a>
    </div>)}
  </details>;
}
