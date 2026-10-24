// Adapted from MapCN's open-source Map/MapGeoJSON composition model.
// MapCN is built on MapLibre GL; this small vendored surface keeps the map
// component local to the product while exposing the layers this app needs.
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import maplibregl, { type FillLayerSpecification, type LineLayerSpecification, type LngLatBoundsLike, type StyleSpecification } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import type { FeatureCollection, GeoJsonProperties, Geometry } from "geojson";

const CARTO_STYLE = "https://basemaps.cartocdn.com/gl/dark-matter-gl-style/style.json";

type MapProps = {
  children?: ReactNode;
  className?: string;
  center?: [number, number];
  zoom?: number;
  mapStyle?: string | StyleSpecification;
  /** Fit this box on load instead of using center/zoom. */
  bounds?: LngLatBoundsLike;
  label?: string;
};

export function Map({ children, className, center = [10, 15], zoom = 1.6, mapStyle = CARTO_STYLE, bounds, label }: MapProps) {
  const container = useRef<HTMLDivElement>(null);
  const [map, setMap] = useState<maplibregl.Map | null>(null);

  useEffect(() => {
    if (!container.current) return;
    const instance = new maplibregl.Map({
      container: container.current,
      style: mapStyle,
      center,
      zoom,
      bounds,
      minZoom: bounds ? -2 : 1.2,
      renderWorldCopies: false,
      cooperativeGestures: true,
      attributionControl: { compact: true },
    });
    instance.addControl(new maplibregl.NavigationControl({ showCompass: false }), "top-right");
    setMap(instance);
    return () => instance.remove();
  }, []);

  return <div className={className ?? "map"} ref={container} role="region" aria-label={label}>{map ? <MapInstanceContext.Provider value={map}>{children}</MapInstanceContext.Provider> : null}</div>;
}

const MapInstanceContext = createContext<maplibregl.Map | null>(null);

type MapGeoJSONProps = {
  map: maplibregl.Map;
  data: FeatureCollection<Geometry, GeoJsonProperties>;
  fillPaint?: FillLayerSpecification["paint"];
  linePaint?: LineLayerSpecification["paint"];
  onClick?: (feature: maplibregl.MapGeoJSONFeature) => void;
};

/** A MapCN-style GeoJSON layer for the world territory overlay. */
export function MapGeoJSON({ map, data, fillPaint, linePaint, onClick }: MapGeoJSONProps) {
  const sourceId = "world-territories";
  const fillLayer = "world-territories-fill";
  const lineLayer = "world-territories-outline";

  useEffect(() => {
    const addLayers = () => {
      if (map.getSource(sourceId)) return;
      map.addSource(sourceId, { type: "geojson", data });
      map.addLayer({
        id: fillLayer,
        type: "fill",
        source: sourceId,
        paint: fillPaint ?? { "fill-color": "#334155", "fill-opacity": 0.72 },
      });
      map.addLayer({
        id: lineLayer,
        type: "line",
        source: sourceId,
        paint: linePaint ?? { "line-color": "#d6c99a", "line-width": 0.7, "line-opacity": 0.7 },
      });
    };
    map.on("load", addLayers);
    map.on("style.load", addLayers);
    if (map.isStyleLoaded()) addLayers();
    return () => {
      map.off("load", addLayers);
      map.off("style.load", addLayers);
      if (map.getLayer(fillLayer)) map.removeLayer(fillLayer);
      if (map.getLayer(lineLayer)) map.removeLayer(lineLayer);
      if (map.getSource(sourceId)) map.removeSource(sourceId);
    };
  }, [map]);

  useEffect(() => {
    const source = map.getSource(sourceId) as maplibregl.GeoJSONSource | undefined;
    source?.setData(data);
  }, [map, data]);

  useEffect(() => {
    if (!onClick) return;
    const handleClick = (event: maplibregl.MapLayerMouseEvent) => {
      const feature = event.features?.[0];
      if (feature) onClick(feature);
    };
    const pointer = () => { map.getCanvas().style.cursor = "pointer"; };
    const reset = () => { map.getCanvas().style.cursor = ""; };
    map.on("click", fillLayer, handleClick);
    map.on("mouseenter", fillLayer, pointer);
    map.on("mouseleave", fillLayer, reset);
    return () => {
      map.off("click", fillLayer, handleClick);
      map.off("mouseenter", fillLayer, pointer);
      map.off("mouseleave", fillLayer, reset);
    };
  }, [map, onClick]);

  return null;
}

export function useMapInstance() {
  return useContext(MapInstanceContext);
}
