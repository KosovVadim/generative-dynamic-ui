"use client";

import { A2uiSurface, MarkdownComponentContext } from "@a2ui/react";
import { MessageProcessor, type ActionPayload, type ProcessableMessage } from "@a2ui/web_core";
import { useEffect, useRef, useState } from "react";
import { createCatalog, rememberInitial } from "./catalog";
import { keys, type Canvas, type CatalogSpec, type Model } from "./protocol";

const PlainText = ({ markdown }: { markdown: string }) => <>{markdown}</>;

export default function Surface({ canvas, spec, onEdit, onAction, inert = false }: {
  canvas: Canvas; spec: CatalogSpec; onEdit?: (user: Model) => void; onAction?: (action: ActionPayload) => void; inert?: boolean;
}) {
  const snapshot = useRef(canvas);
  const callbacks = useRef({ onEdit, onAction });
  callbacks.current = { onEdit, onAction };
  const [surface, setSurface] = useState<ReturnType<MessageProcessor<ReturnType<typeof createCatalog>["components"] extends ReadonlyMap<string, infer T> ? T : never>["model"]["surfacesMap"]["get"]>>();
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    const current = snapshot.current;
    if (current.version !== "1.0" || current.catalogId !== spec.catalogId) return;
    const processor = new MessageProcessor([createCatalog(spec)], action => callbacks.current.onAction?.(action));
    let unsubscribe: (() => void) | undefined;
    try {
      processor.processMessages([{
        version: "1.0",
        createSurface: { surfaceId: current.surfaceId, catalogId: current.catalogId, components: Object.values(current.components), dataModel: structuredClone(current.state) },
      }] as ProcessableMessage[]);
      const model = processor.model.surfacesMap.get(current.surfaceId);
      if (!model) throw new Error("Missing surface");
      rememberInitial(model.dataModel, current.state);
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
  }, [spec]);

  if (canvas.version !== "1.0" || canvas.catalogId !== spec.catalogId || failed) {
    return <p className="workspace-note" role="status">Этот холст использует недоступные компоненты или версию каталога.</p>;
  }
  return <div className="generated-surface" inert={inert} aria-busy={!surface}>
    {surface && <MarkdownComponentContext.Provider value={PlainText}><A2uiSurface surface={surface} /></MarkdownComponentContext.Provider>}
  </div>;
}
