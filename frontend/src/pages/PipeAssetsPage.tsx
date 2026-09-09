/**
 * Operator pipe register — age, material, wall thickness keyed to EPANET IDs.
 * Feeds the leak-tendency ranking; hydraulic diameter/length still come from EPANET.
 */

import { useEffect, useMemo, useState } from 'react'
import { Link } from 'react-router-dom'
import { Save, ShieldAlert, Wrench } from 'lucide-react'
import { LeakTendencies, NetworkSnapshot, PipeAsset } from '../types'
import { usePipeAssets } from '../hooks/useApi'
import { cn, getTendencyBandClass } from '../utils'

const MATERIALS = [
  { id: 'pvc', label: 'PVC' },
  { id: 'hdpe', label: 'HDPE' },
  { id: 'di', label: 'Ductile iron' },
  { id: 'ci', label: 'Cast iron' },
  { id: 'ac', label: 'Asbestos cement' },
  { id: 'steel', label: 'Steel' },
]

interface PipeAssetsPageProps {
  network: NetworkSnapshot | null
  leakTendencies: LeakTendencies | null
}

type Draft = Pick<PipeAsset, 'material' | 'install_year' | 'wall_thickness_mm' | 'notes'>

export function PipeAssetsPage({ network, leakTendencies }: PipeAssetsPageProps) {
  const city = network?.city || 'douala'
  const { assets, tendencies, loading, error, fetchAssets, saveAsset } = usePipeAssets(city)
  const [drafts, setDrafts] = useState<Record<string, Draft>>({})
  const [saving, setSaving] = useState<string | null>(null)
  const [saved, setSaved] = useState<string | null>(null)

  useEffect(() => {
    fetchAssets(city)
  }, [city, fetchAssets])

  const liveTendencies = leakTendencies?.city === city ? leakTendencies : tendencies
  const byPipe = useMemo(() => {
    const map: Record<string, number> = {}
    for (const row of liveTendencies?.pipes || []) {
      map[row.pipe_id] = row.tendency_pct
    }
    return map
  }, [liveTendencies])
  const bandByPipe = useMemo(() => {
    const map: Record<string, string> = {}
    for (const row of liveTendencies?.pipes || []) {
      map[row.pipe_id] = row.band
    }
    return map
  }, [liveTendencies])

  const setField = (pipeId: string, field: keyof Draft, value: string) => {
    const current = drafts[pipeId] || {}
    setDrafts((prev) => ({
      ...prev,
      [pipeId]: {
        ...current,
        [field]: field === 'install_year'
          ? (value === '' ? null : Number(value))
          : field === 'wall_thickness_mm'
            ? (value === '' ? null : Number(value))
            : value,
      },
    }))
  }

  const handleSave = async (row: PipeAsset) => {
    const draft = drafts[row.pipe_id]
    if (!draft) return
    setSaving(row.pipe_id)
    try {
      await saveAsset(city, row.pipe_id, draft)
      setDrafts((prev) => {
        const next = { ...prev }
        delete next[row.pipe_id]
        return next
      })
      setSaved(row.pipe_id)
      setTimeout(() => setSaved(null), 1800)
    } finally {
      setSaving(null)
    }
  }

  return (
    <div className="p-6 space-y-5 overflow-y-auto h-full">
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-white/[0.06] border border-white/[0.08]">
            <Wrench className="text-cyan-400" size={20} />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-white">Pipe data</h1>
            <p className="text-xs text-white/40 mt-0.5 max-w-xl">
              Age, material, and wall thickness are not EPANET fields. Enter surveyed records
              for {network?.city_label || city}. Diameter and length stay with the .inp file.
            </p>
          </div>
        </div>
        <div className="text-right">
          <div className="text-[10px] uppercase tracking-wider text-white/35">High tendency</div>
          <div className="text-2xl font-semibold text-amber-300">
            {liveTendencies?.high_count ?? 0}
          </div>
        </div>
      </div>

      <div className="rounded-xl border border-amber-500/20 bg-amber-500/[0.06] px-4 py-3 text-xs text-amber-100/80 flex items-start gap-2">
        <ShieldAlert size={14} className="mt-0.5 flex-shrink-0" />
        Seeded Cameroon defaults are shown so ranking works immediately. Replace them with
        your CMMS / survey data. Tendency is a relative ranking, not a calendar leak date.
      </div>

      {error && <p className="text-sm text-red-400">{error}</p>}
      {loading && assets.length === 0 && (
        <p className="text-sm text-white/40">Loading pipe register…</p>
      )}

      <div className="rounded-xl border border-white/[0.08] overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-[10px] uppercase tracking-wider text-white/35 border-b border-white/[0.06]">
                <th className="text-left px-3 py-2 font-medium">Pipe</th>
                <th className="text-left px-3 py-2 font-medium">Ø / length</th>
                <th className="text-left px-3 py-2 font-medium">Material</th>
                <th className="text-left px-3 py-2 font-medium">Install year</th>
                <th className="text-left px-3 py-2 font-medium">Wall mm</th>
                <th className="text-left px-3 py-2 font-medium">Notes</th>
                <th className="text-left px-3 py-2 font-medium">Tendency</th>
                <th className="text-left px-3 py-2 font-medium" />
              </tr>
            </thead>
            <tbody>
              {assets.map((row) => {
                const draft = drafts[row.pipe_id]
                const dirty = Boolean(draft)
                return (
                  <tr key={row.pipe_id} className="border-b border-white/[0.04] hover:bg-white/[0.02]">
                    <td className="px-3 py-2 font-mono text-white/80">
                      {row.pipe_id}
                      <div className="text-[10px] text-white/30">
                        {row.start_node} → {row.end_node}
                      </div>
                    </td>
                    <td className="px-3 py-2 text-white/60 font-mono text-xs">
                      {row.diameter_mm ?? '—'} mm
                      <div className="text-[10px] text-white/30">{row.length_m ?? '—'} m</div>
                    </td>
                    <td className="px-3 py-2">
                      <select
                        value={(draft?.material ?? row.material) || 'pvc'}
                        onChange={(e) => setField(row.pipe_id, 'material', e.target.value)}
                        className="bg-[#0a1628] border border-white/10 rounded-md text-xs text-white px-2 py-1"
                      >
                        {MATERIALS.map((item) => (
                          <option key={item.id} value={item.id}>{item.label}</option>
                        ))}
                      </select>
                    </td>
                    <td className="px-3 py-2">
                      <input
                        type="number"
                        min={1950}
                        max={2026}
                        value={draft?.install_year ?? row.install_year ?? ''}
                        onChange={(e) => setField(row.pipe_id, 'install_year', e.target.value)}
                        className="w-20 bg-[#0a1628] border border-white/10 rounded-md text-xs text-white px-2 py-1"
                      />
                    </td>
                    <td className="px-3 py-2">
                      <input
                        type="number"
                        step="0.1"
                        min={1}
                        value={draft?.wall_thickness_mm ?? row.wall_thickness_mm ?? ''}
                        onChange={(e) => setField(row.pipe_id, 'wall_thickness_mm', e.target.value)}
                        className="w-20 bg-[#0a1628] border border-white/10 rounded-md text-xs text-white px-2 py-1"
                      />
                    </td>
                    <td className="px-3 py-2">
                      <input
                        type="text"
                        placeholder="Survey note"
                        value={draft?.notes ?? row.notes ?? ''}
                        onChange={(e) => setField(row.pipe_id, 'notes', e.target.value)}
                        className="w-40 bg-[#0a1628] border border-white/10 rounded-md text-xs text-white px-2 py-1"
                      />
                    </td>
                    <td className="px-3 py-2">
                      <span className={cn(
                        'text-[10px] uppercase tracking-wider px-2 py-1 rounded-full border',
                        getTendencyBandClass(bandByPipe[row.pipe_id])
                      )}>
                        {byPipe[row.pipe_id] != null ? `${byPipe[row.pipe_id].toFixed(0)}%` : '—'}
                        {bandByPipe[row.pipe_id] ? ` · ${bandByPipe[row.pipe_id]}` : ''}
                      </span>
                    </td>
                    <td className="px-3 py-2">
                      <button
                        disabled={!dirty || saving === row.pipe_id}
                        onClick={() => handleSave(row)}
                        className={cn(
                          'inline-flex items-center gap-1 text-[11px] px-2 py-1 rounded-md border transition-colors',
                          dirty
                            ? 'text-cyan-300 border-cyan-500/40 hover:bg-cyan-500/10'
                            : 'text-white/25 border-white/10 cursor-default'
                        )}
                      >
                        <Save size={12} />
                        {saving === row.pipe_id ? 'Saving' : saved === row.pipe_id ? 'Saved' : 'Save'}
                      </button>
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      </div>

      <p className="text-[11px] text-white/35">
        Switch city in Settings, then return here. Map colors update on the next live tick.{' '}
        <Link to="/map" className="text-cyan-400 hover:text-cyan-300">Open leak map</Link>
      </p>
    </div>
  )
}
