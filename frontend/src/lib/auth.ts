/**
 * Auth token storage and helpers.
 */

const TOKEN_KEY = 'maayan_auth_token'
const USER_KEY = 'maayan_auth_user'
const ROLE_KEY = 'maayan_auth_role'

export type AuthRole = 'operator' | 'government'

export function getToken(): string | null {
  return localStorage.getItem(TOKEN_KEY)
}

export function setToken(token: string, username: string, role: AuthRole = 'operator'): void {
  localStorage.setItem(TOKEN_KEY, token)
  localStorage.setItem(USER_KEY, username)
  localStorage.setItem(ROLE_KEY, role)
}

export function clearAuth(): void {
  localStorage.removeItem(TOKEN_KEY)
  localStorage.removeItem(USER_KEY)
  localStorage.removeItem(ROLE_KEY)
}

export function getStoredUsername(): string | null {
  return localStorage.getItem(USER_KEY)
}

export function getStoredRole(): AuthRole {
  const stored = localStorage.getItem(ROLE_KEY)
  if (stored === 'government' || stored === 'operator') {
    return stored
  }
  return roleFromToken(getToken()) || 'operator'
}

export function roleFromToken(token: string | null): AuthRole | null {
  if (!token) return null
  try {
    const payload = JSON.parse(atob(token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/')))
    return payload.role === 'government' ? 'government' : 'operator'
  } catch {
    return null
  }
}

export function isAuthenticated(): boolean {
  return Boolean(getToken())
}
