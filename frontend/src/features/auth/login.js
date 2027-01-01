import { PENDING_2FA, readPendingChallenge } from './twoFactor.js'

export const INVALID_CREDENTIALS = 'שם משתמש או סיסמה שגויים'
export const UNAVAILABLE = 'שירות ההתחברות אינו זמין כרגע. נסו שוב מאוחר יותר.'

export async function login(baseUrl, username, password, fetcher = fetch, signal) {
  let response
  try {
    response = await fetcher(`${baseUrl}/api/core/auth/login`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ username: username.trim(), password }),
      signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(10000)]) : AbortSignal.timeout(10000), cache: 'no-store',
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new Error(UNAVAILABLE)
  }
  if ([401, 403].includes(response.status)) {
    const data = await response.json().catch(() => null)
    if (data?.detail?.code === 'ACCOUNT_INACTIVE') {
      throw new Error('חשבונך הושבת. יש לפנות למזכירות.')
    }
    if (response.status === 403 && data?.detail?.code === 'ROLE_NOT_ASSIGNED') {
      throw new Error('טרם הוגדר תפקיד לחשבון. יש לפנות למנהל המערכת.')
    }
  }
  if ([401, 403].includes(response.status)) throw new Error(INVALID_CREDENTIALS)
  if (!response.ok) throw new Error(UNAVAILABLE)
  let session
  try { session = await response.json() } catch { throw new Error(UNAVAILABLE) }
  if (session?.status === PENDING_2FA) return readPendingChallenge(session)
  return requireSession(session)
}

export function requireSession(session) {
  if (!session || session.status === PENDING_2FA || typeof session.access_token !== 'string' || !session.access_token ||
      session.token_type !== 'bearer' || !Number.isFinite(session.expires_in) || session.expires_in <= 0 ||
      typeof session.user?.id !== 'string' || !session.user.id ||
      typeof session.user.username !== 'string' || !session.user.username ||
      !['student', 'lecturer', 'teaching_assistant', 'admin'].includes(session.user.role)) {
    throw new Error(UNAVAILABLE)
  }
  return session
}
