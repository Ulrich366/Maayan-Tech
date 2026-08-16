/**
 * National overview — every linked water utility and live field KPIs.
 */

import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, Activity, Droplets, Radio, MapPin } from 'lucide-react'
import { useGovUtilities } from '../hooks/useApi'
import { MetricCard } from '../components/ui/MetricCard'
import { cn, formatFlow, getHealthColor } from '../utils'

export function GovOverviewPage() {
  const { fetchUtilities, data, loading } = useGovUtilities()

  useEffect(() => {
    fetchUtilities()
    const id = setInterval(fetchUtilities, 4000)
    return () => clearInterval(id)
  }, [fetchUtilities])

  const utilities = data?.utilities || []

  return (
    <div className="p-6 space-y-6 overflow-y-auto h-full">
      <div>
        <h2 className="text-lg font-semibold text-white">National field status</h2>
        <p className="text-xs text-white/40 mt-1">
          Live Maayan data from every water utility linked to the administration. Reports are shared automatically.
        </p>
      </div>

      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <MetricCard
          title="Linked utilities"
          value={data?.count ?? (loading ? '…' : 0)}
          icon={<Radio size={16} />}
          color="#fbbf24"
          subtitle="Registered with Maayan"
        />
        <MetricCard
          title="Live feeds"
          value={data?.live_count ?? 0}
          icon={<Activity size={16} />}
          color="#34d399"
          subtitle="Sending field data now"
        />
        <MetricCard
          title="Active alerts"
          value={data?.alert_count ?? 0}
          icon={<AlertTriangle size={16} />}
          color={(data?.alert_count ?? 0) > 0 ? '#ef4444' : '#10b981'}
          alert={(data?.alert_count ?? 0) > 0}
          subtitle="Utilities with detected leaks"
        />
        <MetricCard
          title="Water loss"
          value={utilities.reduce((sum, u) => sum + (u.live?.total_leakage || 0), 0).toFixed(1)}
          unit="L/s"
          icon={<Droplets size={16} />}
          color="#fb923c"
          subtitle="Combined unaccounted flow"
        />
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
        {utilities.map((utility) => {
          const live = utility.live
          const leak = Boolean(live?.leak_detected)
          const health = live?.system_health ?? null
          return (
            <Link
              key={utility.slug}
              to={`/gov/field/${utility.slug}`}
              className={cn(
                'glass-card p-5 block hover:border-amber-500/30 transition-colors',
                leak && 'border-red-500/30 bg-red-500/[0.04]'
              )}
            >
              <div className="flex items-start justify-between gap-3 mb-3">
                <div>
                  <div className="text-sm font-semibold text-white">{utility.name}</div>
                  <div className="text-[11px] text-white/40 mt-0.5 flex items-center gap-1">
                    <MapPin size={10} />
                    {utility.region || utility.network_label}
                  </div>
                </div>
                <span className={cn(
                  'text-[10px] uppercase tracking-wider px-2 py-1 rounded-full border',
                  leak
                    ? 'text-red-400 border-red-500/30 bg-red-500/10'
                    : live
                      ? 'text-emerald-400 border-emerald-500/30 bg-emerald-500/10'
                      : 'text-white/40 border-white/10'
                )}>
                  {leak ? 'Leak alert' : live ? 'Normal' : 'Waiting'}
                </span>
              </div>

              <div className="grid grid-cols-3 gap-3 text-xs">
                <div>
                  <div className="text-white/30 mb-0.5">Health</div>
                  <div className="font-mono font-semibold" style={{ color: health != null ? getHealthColor(health) : undefined }}>
                    {health != null ? `${health.toFixed(1)}%` : '—'}
                  </div>
                </div>
                <div>
                  <div className="text-white/30 mb-0.5">Flowing points</div>
                  <div className="font-mono text-white/80">
                    {live?.flowing_nodes ?? '—'}
                    {live?.node_count != null ? ` / ${live.node_count}` : ''}
                  </div>
                </div>
                <div>
                  <div className="text-white/30 mb-0.5">Loss</div>
                  <div className="font-mono text-white/80">
                    {live ? formatFlow(live.total_leakage || 0) : '—'}
                  </div>
                </div>
              </div>

              {leak && (
                <p className="text-xs text-red-400 mt-3">
                  {live?.location || 'Leak detected'} · {(live?.severity || '').toString()}
                </p>
              )}
              <p className="text-[10px] text-white/25 mt-3">
                {live?.updated_at ? `Updated ${new Date(live.updated_at).toLocaleTimeString()}` : 'No live packet yet'}
                {utility.operator_name ? ` · ${utility.operator_name}` : ''}
              </p>
            </Link>
          )
        })}
      </div>

      {!loading && utilities.length === 0 && (
        <p className="text-sm text-white/40">No water utilities are linked yet.</p>
      )}
    </div>
  )
}
