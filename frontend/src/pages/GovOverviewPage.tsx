/**
 * National administration overview — all linked utilities, not the operator command center.
 */

import { useEffect } from 'react'
import { Link } from 'react-router-dom'
import { AlertTriangle, Landmark, MapPin, Radio } from 'lucide-react'
import { useGovReports, useGovUtilities } from '../hooks/useApi'
import { cn, formatFlow, getHealthColor } from '../utils'

export function GovOverviewPage() {
  const { fetchUtilities, data, loading } = useGovUtilities()
  const { fetchReports, data: reportsData } = useGovReports()

  useEffect(() => {
    fetchUtilities()
    fetchReports({ })
    const id = setInterval(() => {
      fetchUtilities()
      fetchReports({ })
    }, 5000)
    return () => clearInterval(id)
  }, [fetchUtilities, fetchReports])

  const utilities = data?.utilities || []
  const reports = (reportsData?.reports || []).slice(0, 5)

  return (
    <div className="p-6 space-y-6 overflow-y-auto h-full">
      <div className="rounded-2xl border border-amber-500/20 bg-gradient-to-r from-amber-500/10 to-transparent p-5 flex items-start gap-4">
        <div className="w-11 h-11 rounded-xl bg-amber-500/20 border border-amber-500/30 flex items-center justify-center flex-shrink-0">
          <Landmark className="text-amber-300" size={20} />
        </div>
        <div>
          <h2 className="text-lg font-semibold text-white">National Water Administration</h2>
          <p className="text-sm text-white/55 mt-1 max-w-2xl">
            Oversight of water utilities connected to Maayan. This portal is read-only:
            operators run the network; government officials monitor live field status and official reports.
          </p>
        </div>
      </div>

      <div className="grid grid-cols-3 gap-3">
        {[
          { label: 'Linked utilities', value: data?.count ?? (loading ? '…' : 0) },
          { label: 'Utilities on alert', value: data?.alert_count ?? 0, alert: (data?.alert_count ?? 0) > 0 },
          { label: 'Official reports', value: reportsData?.total ?? 0 },
        ].map((item) => (
          <div key={item.label} className="rounded-xl border border-amber-500/15 bg-white/[0.03] px-4 py-3">
            <div className="text-[10px] uppercase tracking-wider text-amber-200/50">{item.label}</div>
            <div className={cn('text-2xl font-semibold mt-1', item.alert ? 'text-red-400' : 'text-white')}>
              {item.value}
            </div>
          </div>
        ))}
      </div>

      <div className="rounded-xl border border-white/[0.08] overflow-hidden">
        <div className="px-4 py-3 border-b border-white/[0.06] flex items-center gap-2">
          <Radio size={14} className="text-amber-300" />
          <h3 className="text-sm font-semibold text-white">Linked water utilities</h3>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead>
              <tr className="text-[10px] uppercase tracking-wider text-white/35 border-b border-white/[0.06]">
                <th className="text-left px-4 py-2 font-medium">Utility</th>
                <th className="text-left px-4 py-2 font-medium">Region</th>
                <th className="text-left px-4 py-2 font-medium">Status</th>
                <th className="text-left px-4 py-2 font-medium">Health</th>
                <th className="text-left px-4 py-2 font-medium">Flowing</th>
                <th className="text-left px-4 py-2 font-medium">Loss</th>
                <th className="text-left px-4 py-2 font-medium">High tendency</th>
                <th className="text-left px-4 py-2 font-medium">Updated</th>
              </tr>
            </thead>
            <tbody>
              {utilities.map((utility) => {
                const live = utility.live
                const leak = Boolean(live?.leak_detected)
                const health = live?.system_health
                return (
                  <tr key={utility.slug} className="border-b border-white/[0.04] hover:bg-white/[0.03]">
                    <td className="px-4 py-3">
                      <Link to={`/gov/field/${utility.slug}`} className="text-amber-200 hover:text-amber-100 font-medium">
                        {utility.name}
                      </Link>
                      <div className="text-[11px] text-white/35">{utility.operator_name}</div>
                    </td>
                    <td className="px-4 py-3 text-white/60">
                      <span className="inline-flex items-center gap-1">
                        <MapPin size={11} /> {utility.region || '—'}
                      </span>
                    </td>
                    <td className="px-4 py-3">
                      <span className={cn(
                        'text-[10px] uppercase tracking-wider px-2 py-1 rounded-full border',
                        leak ? 'text-red-400 border-red-500/30' : live ? 'text-emerald-400 border-emerald-500/30' : 'text-white/40 border-white/10'
                      )}>
                        {leak ? 'Leak alert' : live ? 'Normal' : 'Waiting'}
                      </span>
                    </td>
                    <td className="px-4 py-3 font-mono" style={{ color: health != null ? getHealthColor(health) : undefined }}>
                      {health != null ? `${health.toFixed(1)}%` : '—'}
                    </td>
                    <td className="px-4 py-3 font-mono text-white/70">
                      {live?.flowing_nodes ?? '—'}{live?.node_count != null ? ` / ${live.node_count}` : ''}
                    </td>
                    <td className="px-4 py-3 font-mono text-white/70">
                      {live ? formatFlow(live.total_leakage || 0) : '—'}
                    </td>
                    <td className="px-4 py-3 font-mono text-amber-200/80">
                      {live?.high_tendency_count ?? '—'}
                      {live?.top_tendency_pipe ? ` · ${live.top_tendency_pipe}` : ''}
                    </td>
                    <td className="px-4 py-3 text-white/40 text-xs">
                      {live?.updated_at ? new Date(live.updated_at).toLocaleTimeString() : '—'}
                    </td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
        {!loading && utilities.length === 0 && (
          <p className="px-4 py-6 text-sm text-white/40">No water utilities are linked yet.</p>
        )}
      </div>

      <div className="rounded-xl border border-white/[0.08] overflow-hidden">
        <div className="px-4 py-3 border-b border-white/[0.06] flex items-center justify-between">
          <div className="flex items-center gap-2">
            <AlertTriangle size={14} className="text-amber-300" />
            <h3 className="text-sm font-semibold text-white">Latest official reports</h3>
          </div>
          <Link to="/gov/reports" className="text-xs text-amber-300 hover:text-amber-200">View all</Link>
        </div>
        <div className="divide-y divide-white/[0.05]">
          {reports.map((report) => (
            <Link key={report.id} to="/gov/reports" className="block px-4 py-3 hover:bg-white/[0.03]">
              <div className="text-sm text-white/85">{report.title}</div>
              <div className="text-[11px] text-white/35 mt-1">
                {report.utility_slug} · {new Date(report.created_at).toLocaleString()} · {report.report_type}
              </div>
            </Link>
          ))}
          {reports.length === 0 && (
            <p className="px-4 py-6 text-sm text-white/40">
              No official reports yet. Incident bulletins appear automatically when a utility has a leak.
            </p>
          )}
        </div>
      </div>
    </div>
  )
}
