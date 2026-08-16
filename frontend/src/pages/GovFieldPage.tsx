/**
 * Read-only live field view for one water utility.
 */

import { useEffect, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { DashboardPage } from './DashboardPage'
import { MapPage } from './MapPage'
import { NetworkPage } from './NetworkPage'
import { PressurePage } from './PressurePage'
import { useGovLive, useGovUtilities } from '../hooks/useApi'
import { cn } from '../utils'

type FieldTab = 'overview' | 'map' | 'network' | 'pressure'

export function GovFieldPage() {
  const { slug: slugParam } = useParams()
  const navigate = useNavigate()
  const { fetchUtilities, data: utilitiesData } = useGovUtilities()
  const utilities = utilitiesData?.utilities || []
  const slug = slugParam || utilities[0]?.slug || null
  const { fetchLive, data } = useGovLive(slug)
  const [tab, setTab] = useState<FieldTab>('overview')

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
  const leakReport = data?.leak_analysis || null

  return (
    <div className="flex flex-col h-full overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-3 px-6 py-3 border-b border-white/[0.06]">
        <div className="flex flex-wrap gap-2">
          {utilities.map((utility) => (
            <button
              key={utility.slug}
              onClick={() => navigate(`/gov/field/${utility.slug}`)}
              className={cn(
                'px-3 py-1.5 rounded-lg text-xs font-medium border transition-colors',
                slug === utility.slug
                  ? 'bg-amber-500/15 text-amber-300 border-amber-500/30'
                  : 'text-white/50 border-white/10 hover:text-white/80'
              )}
            >
              {utility.name}
            </button>
          ))}
        </div>
        <div className="flex gap-1 glass-card p-1">
          {([
            ['overview', 'Overview'],
            ['map', 'Map'],
            ['network', 'Network'],
            ['pressure', 'Pressure'],
          ] as const).map(([id, label]) => (
            <button
              key={id}
              onClick={() => setTab(id)}
              className={cn(
                'px-3 py-1 rounded-md text-[11px] font-medium transition-colors',
                tab === id ? 'bg-amber-500/20 text-amber-200' : 'text-white/40 hover:text-white/70'
              )}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      <div className="flex-1 min-h-0 overflow-hidden">
        {tab === 'overview' && <DashboardPage network={network} leakReport={leakReport} />}
        {tab === 'map' && <MapPage network={network} leakReport={leakReport} />}
        {tab === 'network' && <NetworkPage network={network} leakReport={leakReport} />}
        {tab === 'pressure' && <PressurePage network={network} leakReport={leakReport} />}
      </div>
    </div>
  )
}
