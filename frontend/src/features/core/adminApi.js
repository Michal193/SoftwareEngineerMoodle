// Admin API calls (AB#205, AB#209, AB#212, AB#256). Every call sends the admin's token.
// A 403 with the code ACCOUNT_INACTIVE means the CURRENT user was deactivated (AB#215).
// The code is read from the body: the browser hides custom headers of another origin.
import { SERVICES } from '../../api.js'
import { NO_PERMISSION } from '../../noPermission.js'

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
  let data = null
  try { data = await response.json() } catch { /* no body */ }
  if (response.status === 403 && data?.detail?.code === 'ACCOUNT_INACTIVE') {
    throw new SessionEndedError(data.detail.message)
  }
  if (response.status === 403) throw new Error(NO_PERMISSION)
  if (!response.ok) throw new Error(typeof data?.detail === 'string' ? data.detail : 'הפעולה נכשלה')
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
// status: 'active' or 'inactive'
export const setStatus = (session, userId, status) => call(`/users/${encodeURIComponent(userId)}/status`, session, {
  method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ status }),
})
