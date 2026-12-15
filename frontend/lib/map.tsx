"use client";

import { lazy, Suspense, useState } from "react";
import YandexMap from "./yandex-map";
import type { Model } from "./protocol";

const LeafletMap = lazy(() => import("./leaflet-map"));
export type Point = [number, number];
export type MapProps = {
  markersOnMap: { point: Point; id: string; label: string }[];
  lines: Point[][];
  center?: Point;
  zoom?: number;
  selected?: string;
  select?: (id: string) => void;
};

function coordinates(value: unknown): [number, number] | undefined {
  if (!value || typeof value !== "object") return;
  const { lat, lon } = value as Model;
  if (typeof lat === "number" && typeof lon === "number" && Math.abs(lat) <= 90 && Math.abs(lon) <= 180) return [lat, lon];
}

export default function MapView({ markers, routes, center, zoom, select, selected }: {
  markers: Model[]; routes: Model[]; center?: unknown; zoom?: number; selected?: string; select?: (id: string) => void;
}) {
  const markersOnMap = markers.flatMap(marker => {
    const point = coordinates(marker.position);
    return point ? [{ point, id: String(marker.id), label: typeof marker.label === "string" ? marker.label : "" }] : [];
  });
  const lines = routes.map(route => Array.isArray(route.points) ? route.points.flatMap(point => {
    const resolved = coordinates(point);
    return resolved ? [resolved] : [];
  }) : []);
  const [failed, setFailed] = useState(false);
  const key = document.querySelector<HTMLMetaElement>('meta[name="forma-maps-key"]')?.content;
  const props = { markersOnMap, lines, center: coordinates(center), zoom, select, selected };
  return <div className="generated-map">
    {key && !failed ? <YandexMap {...props} apiKey={key} onFailure={setFailed} /> :
      <Suspense fallback={<div className="yandex-map" />}><LeafletMap {...props} /></Suspense>}
    {!!markersOnMap.length && select && <div className="ui-actions map-points">
    {markersOnMap.map(marker => <button key={marker.id} className="ui-button" type="button" aria-pressed={marker.id === selected}
      onClick={() => select(marker.id)}>{marker.label || marker.id}</button>)}
  </div>}</div>;
}
