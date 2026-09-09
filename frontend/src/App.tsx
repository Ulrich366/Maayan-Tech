import { useState, useCallback } from 'react'
import { BrowserRouter, Routes, Route, useLocation, Outlet } from 'react-router-dom'
import { AnimatePresence, motion } from 'framer-motion'
import { Sidebar } from './components/Sidebar'
import { Header } from './components/Header'
import { GovSidebar } from './components/GovSidebar'
import { ProtectedRoute } from './components/ProtectedRoute'
import { DashboardPage } from './pages/DashboardPage'
import { NetworkPage } from './pages/NetworkPage'
import { MapPage } from './pages/MapPage'
import { PressurePage } from './pages/PressurePage'
import { ReportPage } from './pages/ReportPage'
import { HistoryPage } from './pages/HistoryPage'
import { IoTPage } from './pages/IoTPage'
import { SettingsPage } from './pages/SettingsPage'
import { LoginPage } from './pages/LoginPage'
import { PublicFlowingMapPage } from './pages/PublicFlowingMapPage'
import { GovOverviewPage } from './pages/GovOverviewPage'
import { GovFieldPage } from './pages/GovFieldPage'
import { GovReportsPage } from './pages/GovReportsPage'
import { PipeAssetsPage } from './pages/PipeAssetsPage'
import { useWebSocket } from './hooks/useWebSocket'
import { useAuth } from './context/AuthContext'
import { Scenario, Language } from './types'

const PAGE_TITLES: Record<string, string> = {
  '/':         'Command Center',
  '/network':  'Live Network',
  '/map':      'Leak Map',
  '/pressure': 'Pressure Analytics',
  '/report':   'AI Report',
  '/history':  'Event History',
  '/iot':      'IoT Sensor Nodes',
  '/pipes':    'Pipe Data',
  '/settings': 'Settings',
}

const GOV_TITLES: Record<string, string> = {
  '/gov': 'National Overview',
  '/gov/field': 'Live Field',
  '/gov/reports': 'Official Reports',
}

function DashboardLayout() {
  const location = useLocation()
  const { isAuthenticated } = useAuth()
  const { isConnected, network, leakReport, leakTendencies, sendMessage, connectionAttempt } =
    useWebSocket(isAuthenticated)

  const [scenario, setScenario] = useState<Scenario>('normal')
  const [language, setLanguage] = useState<Language>('en')

  const handleScenarioChange = useCallback((s: Scenario) => {
    setScenario(s)
    sendMessage({ type: 'set_scenario', scenario: s })
  }, [sendMessage])

  const leakCount = leakReport?.detected ? 1 : 0
  const title = PAGE_TITLES[location.pathname] || 'Maayan'

  return (
    <div className="flex h-screen overflow-hidden bg-[#040d1a]">
      <Sidebar />

      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        <Header
          title={title}
          isConnected={isConnected}
          connectionAttempt={connectionAttempt}
          scenario={scenario}
          onScenarioChange={handleScenarioChange}
          lastUpdate={network ? new Date() : null}
          leakCount={leakCount}
          engine={network?.engine}
          city={network?.city}
        />

        <main className="flex-1 overflow-hidden">
          <AnimatePresence mode="wait">
            <motion.div
              key={location.pathname}
              initial={{ opacity: 0, y: 8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              transition={{ duration: 0.2 }}
              className="h-full"
            >
              <Routes location={location}>
                <Route path="/" element={
                  <DashboardPage network={network} leakReport={leakReport} leakTendencies={leakTendencies} />
                } />
                <Route path="/network" element={
                  <NetworkPage network={network} leakReport={leakReport} leakTendencies={leakTendencies} />
                } />
                <Route path="/map" element={
                  <MapPage network={network} leakReport={leakReport} leakTendencies={leakTendencies} />
                } />
                <Route path="/pressure" element={
                  <PressurePage network={network} leakReport={leakReport} />
                } />
                <Route path="/report" element={
                  <ReportPage leakReport={leakReport} />
                } />
                <Route path="/history" element={
                  <HistoryPage />
                } />
                <Route path="/iot" element={
                  <IoTPage />
                } />
                <Route path="/pipes" element={
                  <PipeAssetsPage network={network} leakTendencies={leakTendencies} />
                } />
                <Route path="/settings" element={
                  <SettingsPage
                    currentScenario={scenario}
                    onScenarioChange={handleScenarioChange}
                    language={language}
                    onLanguageChange={setLanguage}
                    network={network}
                  />
                } />
              </Routes>
            </motion.div>
          </AnimatePresence>
        </main>
      </div>
    </div>
  )
}

function GovLayout() {
  const location = useLocation()
  const title = location.pathname.startsWith('/gov/field')
    ? 'Live Field'
    : (GOV_TITLES[location.pathname] || 'National Administration')

  return (
    <div className="flex h-screen overflow-hidden bg-[#07080c]">
      <GovSidebar />
      <div className="flex-1 flex flex-col min-w-0 overflow-hidden">
        <header className="flex items-center justify-between gap-3 px-6 py-4 border-b border-amber-500/15 bg-[#0c0e14]/90 backdrop-blur-sm">
          <div>
            <h1 className="text-lg font-semibold text-white">{title}</h1>
            <p className="text-xs text-amber-200/50 mt-0.5">
              National Water Administration · read-only oversight of linked utilities
            </p>
          </div>
          <span className="text-[10px] uppercase tracking-widest text-amber-300 border border-amber-500/30 rounded-full px-3 py-1 bg-amber-500/10">
            Government portal
          </span>
        </header>
        <main className="flex-1 overflow-hidden">
          <Outlet />
        </main>
      </div>
    </div>
  )
}

export default function App() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<LoginPage />} />
        <Route path="/share/flowing" element={<PublicFlowingMapPage />} />
        <Route
          path="/gov"
          element={
            <ProtectedRoute role="government">
              <GovLayout />
            </ProtectedRoute>
          }
        >
          <Route index element={<GovOverviewPage />} />
          <Route path="field" element={<GovFieldPage />} />
          <Route path="field/:slug" element={<GovFieldPage />} />
          <Route path="reports" element={<GovReportsPage />} />
        </Route>
        <Route
          path="/*"
          element={
            <ProtectedRoute role="operator">
              <DashboardLayout />
            </ProtectedRoute>
          }
        />
      </Routes>
    </BrowserRouter>
  )
}
