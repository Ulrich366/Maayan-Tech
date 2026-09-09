/**
 * Leak Map — geographic view of the live EPANET network and leak pin.
 */

import { NetworkMap } from '../components/NetworkMap'
import { LeakAlert } from '../components/LeakAlert'
import { NetworkSnapshot, LeakReport, LeakTendencies } from '../types'

interface MapPageProps {
  network: NetworkSnapshot | null
  leakReport: LeakReport | null
  leakTendencies?: LeakTendencies | null
}

export function MapPage({ network, leakReport, leakTendencies }: MapPageProps) {
  return (
    <div className="flex flex-col h-full overflow-hidden">
      {leakReport && (
        <div className="px-4 pt-4">
          <LeakAlert report={leakReport} />
        </div>
      )}
      <div className="flex-1 p-4 min-h-0">
        <NetworkMap network={network} leakReport={leakReport} leakTendencies={leakTendencies} className="h-full" />
      </div>
    </div>
  )
}
