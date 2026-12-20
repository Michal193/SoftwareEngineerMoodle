// Admin API calls (AB#205, AB#209, AB#212). Every call sends the admin's token.
// A 403 with X-Account-Status: blocked means the CURRENT user was blocked (AB#215).
import { SERVICES } from '../../api.js'

export class SessionEndedError extends Error {}

async function call(path, session, options = {}) {
  let response
  try {
    response = await fetch(`${SERVICES.core}/api/core/admin${path}`, {
      ...options,
      headers: { Authorization: `Bearer ${session.access_token}`, ...(options.headers || {}) },
      cache: 'no-store',
    })
  } catch {
    throw new Error('השרת אינו זמין כרגע. נסי שוב מאוחר יותר.')
  }
  if (response.status === 401) throw new SessionEndedError('ההתחברות הסתיימה. יש להתחבר מחדש.')
  if (response.status === 403 && response.headers.get('X-Account-Status') === 'blocked') {
    throw new SessionEndedError('החשבון חסום. לפרטים יש לפנות למנהל המערכת.')
  }
  let data = null
  try { data = await response.json() } catch { /* no body */ }
  if (!response.ok) throw new Error(data?.detail || 'הפעולה נכשלה')
  return data
}

function withFile(file) {
  const body = new FormData()
  body.append('file', file)
  return { method: 'POST', body }
}

export const previewImport = (session, file) => call('/users/import/preview', session, withFile(file))
export const runImport = (session, file) => call('/users/import', session, withFile(file))
export const searchUsers = (session, q) => call(`/users?q=${encodeURIComponent(q)}`, session)
export const setBlocked = (session, userId, blocked) => call(`/users/${encodeURIComponent(userId)}/status`, session, {
  method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ blocked }),
})
