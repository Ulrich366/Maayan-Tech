/**
 * Live geographic map of the active EPANET network.
 * Node and leak positions come only from [GEODATA] in the .inp file
 * that the backend is solving — never from a hardcoded city table.
 */

import { useEffect, useMemo } from 'react'
import { MapContainer, CircleMarker, Polyline, Popup, useMap } from 'react-leaflet'
import L from 'leaflet'
import { NetworkSnapshot, NodeState, LeakReport, InfrastructureNode, LeakTendencies, PipeTendency } from '../types'
import { formatPressure, formatFlow, getNodeStatusColor, getTendencyColor } from '../utils'
import { DarkBasemap } from './DarkBasemap'

import 'leaflet/dist/leaflet.css'

interface NetworkMapProps {
  network: NetworkSnapshot | null
  leakReport: LeakReport | null
  leakTendencies?: LeakTendencies | null
  className?: string
}

function FitToNetwork({
  points,
  city,
}: {
  points: [number, number][]
  city: string
}) {
  const map = useMap()

  useEffect(() => {
    if (points.length === 0) return
    const bounds = L.latLngBounds(points)
    map.fitBounds(bounds.pad(0.18), { animate: true, maxZoom: 14 })
    setTimeout(() => map.invalidateSize(), 80)
  }, [map, city, points.length])

  return null
}

function nodePoint(node: { lat?: number | null; lng?: number | null }): [number, number] | null {
  if (node.lat == null || node.lng == null) return null
  return [node.lat, node.lng]
}

function geoLookup(network: NetworkSnapshot): Record<string, [number, number]> {
  const out: Record<string, [number, number]> = {}
  for (const n of network.nodes) {
    const p = nodePoint(n)
    if (p) out[n.id] = p
  }
  for (const inf of network.infrastructure || []) {
    const p = nodePoint(inf)
    if (p) out[inf.id] = p
  }
  return out
}

