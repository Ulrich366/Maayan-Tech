/**
 * Public share map for WhatsApp: flowing water points with Google Maps links.
 * No login required — opened from WAHA location replies.
 */

import { useEffect, useMemo, useState } from 'react'
import { MapContainer, TileLayer, CircleMarker, Popup, useMap } from 'react-leaflet'
import L from 'leaflet'
import { getApiBase } from '../lib/apiBase'

import 'leaflet/dist/leaflet.css'

interface FlowingMapPoint {
  node_id: string
  name: string
  city: string
  city_label?: string | null
  flowing: boolean
  latitude: number | null
  longitude: number | null
  google_maps_url?: string | null
  highlighted?: boolean
}

interface FlowingMapPayload {
  city?: string | null
  city_label?: string | null
  points: FlowingMapPoint[]
  center?: { lat: number; lng: number } | null
  google_maps_overview_url?: string | null
}

function FitPoints({ points }: { points: [number, number][] }) {
  const map = useMap()
  useEffect(() => {
    if (points.length === 0) return
    map.fitBounds(L.latLngBounds(points).pad(0.22), { animate: true, maxZoom: 14 })
    setTimeout(() => map.invalidateSize(), 80)
  }, [map, points])
  return null
}

function googleMapsUrl(point: FlowingMapPoint): string | null {
  if (point.google_maps_url) return point.google_maps_url
  if (point.latitude == null || point.longitude == null) return null
  return `https://maps.google.com/?q=${point.latitude},${point.longitude}`
}

export function PublicFlowingMapPage() {
  const params = new URLSearchParams(window.location.search)
  const city = params.get('city') || undefined
  const nodes = params.get('nodes') || undefined

  const [data, setData] = useState<FlowingMapPayload | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    const qs = new URLSearchParams()
    if (city) qs.set('city', city)
    if (nodes) qs.set('nodes', nodes)
    qs.set('flowing_only', 'true')
    fetch(`${getApiBase()}/public/flowing-map?${qs.toString()}`)
      .then(async (res) => {
        if (!res.ok) throw new Error(`Map data unavailable (${res.status})`)
        return res.json() as Promise<FlowingMapPayload>
      })
      .then(setData)
      .catch((err) => setError(err instanceof Error ? err.message : 'Could not load map'))
  }, [city, nodes])

  const geoPoints = useMemo(() => {
    return (data?.points || []).filter(
      (p): p is FlowingMapPoint & { latitude: number; longitude: number } =>
        p.latitude != null && p.longitude != null,
    )
  }, [data])

  const positions = useMemo(
    () => geoPoints.map((p) => [p.latitude, p.longitude] as [number, number]),
    [geoPoints],
  )

  const center: [number, number] = data?.center
    ? [data.center.lat, data.center.lng]
    : positions[0] || [4.0511, 9.7679]

  const overviewUrl = data?.google_maps_overview_url
  const titleCity = data?.city_label || city || 'Cameroon'

  return (
    <div className="min-h-screen bg-[#040d1a] text-white flex flex-col">
      <header className="px-4 pt-4 pb-3 border-b border-white/10">
        <p className="text-[11px] uppercase tracking-wider text-cyan-400/80">Maayan · live network</p>
        <h1 className="text-lg font-semibold mt-0.5">Water flowing now — {titleCity}</h1>
        <p className="text-xs text-white/50 mt-1">
          Tap a pin on the map, or open a location in the Google Maps app.
        </p>
        {overviewUrl && geoPoints.length > 0 && (
          <a
            href={overviewUrl}
            target="_blank"
            rel="noreferrer"
            className="inline-flex mt-3 text-sm font-medium px-3 py-2 rounded-lg bg-cyan-500/20 text-cyan-300 border border-cyan-400/30"
          >
            Open all locations in Google Maps
          </a>
        )}
      </header>

      <div className="flex-1 min-h-[320px] relative">
        {error && (
          <div className="absolute inset-0 flex items-center justify-center text-sm text-red-300 p-6 text-center">
            {error}
          </div>
        )}
        {!error && !data && (
          <div className="absolute inset-0 flex items-center justify-center">
            <div className="w-8 h-8 border-2 border-cyan-500/30 border-t-cyan-400 rounded-full animate-spin" />
          </div>
        )}
        {data && positions.length > 0 && (
          <MapContainer
            center={center}
            zoom={13}
            className="w-full h-full z-0"
            zoomControl
            attributionControl
          >
            <TileLayer
              attribution='&copy; OpenStreetMap &copy; CARTO'
              url="https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png"
            />
            <FitPoints points={positions} />
            {geoPoints.map((point) => {
              const mapsUrl = googleMapsUrl(point)
              const highlighted = point.highlighted !== false && point.flowing
              return (
                <CircleMarker
                  key={`${point.city}:${point.node_id}`}
                  center={[point.latitude, point.longitude]}
                  radius={highlighted ? 11 : 8}
                  pathOptions={{
                    color: highlighted ? '#22d3ee' : '#94a3b8',
                    fillColor: highlighted ? '#06b6d4' : '#64748b',
                    fillOpacity: 0.9,
                    weight: 2,
                  }}
                >
                  <Popup>
                    <div className="text-sm min-w-[160px]">
                      <div className="font-semibold">{point.name}</div>
                      <div className="text-xs opacity-70">
                        {point.city_label || point.city} · {point.node_id}
                      </div>
                      <div className="text-xs mt-1">
                        {point.flowing ? 'Water is flowing' : 'Not flowing'}
                      </div>
                      {mapsUrl && (
                        <a
                          href={mapsUrl}
                          target="_blank"
                          rel="noreferrer"
                          className="inline-block mt-2 text-cyan-600 font-medium"
                        >
                          Open in Google Maps
                        </a>
                      )}
                    </div>
                  </Popup>
                </CircleMarker>
              )
            })}
          </MapContainer>
        )}
        {data && positions.length === 0 && !error && (
          <div className="absolute inset-0 flex items-center justify-center text-sm text-white/50 p-6 text-center">
            No mapped flowing points for this area yet.
          </div>
        )}
      </div>

      {geoPoints.length > 0 && (
        <ul className="max-h-48 overflow-y-auto border-t border-white/10 divide-y divide-white/5">
          {geoPoints.map((point) => {
            const mapsUrl = googleMapsUrl(point)
            return (
              <li key={`${point.city}:${point.node_id}`} className="px-4 py-2.5 flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-sm font-medium truncate">{point.name}</div>
                  <div className="text-[11px] text-white/45">
                    {point.city_label || point.city} · {point.node_id}
                    {point.flowing ? ' · flowing' : ''}
                  </div>
                </div>
                {mapsUrl && (
                  <a
                    href={mapsUrl}
                    target="_blank"
                    rel="noreferrer"
                    className="flex-shrink-0 text-xs text-cyan-300 border border-cyan-400/30 rounded-md px-2 py-1"
                  >
                    Google Maps
                  </a>
                )}
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
