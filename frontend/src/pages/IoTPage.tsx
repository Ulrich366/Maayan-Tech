/**
 * IoT Nodes Page — live MECITECH Firebase pressure sensors.
 */

import { useEffect } from 'react'
import { motion } from 'framer-motion'
import { Wifi, Clock, Cpu, Radio, Gauge, Activity, AlertTriangle } from 'lucide-react'
import { useIoTNodes } from '../hooks/useApi'
import { StatusIndicator } from '../components/ui/StatusIndicator'
import { NodeStatus } from '../types'
import { cn } from '../utils'

export function IoTPage() {
  const { fetchNodes, nodes, liveCount, gateway, loading } = useIoTNodes()

  useEffect(() => {
    fetchNodes()
    const interval = setInterval(fetchNodes, 5000)
    return () => clearInterval(interval)
  }, [])

  const gatewayOnline = Boolean(gateway?.online)

  return (
    <div className="p-6 space-y-6 overflow-y-auto h-full">

      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <div className="p-2.5 rounded-xl bg-violet-500/15 border border-violet-500/20">
            <Wifi className="text-violet-400" size={20} />
          </div>
          <div>
            <h1 className="text-lg font-semibold text-white">IoT Sensor Nodes</h1>
            <p className="text-xs text-white/40">Live MECITECH Firebase Realtime Database · network/01</p>
          </div>
        </div>

        <div className={cn(
          'flex items-center gap-2 px-3 py-1.5 rounded-full border',
          liveCount > 0
            ? 'bg-emerald-500/10 border-emerald-500/20'
            : 'bg-amber-500/10 border-amber-500/20'
        )}>
          <Radio size={12} className={liveCount > 0 ? 'text-emerald-400' : 'text-amber-400'} />
          <span className={cn('text-xs font-medium', liveCount > 0 ? 'text-emerald-400' : 'text-amber-400')}>
            {liveCount > 0
              ? `${liveCount} live node${liveCount === 1 ? '' : 's'}`
              : 'No live sensors'}
          </span>
        </div>
      </div>

      <div className={cn(
        'glass-card p-4 border',
        gatewayOnline ? 'border-emerald-500/20 bg-emerald-500/[0.04]' : 'border-amber-500/20 bg-amber-500/[0.04]'
      )}>
        <div className="flex gap-3">
          <Activity className={gatewayOnline ? 'text-emerald-400' : 'text-amber-400'} size={16} />
          <div>
            <p className={cn('text-sm font-medium', gatewayOnline ? 'text-emerald-400' : 'text-amber-400')}>
              Gateway {gatewayOnline ? 'online' : 'offline'}
            </p>
            <p className="text-xs text-white/40 mt-1">
              Nodes are shown live only when the gateway lastSeen is under 3 minutes old
              and each transducer reports online. Simulated battery/RSSI cards are disabled.
            </p>
          </div>
        </div>
      </div>

      {loading && nodes.length === 0 ? (
        <div className="text-center text-white/30 py-8">
          <div className="w-8 h-8 border-2 border-violet-500/30 border-t-violet-400 rounded-full animate-spin mx-auto mb-3" />
          Loading live sensors...
        </div>
      ) : nodes.length === 0 ? (
        <div className="glass-card p-8 text-center text-white/40 text-sm">
          No Firebase nodes in /network/01. Waiting for the gateway to publish live readings.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
          {(nodes as IoTNodeData[]).map((node, i) => (
            <NodeCard key={node.node_id} node={node} index={i} />
          ))}
        </div>
      )}
    </div>
  )
}

interface IoTNodeData {
  node_id: string
  firebase_id?: string
  name: string
  device_type: string
  pressure: number
  voltage?: number | null
  status: NodeStatus
  last_seen: string
  cfg_ok?: boolean | null
  fault?: number | null
  online?: boolean
  is_live?: boolean
}

function NodeCard({ node, index }: { node: IoTNodeData; index: number }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 20 }}
      animate={{ opacity: 1, y: 0 }}
      transition={{ delay: index * 0.05 }}
      className={cn(
        'glass-card p-4 border transition-all hover:border-white/[0.12]',
        node.fault
          ? 'border-amber-500/30 bg-amber-500/[0.04]'
          : node.status === 'leak' || node.status === 'burst'
            ? 'border-red-500/30 bg-red-500/[0.04]'
            : 'border-white/[0.08]'
      )}
    >
      <div className="flex items-center justify-between mb-3">
        <div className="flex items-center gap-2">
          <StatusIndicator status={node.status} size="sm" />
          <div>
            <div className="text-sm font-semibold text-white">{node.node_id}</div>
            <div className="text-xs text-white/40">{node.name}</div>
          </div>
        </div>
        <span className="text-[10px] px-2 py-0.5 rounded-full bg-white/[0.06] border border-white/10 text-white/40 font-mono">
          {node.firebase_id || node.device_type}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-2 mb-3">
        <Metric
          icon={<Gauge size={11} />}
          label="Pressure"
          value={node.is_live ? `${node.pressure.toFixed(3)} bar` : 'offline'}
          color="text-cyan-400"
        />
        <Metric
          icon={<Activity size={11} />}
          label="Supply"
          value={node.voltage != null ? `${node.voltage.toFixed(2)} V` : '—'}
          color="text-emerald-400"
        />
        <Metric
          icon={<Cpu size={11} />}
          label="Config"
          value={node.cfg_ok == null ? '—' : node.cfg_ok ? 'OK' : 'Pending'}
          color={node.cfg_ok === false ? 'text-amber-400' : 'text-white/50'}
        />
        <Metric
          icon={<AlertTriangle size={11} />}
          label="Fault"
          value={node.fault ? String(node.fault) : 'None'}
          color={node.fault ? 'text-amber-400' : 'text-white/50'}
        />
      </div>

      <div className="flex items-center gap-1.5 text-[10px] text-white/25">
        <Clock size={10} />
        Last seen: {node.last_seen ? new Date(node.last_seen).toLocaleString() : 'never'}
      </div>
    </motion.div>
  )
}

function Metric({ icon, label, value, color }: { icon: React.ReactNode; label: string; value: string; color: string }) {
  return (
    <div className="bg-white/[0.03] rounded-lg px-2.5 py-2">
      <div className={cn('flex items-center gap-1 text-[10px] mb-0.5', color)}>
        {icon}
        <span className="text-white/30">{label}</span>
      </div>
      <div className={cn('text-xs font-mono font-medium', color)}>{value}</div>
    </div>
  )
}
