// ============================================================
// Maayan TypeScript Type Definitions
// ============================================================

export type NodeStatus = 'normal' | 'warning' | 'leak' | 'burst' | 'offline'
export type Scenario = 'normal' | 'small' | 'medium' | 'burst'
export type AlertLevel = 'green' | 'yellow' | 'orange' | 'red'
export type Severity = 'none' | 'low' | 'medium' | 'high' | 'burst'
export type Language = 'en' | 'fr'

// ── Network ──────────────────────────────────────────────────────────────────

export interface NodeState {
  id: string
  name: string
  pressure: number
  head: number
  demand: number
  elevation: number
  x: number
  y: number
  status: NodeStatus
  is_anomaly: boolean
  pressure_baseline: number
  pressure_drop: number
  lat?: number | null
  lng?: number | null
  has_sensor?: boolean
  online?: boolean | null
  firebase_id?: string | null
  fault?: number | null
  cfg_ok?: boolean | null
  voltage?: number | null
  live_at?: number | null
}

export interface PipeState {
  id: string
  start_node: string
  end_node: string
  flow: number
  velocity: number
  headloss: number
  length: number
  diameter: number
  status: 'normal' | 'warning' | 'leak' | 'burst'
}

export interface InfrastructureNode {
  id: string
  label: string
  x: number
  y: number
  type: 'reservoir' | 'tank'
  lat?: number | null
  lng?: number | null
}

export interface NetworkSnapshot {
  timestamp: number
  scenario: Scenario
  engine: 'epanet' | 'synthetic' | 'firebase'
  city: string
  city_label: string
  title: string
  infrastructure: InfrastructureNode[]
  nodes: NodeState[]
  pipes: PipeState[]
  total_demand: number
  total_leakage: number
  system_health: number
  simulation_time: number
  map_center?: { lat: number; lng: number } | null
}

// ── Networks (simulated cities) ───────────────────────────────────────────────

export interface NetworkOption {
  id: string
  label: string
  inp_file: string
}

export interface NetworkListResponse {
  active: string
  networks: NetworkOption[]
}

// ── Leak Detection ────────────────────────────────────────────────────────────

export type TendencyBand = 'watch' | 'elevated' | 'high' | 'critical'

export interface PipeAsset {
  city: string
  pipe_id: string
  start_node: string | null
  end_node: string | null
  length_m: number | null
  diameter_mm: number | null
  material: string | null
  install_year: number | null
  wall_thickness_mm: number | null
  notes: string | null
  source: string | null
  attention_logged_at: string | null
  updated_at: string | null
  age_years: number | null
}

export interface PipeTendency {
  pipe_id: string
  city: string
  start_node?: string
  end_node?: string
  diameter_mm?: number
  material?: string | null
  install_year?: number | null
  age_years?: number | null
  wall_thickness_mm?: number | null
  expected_thickness_mm?: number
  condition_score: number
  hydraulic_score: number
  tendency_pct: number
  band: TendencyBand
  attention_logged_at?: string | null
  confirmed_leak: boolean
}

export interface LeakTendencies {
  city: string
  pipe_count: number
  high_count: number
  critical_count: number
  top_pipe_id: string | null
  pipes: PipeTendency[]
  scored_at?: string
  note?: string
}

export interface LeakReport {
  detected: boolean
  location: string
  node_id: string | null
  pipe_id: string | null
  probability: number
  severity: Severity
  pressure_drop: number
  estimated_flow_loss: number
  affected_nodes: string[]
  confidence: number
  detection_method: string
  timestamp: string
  alert_level: AlertLevel
  latitude?: number | null
  longitude?: number | null
  geo_source?: string
  trend_slope?: number
  spatial_coherence?: number
}

// ── WebSocket Messages ────────────────────────────────────────────────────────

export interface WsMessage {
  type: 'network_update' | 'connected' | 'heartbeat' | 'scenario_changed' | 'network_changed' | 'error'
  tick?: number
  timestamp?: number
  network?: NetworkSnapshot
  leak_analysis?: LeakReport
  leak_tendencies?: LeakTendencies
  system?: SystemStatus
  message?: string
  scenario?: string
  city?: string
  success?: boolean
}

export interface SystemStatus {
  health: number
  scenario: Scenario
  total_demand: number
  total_leakage: number
}

// ── Reports ───────────────────────────────────────────────────────────────────

export interface ReportResponse {
  report: string
  language: Language
  provider: 'groq' | 'openai' | 'template'
  leak_data: LeakReport
  generated_at: string
}

// ── History ───────────────────────────────────────────────────────────────────

export interface HistoryEvent extends LeakReport {
  recorded_at: string
}

export interface HistoryResponse {
  total: number
  events: HistoryEvent[]
}

// ── IoT Nodes (Phase 2) ───────────────────────────────────────────────────────

export interface IoTNode {
  node_id: string
  name: string
  device_type: 'simulated' | 'esp32' | 'lora'
  battery_level: number
  rssi: number
  pressure: number
  status: NodeStatus
  last_seen: string
  firmware_version: string
  latitude: number | null
  longitude: number | null
}

// ── UI State ──────────────────────────────────────────────────────────────────

export interface DashboardState {
  network: NetworkSnapshot | null
  leakReport: LeakReport | null
  isConnected: boolean
  scenario: Scenario
  lastUpdate: Date | null
  history: HistoryEvent[]
}

export interface PressureDataPoint {
  time: string
  [nodeId: string]: string | number
}

// ── Government administration portal ──────────────────────────────────────────

export interface GovUtilityLiveSummary {
  updated_at?: string
  source?: string
  system_health?: number
  total_leakage?: number
  total_demand?: number
  leak_detected?: boolean
  severity?: string
  location?: string
  probability?: number
  alert_level?: string
  node_count?: number
  leaking_nodes?: number
  warning_nodes?: number
  flowing_nodes?: number
  high_tendency_count?: number
  critical_tendency_count?: number
  top_tendency_pipe?: string | null
  scenario?: Scenario
  city?: string
  city_label?: string
  engine?: 'epanet' | 'synthetic' | 'firebase'
}

export interface GovUtility {
  id: number
  slug: string
  name: string
  city: string
  region: string | null
  operator_name: string | null
  is_active: boolean
  network_label: string
  live: GovUtilityLiveSummary | null
}

export interface GovUtilitiesResponse {
  count: number
  live_count: number
  alert_count: number
  utilities: GovUtility[]
}

export interface GovLiveResponse {
  utility: GovUtility
  city: string
  updated_at: string
  source: string
  network: NetworkSnapshot
  leak_analysis: LeakReport
  leak_tendencies?: LeakTendencies
  summary: GovUtilityLiveSummary
}

export interface OfficialReport {
  id: number
  utility_slug: string
  created_at: string
  report_type: 'incident' | 'ai'
  title: string
  body: string | null
  language: Language
  severity: string | null
  location: string | null
  leak_data: LeakReport | null
  kpis: Record<string, unknown> | null
}

export interface OfficialReportsResponse {
  total: number
  reports: OfficialReport[]
}
