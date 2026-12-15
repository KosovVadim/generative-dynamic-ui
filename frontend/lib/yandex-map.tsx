import { useEffect, useRef, useState } from "react";
import type { MapProps, Point } from "./map";

type Pin = {
  events: { add(name: string, handler: () => void): void };
  options: { set(name: string, value: string): void };
};
type Instance = {
  behaviors: { disable(name: string): void };
  container: { fitToViewport(): void };
  geoObjects: { add(object: object): void; removeAll(): void };
  setCenter(point: Point, zoom: number): void;
  setBounds(bounds: Point[], options: object): PromiseLike<unknown>;
  getZoom(): number;
  setZoom(zoom: number): void;
  destroy(): void;
};
type SDK = {
  ready(success: () => void, failure: () => void): void;
  Map: new (element: HTMLElement, state: object) => Instance;
  Placemark: new (point: Point, data: object, options: object) => Pin;
  Polyline: new (points: Point[], data: object, options: object) => object;
};

let loading: Promise<SDK> | undefined;
function load(key: string) {
  if (loading) return loading;
  const script = document.createElement("script");
  loading = new Promise<SDK>((resolve, reject) => {
    const timer = setTimeout(reject, 12000);
    script.onload = () => {
      const api = (window as Window & { ymaps?: SDK }).ymaps;
      if (!api) return reject();
      api.ready(() => { clearTimeout(timer); resolve(api); }, reject);
    };
    script.onerror = () => reject();
    script.referrerPolicy = "origin";
    script.src = "https://api-maps.yandex.ru/2.1/?" + new URLSearchParams({ apikey: key, lang: "ru_RU" });
    document.head.append(script);
  }).catch(error => {
    loading = undefined;
    script.remove();
    throw error;
  });
  return loading;
}

const preset = (active: boolean) => active ? "islands#blackIcon" : "islands#grayDotIcon";

export default function YandexMap({ apiKey, onFailure, markersOnMap, lines, center, zoom, select, selected }:
  MapProps & { apiKey: string; onFailure: (failed: boolean) => void }) {
  const host = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState<{ api: SDK; map: Instance }>();
  const pins = useRef(new Map<string, Pin>());
  const click = useRef(select);
  useEffect(() => { click.current = select; }, [select]);
  useEffect(() => {
    let disposed = false;
    let map: Instance | undefined;
    let observer: ResizeObserver | undefined;
    load(apiKey).then(api => {
      if (disposed || !host.current) return;
      map = new api.Map(host.current, { center: [55, 37], zoom: 4, controls: ["zoomControl"] });
      map.behaviors.disable("scrollZoom");
      observer = new ResizeObserver(() => map?.container.fitToViewport());
      observer.observe(host.current);
      setReady({ api, map });
    }).catch(() => { if (!disposed) onFailure(true); });
    return () => { disposed = true; observer?.disconnect(); map?.destroy(); };
  }, [apiKey, onFailure]);

  // Keep the camera stable on selection and unrelated canvas updates.
  const geometry = JSON.stringify({ markersOnMap, lines, center, zoom });
  useEffect(() => {
    if (!ready) return;
    const { api, map } = ready;
    const data = JSON.parse(geometry) as MapProps;
    let active = true;
    try {
      map.geoObjects.removeAll();
      pins.current.clear();
      for (const route of data.lines) {
        if (route.length > 1) map.geoObjects.add(new api.Polyline(route, {}, { strokeColor: "#5d677a", strokeWidth: 4 }));
      }
      for (const { point, label, id } of data.markersOnMap) {
        const text = document.createElement("span");
        text.textContent = label;
        const pin = new api.Placemark(point, { hintContent: text.innerHTML }, { preset: preset(false) });
        pin.events.add("click", () => click.current?.(id));
        map.geoObjects.add(pin);
        pins.current.set(id, pin);
      }
      const points = [...data.markersOnMap.map(m => m.point), ...data.lines.flat()];
      if (data.center) map.setCenter(data.center, data.zoom ?? 6);
      else if (points.length) {
        const lat = points.map(p => p[0]), lon = points.map(p => p[1]);
        const limit = data.zoom ?? 9;
        if (points.every(([x, y]) => x === lat[0] && y === lon[0])) map.setCenter(points[0], limit);
        else map.setBounds([[Math.min(...lat), Math.min(...lon)], [Math.max(...lat), Math.max(...lon)]],
          { zoomMargin: 40, checkZoomRange: true }).then(() => {
            if (active && map.getZoom() > limit) map.setZoom(limit);
          }, () => { if (active) onFailure(true); });
      }
    } catch { onFailure(true); }
    return () => { active = false; };
  }, [ready, geometry, onFailure]);

  useEffect(() => {
    pins.current.forEach((pin, id) => pin.options.set("preset", preset(id === selected)));
  }, [ready, geometry, selected]);
  return <div className="yandex-map" ref={host} aria-label="Яндекс Карты" />;
}
