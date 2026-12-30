// Client for GET /api/core/security-log (#259). Admin only: the server checks the role
// (403 for everybody else) and the database checks it again.
const UNAVAILABLE = 'יומן האבטחה אינו זמין כרגע. נסו שוב מאוחר יותר.'
const FIELDS = ['id', 'created_at', 'tag', 'user_id', 'status_code', 'attempted_url', 'http_method']

const TIMEOUT_MS = 10000

export async function fetchSecurityLog(baseUrl, token, { limit = 50, before, statusCode, fetcher = fetch, signal } = {}) {
  const query = new URLSearchParams({ limit: String(limit) })
  if (before !== undefined && before !== null) query.set('before', String(before))
  if (statusCode) query.set('status_code', String(statusCode))
  // One controller that is aborted by the caller's signal OR by the timeout.
  const controller = new AbortController()
  const abort = () => controller.abort()
  const timer = setTimeout(abort, TIMEOUT_MS)
  signal?.addEventListener('abort', abort)
  let response
  try {
    response = await fetcher(`${baseUrl}/api/core/security-log?${query}`, {
      headers: { Authorization: `Bearer ${token}` },
      signal: controller.signal,
      cache: 'no-store',
    })
  } catch (error) {
    if (signal?.aborted) throw error
    throw new Error(UNAVAILABLE)
  } finally {
    clearTimeout(timer)
    signal?.removeEventListener('abort', abort)
  }
  if (response.status === 401) {
    const error = new Error('ההתחברות אינה בתוקף. התחברו מחדש.')
    error.code = 'SESSION_EXPIRED'
    throw error
  }
  if (response.status === 403) {
    const error = new Error('רק מנהלת מערכת פעילה יכולה לצפות ביומן האבטחה.')
    error.code = 'FORBIDDEN'
    throw error
  }
  if (!response.ok) throw new Error(UNAVAILABLE)
  let body
  try { body = await response.json() } catch { throw new Error(UNAVAILABLE) }
  if (!body || !Array.isArray(body.rows) || body.rows.some(row => !row || typeof row !== 'object')) {
    throw new Error(UNAVAILABLE)
  }
  return {
    rows: body.rows.map(row => Object.fromEntries(FIELDS.map(name => [name, row[name] ?? null]))),
    nextBefore: Number.isInteger(body.next_before) ? body.next_before : null,
  }
}
