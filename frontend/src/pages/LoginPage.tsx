import { useState, FormEvent } from 'react'
import { useNavigate, useLocation } from 'react-router-dom'
import { motion } from 'framer-motion'
import { Droplets, Lock, User, AlertCircle, Landmark, Building2 } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { AuthRole } from '../lib/auth'
import { cn } from '../utils'

export function LoginPage() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const from = (location.state as { from?: { pathname: string } })?.from?.pathname || '/'
  const defaultPortal: AuthRole = from.startsWith('/gov') ? 'government' : 'operator'

  const [portal, setPortal] = useState<AuthRole>(defaultPortal)
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    setError(null)
    setLoading(true)
    try {
      const role = await login(username, password, portal)
      if (role === 'government') {
        navigate(from.startsWith('/gov') ? from : '/gov', { replace: true })
      } else {
        navigate(from.startsWith('/gov') ? '/' : from, { replace: true })
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed')
    } finally {
      setLoading(false)
    }
  }

  const isGov = portal === 'government'

  return (
    <div className="min-h-screen bg-[#040d1a] flex items-center justify-center p-4 relative overflow-hidden">
      <div
        className="absolute inset-0 opacity-[0.03]"
        style={{
          backgroundImage:
            'linear-gradient(rgba(34,211,238,0.5) 1px, transparent 1px), linear-gradient(90deg, rgba(34,211,238,0.5) 1px, transparent 1px)',
          backgroundSize: '48px 48px',
        }}
      />
      <div className={cn(
        'absolute top-1/4 left-1/2 -translate-x-1/2 w-[600px] h-[300px] rounded-full blur-[120px]',
        isGov ? 'bg-amber-500/10' : 'bg-cyan-500/10'
      )} />

      <motion.div
        initial={{ opacity: 0, y: 20 }}
        animate={{ opacity: 1, y: 0 }}
        transition={{ duration: 0.4 }}
        className="relative w-full max-w-md"
      >
        <div className="text-center mb-8">
          <div className={cn(
            'inline-flex items-center justify-center w-14 h-14 rounded-2xl mb-4 shadow-lg',
            isGov
              ? 'bg-gradient-to-br from-amber-400 to-yellow-600 shadow-amber-500/20'
              : 'bg-gradient-to-br from-cyan-400 to-blue-500 shadow-cyan-500/20'
          )}>
            {isGov
              ? <Landmark className="w-7 h-7 text-white" />
              : <Droplets className="w-7 h-7 text-white" />
            }
          </div>
          <h1 className="text-2xl font-bold text-white tracking-wide">MAAYAN</h1>
          <p className="text-sm text-white/40 mt-1">
            {isGov ? 'National Water Administration' : 'Water Intelligence Platform'}
          </p>
        </div>

        <div className="bg-[#060f21]/80 backdrop-blur-xl border border-white/[0.08] rounded-2xl p-8 shadow-2xl">
          <div className="grid grid-cols-2 gap-2 mb-6 p-1 rounded-xl bg-white/[0.03] border border-white/[0.06]">
            <button
              type="button"
              onClick={() => setPortal('operator')}
              className={cn(
                'flex items-center justify-center gap-1.5 py-2 rounded-lg text-xs font-medium transition-all',
                portal === 'operator'
                  ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/30'
                  : 'text-white/40 hover:text-white/70'
              )}
            >
              <Building2 size={13} />
              Water Utility
            </button>
            <button
              type="button"
              onClick={() => setPortal('government')}
              className={cn(
                'flex items-center justify-center gap-1.5 py-2 rounded-lg text-xs font-medium transition-all',
                portal === 'government'
                  ? 'bg-amber-500/20 text-amber-300 border border-amber-500/30'
                  : 'text-white/40 hover:text-white/70'
              )}
            >
              <Landmark size={13} />
              Administration
            </button>
          </div>

          <div className="flex items-center gap-2 mb-6">
            <Lock className={cn('w-4 h-4', isGov ? 'text-amber-400' : 'text-cyan-400')} />
            <h2 className="text-sm font-medium text-white/80">
              {isGov ? 'Government official access' : 'Utility operator access'}
            </h2>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            <div>
              <label htmlFor="username" className="block text-xs text-white/50 mb-1.5 uppercase tracking-wider">
                Username
              </label>
              <div className="relative">
                <User className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-white/30" />
                <input
                  id="username"
                  type="text"
                  value={username}
                  onChange={(e) => setUsername(e.target.value)}
                  className={cn(
                    'w-full bg-white/[0.04] border border-white/[0.08] rounded-lg pl-10 pr-4 py-2.5 text-sm text-white placeholder:text-white/25 focus:outline-none focus:ring-1 transition-colors',
                    isGov ? 'focus:border-amber-400/50 focus:ring-amber-400/20' : 'focus:border-cyan-400/50 focus:ring-cyan-400/20'
                  )}
                  placeholder="Enter username"
                  autoComplete="username"
                  required
                />
              </div>
            </div>

            <div>
              <label htmlFor="password" className="block text-xs text-white/50 mb-1.5 uppercase tracking-wider">
                Password
              </label>
              <div className="relative">
                <Lock className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-white/30" />
                <input
                  id="password"
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className={cn(
                    'w-full bg-white/[0.04] border border-white/[0.08] rounded-lg pl-10 pr-4 py-2.5 text-sm text-white placeholder:text-white/25 focus:outline-none focus:ring-1 transition-colors',
                    isGov ? 'focus:border-amber-400/50 focus:ring-amber-400/20' : 'focus:border-cyan-400/50 focus:ring-cyan-400/20'
                  )}
                  placeholder="Enter password"
                  autoComplete="current-password"
                  required
                />
              </div>
            </div>

            {error && (
              <motion.div
                initial={{ opacity: 0, y: -4 }}
                animate={{ opacity: 1, y: 0 }}
                className="flex items-center gap-2 text-red-400 text-xs bg-red-400/10 border border-red-400/20 rounded-lg px-3 py-2"
              >
                <AlertCircle className="w-3.5 h-3.5 flex-shrink-0" />
                {error}
              </motion.div>
            )}

            <button
              type="submit"
              disabled={loading}
              className={cn(
                'w-full disabled:opacity-50 disabled:cursor-not-allowed text-white text-sm font-medium py-2.5 rounded-lg transition-all shadow-lg',
                isGov
                  ? 'bg-gradient-to-r from-amber-500 to-yellow-600 hover:from-amber-400 hover:to-yellow-500 shadow-amber-500/20'
                  : 'bg-gradient-to-r from-cyan-500 to-blue-500 hover:from-cyan-400 hover:to-blue-400 shadow-cyan-500/20'
              )}
            >
              {loading ? 'Signing in…' : isGov ? 'Enter administration portal' : 'Sign In'}
            </button>
          </form>
        </div>

        <p className="text-center text-[10px] text-white/25 mt-6">
          Maayan © 2026 — Authorized personnel only
        </p>
      </motion.div>
    </div>
  )
}