export function NetworkMap({ network, leakReport, leakTendencies, className }: NetworkMapProps) {
  const geo = useMemo(() => (network ? geoLookup(network) : {}), [network])
  const allPoints = useMemo(() => Object.values(geo), [geo])
  const tendencyByPipe = useMemo(() => {
    const map: Record<string, PipeTendency> = {}
    for (const row of leakTendencies?.pipes || []) {
      map[row.pipe_id] = row
    }
    return map
  }, [leakTendencies])

  const center: [number, number] = network?.map_center
    ? [network.map_center.lat, network.map_center.lng]
    : allPoints[0] || [4.0511, 9.7679]

  if (!network) {
    return (
      <div className={`flex items-center justify-center h-full text-white/30 text-sm ${className || ''}`}>
        <div className="text-center">
          <div className="w-8 h-8 border-2 border-cyan-500/30 border-t-cyan-400 rounded-full animate-spin mx-auto mb-3" />
          Connecting to live network...
        </div>
      </div>
    )
  }

  if (allPoints.length === 0) {
    return (
      <div className={`flex items-center justify-center h-full text-white/40 text-sm p-6 ${className || ''}`}>
        No [GEODATA] section found in the active EPANET file. Add WGS84
        latitudes and longitudes to the .inp file to place this network on the map.
      </div>
    )
  }

  const leakLat = leakReport?.detected ? leakReport.latitude : null
  const leakLng = leakReport?.detected ? leakReport.longitude : null
  const leakPos: [number, number] | null =
    leakLat != null && leakLng != null ? [leakLat, leakLng] : null

  return (
    <div className={`relative w-full h-full min-h-[280px] ${className || ''}`}>
      <MapContainer
        key={network.city}
        center={center}
        zoom={13}
        className="w-full h-full rounded-xl z-0"
        zoomControl
        attributionControl
      >
        <DarkBasemap />
        <FitToNetwork points={allPoints} city={network.city} />

        {network.pipes.map((pipe) => {
          const from = geo[pipe.start_node]
          const to = geo[pipe.end_node]
          if (!from || !to) return null
          const isLeak = pipe.status === 'leak' || pipe.status === 'burst'
          const tendency = tendencyByPipe[pipe.id]
          const color = isLeak
            ? '#ef4444'
            : getTendencyColor(tendency?.band, tendency?.confirmed_leak)
          const high = Boolean(tendency && tendency.tendency_pct >= 60)
          return (
            <Polyline
              key={pipe.id}
              positions={[from, to]}
              pathOptions={{
                color,
                weight: isLeak ? 5 : high ? 4 : 3,
                opacity: isLeak ? 0.95 : high ? 0.85 : 0.55,
              }}
            >
              <Popup>
                <div className="text-xs space-y-0.5">
                  <div className="font-semibold">EPANET pipe {pipe.id}</div>
                  <div>{pipe.start_node} → {pipe.end_node}</div>
                  <div>Flow {formatFlow(pipe.flow)} · {pipe.length} m · Ø {pipe.diameter} mm</div>
                  <div className="capitalize">Status: {pipe.status}</div>
                  {tendency && (
                    <div>
                      Leak tendency {tendency.tendency_pct.toFixed(0)}% · {tendency.band}
                      {tendency.material ? ` · ${tendency.material}` : ''}
                      {tendency.age_years != null ? ` · ${tendency.age_years} yr` : ''}
                    </div>
                  )}
                </div>
              </Popup>
            </Polyline>
          )
        })}

        {(network.infrastructure || []).map((inf: InfrastructureNode) => {
          const pos = nodePoint(inf)
          if (!pos) return null
          return (
            <CircleMarker
              key={inf.id}
              center={pos}
              radius={9}
              pathOptions={{
                color: inf.type === 'reservoir' ? '#22d3ee' : '#60a5fa',
                fillColor: inf.type === 'reservoir' ? '#0e7490' : '#1d4ed8',
                fillOpacity: 0.9,
                weight: 2,
              }}
            >
              <Popup>
                <div className="text-xs">
                  <div className="font-semibold">{inf.label.replace('\n', ' ')}</div>
                  <div>EPANET {inf.type} {inf.id}</div>
                  <div className="font-mono">{pos[0].toFixed(5)}, {pos[1].toFixed(5)}</div>
                  <div className="text-[10px] text-slate-500 mt-1">From .inp [GEODATA]</div>
                </div>
              </Popup>
            </CircleMarker>
          )
        })}

        {network.nodes.map((node: NodeState) => {
          const pos = nodePoint(node)
          if (!pos) return null
          const color = getNodeStatusColor(node.status)
          const isLeakNode = node.status === 'leak' || node.status === 'burst'
          const dimmed = node.status === 'offline' || node.has_sensor === false
          return (
            <CircleMarker
              key={node.id}
              center={pos}
              radius={isLeakNode ? 11 : 8}
              pathOptions={{
                color,
                fillColor: color,
                fillOpacity: dimmed ? 0.25 : 0.85,
                weight: 2,
                opacity: dimmed ? 0.45 : 1,
              }}
            >
              <Popup>
                <div className="text-xs space-y-0.5">
                  <div className="font-semibold">{node.name} ({node.id})</div>
                  {node.has_sensor === false ? (
                    <div>No live pressure sensor</div>
                  ) : node.status === 'offline' ? (
                    <div>Sensor offline</div>
                  ) : (
                    <div>Pressure {formatPressure(node.pressure)} · drop {formatPressure(node.pressure_drop)}</div>
                  )}
                  {node.firebase_id && <div>Firebase {node.firebase_id}</div>}
                  <div>Elevation {node.elevation} m · {node.status}</div>
                  <div className="font-mono">{pos[0].toFixed(5)}, {pos[1].toFixed(5)}</div>
                  <div className="text-[10px] text-slate-500 mt-1">Position from EPANET [GEODATA]</div>
                </div>
              </Popup>
            </CircleMarker>
          )
        })}

        {leakPos && leakReport?.detected && (
          <CircleMarker
            center={leakPos}
            radius={16}
            pathOptions={{
              color: '#fecaca',
              fillColor: '#dc2626',
              fillOpacity: 0.35,
              weight: 3,
            }}
          >
            <Popup>
              <div className="text-xs space-y-1">
                <div className="font-bold text-red-600">
                  {leakReport.severity.toUpperCase()} leak
                </div>
                <div>{leakReport.location}</div>
                <div>Node {leakReport.node_id || '—'} · Pipe {leakReport.pipe_id || '—'}</div>
                <div>Loss {formatFlow(leakReport.estimated_flow_loss)}</div>
                <div className="font-mono">
                  {leakPos[0].toFixed(6)}, {leakPos[1].toFixed(6)}
                </div>
                <div className="text-[10px] text-slate-500">
                  {leakReport.geo_source || 'epanet-inp-geodata'}
                </div>
              </div>
            </Popup>
          </CircleMarker>
        )}
      </MapContainer>

      <div className="absolute top-3 left-3 z-[400] glass-card px-3 py-2 max-w-xs">
        <div className="text-[10px] uppercase tracking-wider text-white/40">Live EPANET map</div>
        <div className="text-xs font-semibold text-white">{network.city_label}</div>
        <div className="text-[10px] text-white/40 mt-0.5">
          Positions from {network.title ? 'active .inp [GEODATA]' : 'EPANET file'}
        </div>
        <div className="flex flex-wrap gap-2 mt-2 text-[10px] text-white/50">
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-cyan-400" /> Watch</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-yellow-400" /> Elevated</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-amber-400" /> High</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-orange-500" /> Critical</span>
          <span className="flex items-center gap-1"><span className="w-2 h-2 rounded-full bg-red-500" /> Leak</span>
        </div>
        {leakReport?.detected && leakPos && (
          <div className="text-[11px] text-red-400 mt-1 font-medium">
            Leak {leakReport.node_id} · {leakPos[0].toFixed(5)}, {leakPos[1].toFixed(5)}
          </div>
        )}
        {(leakTendencies?.high_count || 0) > 0 && (
          <div className="text-[11px] text-amber-300 mt-1">
            {leakTendencies?.high_count} high-tendency pipe{(leakTendencies?.high_count || 0) === 1 ? '' : 's'}
            {leakTendencies?.top_pipe_id ? ` · top ${leakTendencies.top_pipe_id}` : ''}
          </div>
        )}
      </div>
    </div>
  )
}
