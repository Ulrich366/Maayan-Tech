/**
 * Automatic official reports visible to government officials.
 */

import { useEffect, useState } from 'react'
import { FileText, AlertTriangle, Filter } from 'lucide-react'
import { useGovReports, useGovUtilities } from '../hooks/useApi'
import { Language } from '../types'
import { cn } from '../utils'

export function GovReportsPage() {
  const { fetchUtilities, data: utilitiesData } = useGovUtilities()
  const { fetchReports, data, loading } = useGovReports()
  const [utility, setUtility] = useState('')
  const [language, setLanguage] = useState<Language | ''>('')
  const [reportType, setReportType] = useState<'' | 'incident' | 'ai'>('')
  const [openId, setOpenId] = useState<number | null>(null)

  useEffect(() => {
    fetchUtilities()
  }, [fetchUtilities])

  useEffect(() => {
    fetchReports({
      utility: utility || undefined,
      language: language || undefined,
      report_type: reportType || undefined,
    })
    const id = setInterval(() => {
      fetchReports({
        utility: utility || undefined,
        language: language || undefined,
        report_type: reportType || undefined,
      })
    }, 8000)
    return () => clearInterval(id)
  }, [fetchReports, utility, language, reportType])

  const reports = data?.reports || []

  return (
    <div className="p-6 space-y-5 overflow-y-auto h-full max-w-4xl mx-auto">
      <div className="flex items-center gap-3">
        <div className="p-2.5 rounded-xl bg-amber-500/15 border border-amber-500/20">
          <FileText className="text-amber-400" size={20} />
        </div>
        <div>
          <h1 className="text-lg font-semibold text-white">Official field reports</h1>
          <p className="text-xs text-white/40">
            Incident bulletins and AI hydraulic reports are shared automatically from linked utilities.
          </p>
        </div>
      </div>

      <div className="glass-card p-4 flex flex-wrap gap-3 items-end">
        <Filter size={14} className="text-white/30 mb-2" />
        <label className="text-xs text-white/40">
          Utility
          <select
            value={utility}
            onChange={(e) => setUtility(e.target.value)}
            className="mt-1 block bg-white/[0.04] border border-white/10 rounded-lg px-3 py-2 text-sm text-white"
          >
            <option value="">All utilities</option>
            {(utilitiesData?.utilities || []).map((item) => (
              <option key={item.slug} value={item.slug}>{item.name}</option>
            ))}
          </select>
        </label>
        <label className="text-xs text-white/40">
          Language
          <select
            value={language}
            onChange={(e) => setLanguage(e.target.value as Language | '')}
            className="mt-1 block bg-white/[0.04] border border-white/10 rounded-lg px-3 py-2 text-sm text-white"
          >
            <option value="">Any</option>
            <option value="en">English</option>
            <option value="fr">Français</option>
          </select>
        </label>
        <label className="text-xs text-white/40">
          Type
          <select
            value={reportType}
            onChange={(e) => setReportType(e.target.value as '' | 'incident' | 'ai')}
            className="mt-1 block bg-white/[0.04] border border-white/10 rounded-lg px-3 py-2 text-sm text-white"
          >
            <option value="">All</option>
            <option value="incident">Incident bulletin</option>
            <option value="ai">AI report</option>
          </select>
        </label>
      </div>

      <div className="space-y-3">
        {reports.map((report) => {
          const open = openId === report.id
          return (
            <button
              key={report.id}
              onClick={() => setOpenId(open ? null : report.id)}
              className="w-full text-left glass-card p-4 hover:border-amber-500/20 transition-colors"
            >
              <div className="flex items-start justify-between gap-3">
                <div className="flex items-start gap-3">
                  {report.report_type === 'incident'
                    ? <AlertTriangle className="text-red-400 mt-0.5 flex-shrink-0" size={16} />
                    : <FileText className="text-amber-400 mt-0.5 flex-shrink-0" size={16} />
                  }
                  <div>
                    <div className="text-sm font-semibold text-white">{report.title}</div>
                    <div className="text-[11px] text-white/40 mt-1">
                      {report.utility_slug} · {new Date(report.created_at).toLocaleString()} · {report.language?.toUpperCase()}
                      {report.location ? ` · ${report.location}` : ''}
                    </div>
                  </div>
                </div>
                <span className={cn(
                  'text-[10px] uppercase tracking-wider px-2 py-1 rounded-full border flex-shrink-0',
                  report.report_type === 'incident'
                    ? 'text-red-400 border-red-500/30'
                    : 'text-amber-300 border-amber-500/30'
                )}>
                  {report.report_type}
                </span>
              </div>
              {open && report.body && (
                <pre className="mt-3 whitespace-pre-wrap text-xs text-white/70 font-sans leading-relaxed border-t border-white/[0.06] pt-3">
                  {report.body}
                </pre>
              )}
            </button>
          )
        })}
      </div>

      {!loading && reports.length === 0 && (
        <p className="text-sm text-white/40">
          No official reports yet. Incident bulletins appear automatically when Maayan detects a leak; AI reports appear when a utility operator generates one.
        </p>
      )}
    </div>
  )
}
