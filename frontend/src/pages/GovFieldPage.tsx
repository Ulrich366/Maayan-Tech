/**
 * Read-only live field view for one water utility (oversight, not operator controls).
 */

import { useEffect } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { NetworkMap } from '../components/NetworkMap'
import { StatusIndicator } from '../components/ui/StatusIndicator'
import { useGovLive, useGovUtilities } from '../hooks/useApi'
import { cn, formatFlow, formatPercent, formatPressure, getHealthColor } from '../utils'

export function GovFieldPage() {
  const { slug: slugParam } = useParams()
  const navigate = useNavigate()
  const { fetchUtilities, data: utilitiesData } = useGovUtilities()
  const utilities = utilitiesData?.utilities || []
  const slug = slugParam || utilities[0]?.slug || null
  const { fetchLive, data } = useGovLive(slug)

  useEffect(() => {
    fetchUtilities()
  }, [fetchUtilities])

  useEffect(() => {
    if (!slugParam && utilities[0]?.slug) {
      navigate(`/gov/field/${utilities[0].slug}`, { replace: true })
    }
  }, [slugParam, utilities, navigate])

  useEffect(() => {
    if (!slug) return
    fetchLive(slug)
    const id = setInterval(() => fetchLive(slug), 2000)
    return () => clearInterval(id)
  }, [slug, fetchLive])

  const network = data?.network || null
  const leak = data?.leak_analysis || null
  const tendencies = data?.leak_tendencies || null
  const summary = data?.summary
  const utility = utilities.find((item) => item.slug === slug)

  return (
    <div className="flex flex-col h-full overflow-hidden">
      <div className="px-6 py-3 border-b border-amber-500/10 flex flex-wrap items-center gap-2">
        {utilities.map((item) => (
          <button
            key={item.slug}
            onClick={() => navigate(`/gov/field/${item.slug}`)}
            className={cn(
              'px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors',
              slug === item.slug
                ? 'bg-amber-500/15 text-amber-200 border-amber-500/30'
                : 'text-white/50 border-white/10 hover:text-white/80'
            )}
          >
            {item.name}
          </button>
        ))}
      </div>

      <div className="flex-1 min-h-0 overflow-y-auto p-6 space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="text-lg font-semibold text-white">{utility?.name || slug}</h2>
            <p className="text-xs text-white/40 mt-1">
              {utility?.region} · {utility?.operator_name} · live Maayan field feed
            </p>
          </div>
          <span className="text-[10px] uppercase tracking-wider text-amber-200/70 border border-amber-500/20 rounded-full px-3 py-1">
            Read-only oversight
          </span>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-6 gap-3">
          {[
            { label: 'System health', value: summary?.system_health != null ? `${summary.system_health.toFixed(1)}%` : '—', color: summary?.system_health != null ? getHealthColor(summary.system_health) : undefined },
            { label: 'Field status', value: leak?.detected ? 'Leak detected' : 'Normal', color: leak?.detected ? '#f87171' : '#34d399' },
            { label: 'Flowing points', value: summary ? `${summary.flowing_nodes ?? '—'} / ${summary.node_count ?? '—'}` : '—' },
            { label: 'Unaccounted loss', value: summary ? formatFlow(summary.total_leakage || 0) : '—' },
            { label: 'High-tendency pipes', value: summary?.high_tendency_count != null ? String(summary.high_tendency_count) : (data?.leak_tendencies?.high_count ?? '—') },
            { label: 'Last update', value: data?.updated_at ? new Date(data.updated_at).toLocaleTimeString() : '—' },
          ].map((item) => (
            <div key={item.label} className="rounded-xl border border-white/[0.08] bg-white/[0.03] px-3 py-3">
              <div className="text-[10px] uppercase tracking-wider text-white/35">{item.label}</div>
              <div className="text-sm font-semibold mt-1" style={{ color: item.color || '#fff' }}>{item.value}</div>
            </div>
          ))}
        </div>

        {leak?.detected && (
          <div className="rounded-xl border border-red-500/30 bg-red-500/[0.07] p-4">
            <div className="text-sm font-semibold text-red-300">Official field alert</div>
            <p className="text-sm text-white/70 mt-1">
              {leak.location} · {leak.severity} · probability {formatPercent(leak.probability)} ·
              drop {formatPressure(leak.pressure_drop)} · loss {formatFlow(leak.estimated_flow_loss)}
            </p>
          </div>
        )}

        <div className="grid grid-cols-1 lg:grid-cols-5 gap-4 min-h-[380px]">
          <div className="lg:col-span-3 rounded-xl overflow-hidden border border-white/[0.08] h-[380px]">
            <NetworkMap network={network} leakReport={leak} leakTendencies={tendencies} className="h-full" />
          </div>
          <div className="lg:col-span-2 rounded-xl border border-white/[0.08] p-3 overflow-y-auto max-h-[380px]">
            <div className="text-xs uppercase tracking-wider text-white/35 mb-2">Highest leak tendency</div>
            {(tendencies?.pipes || []).slice(0, 6).map((row) => (
              <div key={row.pipe_id} className="flex items-center justify-between py-1.5 border-b border-white/[0.04]">
                <div>
                  <div className="text-xs text-white/80 font-mono">{row.pipe_id}</div>
                  <div className="text-[10px] text-white/35">
                    {row.material || '—'} · {row.age_years != null ? `${row.age_years} yr` : 'age unknown'}
                  </div>
                </div>
                <div className="text-xs font-mono text-amber-200">{row.tendency_pct.toFixed(0)}%</div>
              </div>
            ))}
            {!tendencies?.pipes?.length && (
              <p className="text-xs text-white/40 py-3">Waiting for tendency ranking…</p>
            )}
            <div className="text-xs uppercase tracking-wider text-white/35 mt-4 mb-2">Junction status</div>
            {(network?.nodes || []).map((node) => (
              <div key={node.id} className="flex items-center justify-between py-1.5 border-b border-white/[0.04]">
                <div className="flex items-center gap-2">
                  <StatusIndicator status={node.status} size="sm" />
                  <div>
                    <div className="text-xs text-white/80">{node.id}</div>
                    <div className="text-[10px] text-white/35">{node.name}</div>
                  </div>
                </div>
                <div className="text-xs font-mono text-white/60">{node.pressure.toFixed(2)} bar</div>
              </div>
            ))}
            {!network && (
              <p className="text-xs text-white/40 py-6">Waiting for live field data…</p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
