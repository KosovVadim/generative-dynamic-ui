"use client";

import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip, useMap } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect } from "react";
import type { Model } from "./protocol";

function coordinates(value: unknown): [number, number] | undefined {
  if (!value || typeof value !== "object") return;
  const { lat, lon } = value as Model;
  if (typeof lat === "number" && typeof lon === "number" && Math.abs(lat) <= 90 && Math.abs(lon) <= 180) return [lat, lon];
}

function Position({ points, center, zoom }: { points: [number, number][]; center?: [number, number]; zoom?: number }) {
  const map = useMap();
  const bounds = JSON.stringify(points);
  const lat = center?.[0], lon = center?.[1];
  useEffect(() => {
    if (lat !== undefined && lon !== undefined) map.setView([lat, lon], zoom ?? 6);
    else {
      const positions = JSON.parse(bounds) as [number, number][];
      if (positions.length) map.fitBounds(positions, { padding: [22, 22], maxZoom: zoom ?? 9 });
    }
  }, [map, bounds, lat, lon, zoom]);
  return null;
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
  const points = [...markersOnMap.map(marker => marker.point), ...lines.flat()];
  return <div className="generated-map"><MapContainer center={[55, 37]} zoom={4} scrollWheelZoom={false}>
    <Position points={points} center={coordinates(center)} zoom={zoom} />
    <TileLayer attribution="© OpenStreetMap contributors" url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" />
    {lines.map((route, i) => <Polyline key={i} positions={route} color="#5d677a" />)}
    {markersOnMap.map(marker => <CircleMarker key={marker.id} center={marker.point} radius={marker.id === selected ? 9 : 6} color={marker.id === selected ? "#5d677a" : "#444c5b"} fillOpacity={.8} eventHandlers={{ click: () => select?.(marker.id) }}><Tooltip>{marker.label}</Tooltip></CircleMarker>)}
  </MapContainer>{!!markersOnMap.length && select && <div className="ui-actions map-points">
    {markersOnMap.map(marker => <button key={marker.id} className="ui-button" type="button" aria-pressed={marker.id === selected}
      onClick={() => select(marker.id)}>{marker.label || marker.id}</button>)}
  </div>}</div>;
}
