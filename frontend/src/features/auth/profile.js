import { NO_PERMISSION } from '../../noPermission.js'

const UNAVAILABLE = 'שירות הפרופיל אינו זמין כרגע. נסו שוב מאוחר יותר.'

export async function profileRequest(baseUrl, token, mobile, { fetcher = fetch, signal } = {}) {
  let response
  try {
    response = await fetcher(`${baseUrl}/api/core/profile`, {
      method: mobile === undefined ? 'GET' : 'PATCH',
      headers: { Authorization: `Bearer ${token}`, ...(mobile === undefined ? {} : { 'Content-Type': 'application/json' }) },
      ...(mobile === undefined ? {} : { body: JSON.stringify({ mobile }) }),
      signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(10000)]) : AbortSignal.timeout(10000), cache: 'no-store',
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new Error(UNAVAILABLE)
  }
  if (response.status === 401) {
    const error = new Error('ההתחברות אינה בתוקף. התחברו מחדש.')
    error.code = 'SESSION_EXPIRED'
    throw error
  }
  if (response.status === 403) {
    // AB#247: the account was deactivated while the user was signed in.
    const data = await response.json().catch(() => null)
    if (data?.detail?.code === 'ACCOUNT_INACTIVE') {
      // AB#215: ends the session, exactly like an expired one.
      const error = new Error('חשבונך נחסם, פנה למזכירות')
      error.code = 'SESSION_EXPIRED'
      throw error
    }
    throw new Error(NO_PERMISSION)
  }
  if (response.status === 404) throw new Error('טרם הוגדר פרופיל לחשבון. יש לפנות למנהל המערכת.')
  if (response.status === 422) throw new Error('יש להזין מספר נייד תקין.')
  if (!response.ok) throw new Error(UNAVAILABLE)
  let profile
  try { profile = await response.json() } catch { throw new Error(UNAVAILABLE) }
  const names = ['full_name', 'national_id', 'academic_email', 'mobile']
  if (!profile || typeof profile !== 'object' || Array.isArray(profile) || names.some(name => !(name in profile) || (profile[name] !== null && typeof profile[name] !== 'string'))) {
    throw new Error(UNAVAILABLE)
  }
  const result = Object.fromEntries(names.map(name => [name, profile[name]]))
  if (typeof profile.is_2fa_enabled === 'boolean') result.is_2fa_enabled = profile.is_2fa_enabled
  return result
}
