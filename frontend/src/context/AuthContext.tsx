import { createContext, useContext, useState, useCallback, useEffect, ReactNode } from 'react'
import { getToken, setToken, clearAuth, getStoredUsername, getStoredRole, AuthRole } from '../lib/auth'
import { getApiBase } from '../lib/apiBase'

const API_BASE = getApiBase()

interface AuthContextValue {
  token: string | null
  username: string | null
  role: AuthRole
  isAuthenticated: boolean
  isLoading: boolean
  login: (username: string, password: string, portal: AuthRole) => Promise<AuthRole>
  logout: () => void
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [token, setTokenState] = useState<string | null>(() => getToken())
  const [username, setUsername] = useState<string | null>(() => getStoredUsername())
  const [role, setRole] = useState<AuthRole>(() => getStoredRole())
  const [isLoading, setIsLoading] = useState(true)

  useEffect(() => {
    setTokenState(getToken())
    setUsername(getStoredUsername())
    setRole(getStoredRole())
    setIsLoading(false)
  }, [])

  const login = useCallback(async (user: string, password: string, portal: AuthRole) => {
    const response = await fetch(`${API_BASE}/auth/login`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: user, password, portal }),
    })

    if (!response.ok) {
      const detail = await response.text()
      throw new Error(detail.includes('Invalid') ? 'Invalid username or password' : 'Login failed')
    }

    const data = await response.json()
    const nextRole: AuthRole = data.role === 'government' ? 'government' : 'operator'
    setToken(data.access_token, data.username, nextRole)
    setTokenState(data.access_token)
    setUsername(data.username)
    setRole(nextRole)
    return nextRole
  }, [])

  const logout = useCallback(() => {
    clearAuth()
    setTokenState(null)
    setUsername(null)
    setRole('operator')
    window.location.href = '/login'
  }, [])

  return (
    <AuthContext.Provider
      value={{
        token,
        username,
        role,
        isAuthenticated: Boolean(token),
        isLoading,
        login,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
