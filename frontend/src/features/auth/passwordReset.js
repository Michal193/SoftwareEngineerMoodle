// Story 73: password reset (AB#217 request a link, AB#219 set a new password).
import { SERVICES } from '../../api.js'
import { validPassword, PASSWORD_HINT } from './register.js'

export { validPassword, PASSWORD_HINT }
const UNAVAILABLE = 'שירות איפוס הסיסמה אינו זמין כרגע. נסי שוב מאוחר יותר.'

async function post(path, body, token) {
  let response
  try {
    response = await fetch(`${SERVICES.core}/api/core/auth/password-reset${path}`, {
      method: 'POST', cache: 'no-store',
      headers: { 'Content-Type': 'application/json', ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      body: JSON.stringify(body), signal: AbortSignal.timeout(15000),
    })
  } catch {
    throw new Error(UNAVAILABLE)
  }
  let data = null
  try { data = await response.json() } catch { /* no body */ }
  if (!response.ok) throw new Error(data?.detail || UNAVAILABLE)
  return data.message
}

export const requestReset = email => post('', { email: email.trim() })
export const completeReset = (token, password) => post('/complete', { password }, token)

// Supabase sends the user back with the details in the URL fragment:
//   #access_token=...&type=recovery   (or type=magiclink / signup for an imported user)
//   #error=access_denied&error_code=otp_expired&error_description=...
export function readAuthRedirect(hash = window.location.hash) {
  const params = new URLSearchParams(hash.replace(/^#/, ''))
  const type = params.get('type')
  if (params.get('error_code') || params.get('error')) return { kind: 'error', code: params.get('error_code') || params.get('error') }
  const token = params.get('access_token')
  if (type === 'recovery' && token) return { kind: 'recovery', token }
  // AB#212: an imported user's first link (no password yet) - same screen, "choose a password".
  if (['invite', 'magiclink', 'signup'].includes(type) && token) return { kind: 'invite', token }
  return null
}

// Remove the one-time token from the address bar and history right away.
export function clearAuthRedirect() {
  window.history.replaceState(null, '', window.location.pathname + window.location.search)
}
