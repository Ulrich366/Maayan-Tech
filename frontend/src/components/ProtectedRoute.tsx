import { Navigate, useLocation } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { AuthRole, getStoredRole } from '../lib/auth'

interface ProtectedRouteProps {
  children: React.ReactNode
  role?: AuthRole
}

export function ProtectedRoute({ children, role }: ProtectedRouteProps) {
  const { isAuthenticated, isLoading, role: userRole } = useAuth()
  const location = useLocation()
  const effectiveRole = getStoredRole() || userRole

  if (isLoading) {
    return (
      <div className="min-h-screen bg-[#040d1a] flex items-center justify-center">
        <div className="w-8 h-8 border-2 border-cyan-400/30 border-t-cyan-400 rounded-full animate-spin" />
      </div>
    )
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" state={{ from: location }} replace />
  }

  if (role && effectiveRole !== role) {
    return <Navigate to={effectiveRole === 'government' ? '/gov' : '/'} replace />
  }

  if (effectiveRole === 'government' && !location.pathname.startsWith('/gov')) {
    return <Navigate to="/gov" replace />
  }

  if (effectiveRole === 'operator' && location.pathname.startsWith('/gov')) {
    return <Navigate to="/" replace />
  }

  return <>{children}</>
}
