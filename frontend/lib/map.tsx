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
  useEffect(() => {
    if (center) map.setView(center, zoom ?? 6);
    else {
      const positions = JSON.parse(bounds) as [number, number][];
      if (positions.length) map.fitBounds(positions, { padding: [22, 22], maxZoom: zoom ?? 9 });
    }
  }, [map, bounds, center, zoom]);
  return null;
}

export default function MapView({ markers, routes, center, zoom, select }: {
  markers: Model[]; routes: Model[]; center?: unknown; zoom?: number; select?: (id: string) => void;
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
    {markersOnMap.map(marker => <CircleMarker key={marker.id} center={marker.point} radius={6} color="#444c5b" eventHandlers={{ click: () => select?.(marker.id) }}><Tooltip>{marker.label}</Tooltip></CircleMarker>)}
  </MapContainer></div>;
}
