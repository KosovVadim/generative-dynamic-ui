"use client";

import { CircleMarker, MapContainer, Polyline, TileLayer, Tooltip, useMap } from "react-leaflet";
import "leaflet/dist/leaflet.css";
import { useEffect } from "react";
import type { MapProps } from "./map";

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

export default function LeafletMap({ markersOnMap, lines, center, zoom, select, selected }: MapProps) {
  const points = [...markersOnMap.map(marker => marker.point), ...lines.flat()];
  return <MapContainer center={[55, 37]} zoom={4} scrollWheelZoom={false}>
    <Position points={points} center={center} zoom={zoom} />
    <TileLayer attribution="© OpenStreetMap contributors" url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" />
    {lines.map((route, i) => <Polyline key={i} positions={route} color="#5d677a" />)}
    {markersOnMap.map(marker => <CircleMarker key={marker.id} center={marker.point} radius={marker.id === selected ? 9 : 6} color={marker.id === selected ? "#5d677a" : "#444c5b"} fillOpacity={.8} eventHandlers={{ click: () => select?.(marker.id) }}><Tooltip>{marker.label}</Tooltip></CircleMarker>)}
  </MapContainer>;
}
