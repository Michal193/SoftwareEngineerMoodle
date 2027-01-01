export const PENDING_2FA = 'PENDING_2FA'
export const OTP_UNAVAILABLE = 'שירות האימות אינו זמין כרגע. נסו שוב מאוחר יותר.'
// AB#254: the one text for an inactive account, at login and in the 2FA steps (AB#245).
export const INACTIVE = 'חשבונך הושבת זמנית ולא ניתן להתחבר כעת למערכת. לפרטים והפעלה מחדש יש לפנות למנהל המערכת.'

const errors = {
  OTP_INVALID: 'קוד האימות שגוי. בדקו את הקוד ונסו שוב.',
  OTP_EXPIRED: 'תוקף קוד האימות פג. חזרו והתחילו את התהליך מחדש.',
  OTP_TOO_MANY_ATTEMPTS: 'הגעתם למספר הניסיונות המרבי. התחילו את התהליך מחדש.',
  ACCOUNT_INACTIVE: INACTIVE,
  OTP_REQUIRED: 'נדרש אימות דו־שלבי לפני ביצוע פעולה זו.',
  OTP_FORBIDDEN: 'אין הרשאה לבצע פעולה זו.',
  OTP_COOLDOWN: 'יש להמתין לפני בקשת קוד נוסף.',
}

export function readPendingChallenge(value) {
  if (value?.status !== PENDING_2FA || typeof value.challenge_id !== 'string' ||
      !value.challenge_id || 'access_token' in value || 'refresh_token' in value) {
    throw new Error(OTP_UNAVAILABLE)
  }
  return {
    status: PENDING_2FA,
    challenge_id: value.challenge_id,
    retry_after_seconds: Number.isFinite(value.retry_after_seconds)
      ? Math.max(0, value.retry_after_seconds) : 0,
  }
}

export async function twoFactorRequest(baseUrl, path, { token, body, method = 'POST', signal } = {}) {
  let response
  try {
    response = await fetch(`${baseUrl}/api/core/auth/2fa/${path}`, {
      method,
      headers: {
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
        ...(body ? { 'Content-Type': 'application/json' } : {}),
      },
      ...(body ? { body: JSON.stringify(body) } : {}),
      signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(10000)]) : AbortSignal.timeout(10000),
      cache: 'no-store',
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new Error(OTP_UNAVAILABLE)
  }
  let data
  try { data = await response.json() } catch { throw new Error(OTP_UNAVAILABLE) }
  if (response.ok) return data
  if (response.status === 401 && token) {
    const error = new Error('ההתחברות אינה בתוקף. התחברו מחדש.')
    error.code = 'SESSION_EXPIRED'
    throw error
  }
  const detail = data?.detail
  const message = typeof detail?.code === 'string' && Object.hasOwn(errors, detail.code)
    ? errors[detail.code] : OTP_UNAVAILABLE
  const error = new Error(message)
  // AB#215: a signed-in user who was deactivated is signed out. Without a token this is still the login.
  error.code = token && detail?.code === 'ACCOUNT_INACTIVE' ? 'SESSION_EXPIRED' : detail?.code
  if (Number.isFinite(detail?.retry_after_seconds)) error.retryAfter = detail.retry_after_seconds
  throw error
}
