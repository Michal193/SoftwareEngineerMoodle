import { SERVICES } from '../../api.js'
import { fetchNotificationPreferences } from './notificationPreferencesApi.js'

const DEMO_STORAGE_KEY_PREFIX = 'moodle_demo_notifications_'
const REQUEST_TIMEOUT_MS = 10000

function buildRequestSignal(externalSignal) {
  const timeoutSignal =
    typeof AbortSignal !== 'undefined' && typeof AbortSignal.timeout === 'function'
      ? AbortSignal.timeout(REQUEST_TIMEOUT_MS)
      : undefined

  if (
    externalSignal &&
    timeoutSignal &&
    typeof AbortSignal !== 'undefined' &&
    typeof AbortSignal.any === 'function'
  ) {
    return AbortSignal.any([externalSignal, timeoutSignal])
  }
  return externalSignal || timeoutSignal
}

function isValidNotification(item) {
  if (!item || typeof item !== 'object' || Array.isArray(item)) return false
  const hasValidId =
    item.id !== null &&
    item.id !== undefined &&
    (Number.isFinite(item.id) || (typeof item.id === 'string' && item.id.trim().length > 0))
  const hasTitle = typeof item.title === 'string' && item.title.trim().length > 0
  const hasMessage = typeof item.message === 'string' && item.message.trim().length > 0
  return hasValidId && hasTitle && hasMessage
}

function readDemoNotifications(userId) {
  if (typeof userId !== 'string' || !userId.trim()) return []
  try {
    const raw = window.localStorage.getItem(`${DEMO_STORAGE_KEY_PREFIX}${userId.trim()}`)
    const parsed = raw ? JSON.parse(raw) : []
    return Array.isArray(parsed) ? parsed.filter(isValidNotification) : []
  } catch {
    return []
  }
}

function writeDemoNotifications(userId, items) {
  if (typeof userId !== 'string' || !userId.trim()) return
  try {
    window.localStorage.setItem(`${DEMO_STORAGE_KEY_PREFIX}${userId.trim()}`, JSON.stringify(items))
  } catch {
    // Ignore storage quota errors in restricted environments
  }
}

export async function isInAppEnabledForType(notificationType, userIdOrOptions, options = {}) {
  const isObj = Boolean(userIdOrOptions && typeof userIdOrOptions === 'object')
  const rawUserId = isObj ? userIdOrOptions.userId : userIdOrOptions
  const rawToken = isObj ? userIdOrOptions.accessToken : options?.accessToken
  const signal = isObj ? userIdOrOptions.signal : options?.signal

  const safeUserId = typeof rawUserId === 'string' && rawUserId.trim() ? rawUserId.trim() : null
  if (!safeUserId) return false

  const safeToken = typeof rawToken === 'string' && rawToken.trim() ? rawToken.trim() : null
  if (!safeToken) return true

  try {
    const { preferences } = await fetchNotificationPreferences({
      accessToken: safeToken,
      signal,
    })
    const pref = preferences.find(item => item.notification_type === notificationType)
    if (!pref) return true
    return Boolean(pref.in_app_enabled) && pref.frequency !== 'none'
  } catch {
    return true
  }
}

export async function fetchUnreadNotifications({
  accessToken,
  userId,
  limit = 20,
  signal,
} = {}) {
  if (signal?.aborted) {
    return { notifications: [], sessionExpired: false }
  }

  const safeUserId = typeof userId === 'string' && userId.trim() ? userId.trim() : null
  if (!safeUserId) {
    return { notifications: [], sessionExpired: false }
  }

  const safeLimit = Number.isInteger(limit) && limit > 0 ? limit : 20
  const localUnread = readDemoNotifications(safeUserId).filter(item => !item.is_read)

  if (typeof accessToken !== 'string' || !accessToken.trim()) {
    return { notifications: localUnread.slice(0, safeLimit), sessionExpired: false }
  }

  const url = `${SERVICES.analytics}/api/analytics/notifications?unread_only=true&limit=${encodeURIComponent(safeLimit)}`
  try {
    const response = await fetch(url, {
      headers: { Authorization: `Bearer ${accessToken.trim()}` },
      cache: 'no-store',
      signal: buildRequestSignal(signal),
    })

    if (signal?.aborted) {
      return { notifications: [], sessionExpired: false }
    }

    if (response.status === 401) {
      return { notifications: [], sessionExpired: true }
    }
    if (response.status === 403 || !response.ok) {
      return { notifications: localUnread.slice(0, safeLimit), sessionExpired: false }
    }

    const data = await response.json()
    if (signal?.aborted) {
      return { notifications: [], sessionExpired: false }
    }
    const remoteItems = Array.isArray(data) ? data.filter(isValidNotification) : []

    // Merge local demo items without duplicating server IDs
    const remoteIds = new Set(remoteItems.map(item => item.id))
    const merged = [...remoteItems, ...localUnread.filter(item => !remoteIds.has(item.id))]
    return { notifications: merged.slice(0, safeLimit), sessionExpired: false }
  } catch {
    if (signal?.aborted) {
      return { notifications: [], sessionExpired: false }
    }
    // Keep polling silent if backend-analytics is temporarily unreachable
    return { notifications: localUnread.slice(0, safeLimit), sessionExpired: false }
  }
}

export async function markNotificationRead(
  notification,
  { accessToken, userId, signal } = {},
) {
  const isObject = Boolean(notification && typeof notification === 'object')
  const notificationId = isObject ? notification.id : notification
  if (
    notificationId === null ||
    notificationId === undefined ||
    String(notificationId).trim() === ''
  ) {
    return null
  }

  const safeUserId = typeof userId === 'string' && userId.trim() ? userId.trim() : null
  const localItems = safeUserId ? readDemoNotifications(safeUserId) : []
  const foundInLocal = localItems.some(item => item.id === notificationId)

  if ((isObject && notification.isDemo === true) || foundInLocal) {
    let updatedItem = isObject
      ? { ...notification, is_read: true, read_at: new Date().toISOString() }
      : { id: notificationId, is_read: true, read_at: new Date().toISOString(), isDemo: true }

    if (safeUserId && foundInLocal) {
      const updatedLocal = localItems.map(item => {
        if (item.id !== notificationId) return item
        updatedItem = { ...item, is_read: true, read_at: new Date().toISOString() }
        return updatedItem
      })
      writeDemoNotifications(safeUserId, updatedLocal)
    }
    return updatedItem
  }

  if (signal?.aborted) {
    return null
  }

  if (typeof accessToken !== 'string' || !accessToken.trim()) {
    return null
  }

  const url = `${SERVICES.analytics}/api/analytics/notifications/${encodeURIComponent(notificationId)}/read`
  try {
    const response = await fetch(url, {
      method: 'PATCH',
      headers: { Authorization: `Bearer ${accessToken.trim()}` },
      cache: 'no-store',
      signal: buildRequestSignal(signal),
    })
    if (signal?.aborted) return null
    if (response.status === 401 || response.status === 403 || !response.ok) {
      return null
    }
    const data = await response.json()
    return data && typeof data === 'object' && !Array.isArray(data) ? data : null
  } catch {
    if (signal?.aborted) return null
    // Ignore network errors so UI stays responsive
    return null
  }
}

// TODO: temporary local UI demo helper until backend-courses triggers
// POST /api/analytics/notifications/grades internally (using X-Internal-Service-Key).
export async function triggerSampleGradeNotification({
  userId,
  accessToken,
  signal,
  ...overrides
} = {}) {
  const safeUserId =
    (typeof userId === 'string' && userId.trim()) ||
    (typeof overrides.user_id === 'string' && overrides.user_id.trim()) ||
    null

  if (!safeUserId) {
    return {
      created: false,
      skipped: true,
      reason: 'יש להתחבר למערכת כדי להציג התראת דמו.',
      notification: null,
    }
  }

  const allowed = await isInAppEnabledForType('grades', {
    userId: safeUserId,
    accessToken,
    signal,
  })
  if (!allowed) {
    return {
      created: false,
      skipped: true,
      reason: 'התראות באתר עבור ציונים מושבתות בהעדפות שלך.',
      notification: null,
    }
  }

  const localNotification = {
    id: `demo-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`,
    user_id: safeUserId,
    notification_type: 'grades',
    title: overrides.title || 'פורסם ציון חדש: מטלה 1',
    message:
      overrides.message ||
      'הציון שלך במטלה 1 (הנדסת תוכנה) הוא 96. לחצו לצפייה במשוב.',
    link_url: overrides.link_url || '/courses/cs101/assignments/hw1/grades',
    course_id: overrides.course_id || 'cs101',
    assignment_id: overrides.assignment_id || 'hw1',
    grade: String(overrides.grade ?? 96),
    is_read: false,
    read_at: null,
    created_at: new Date().toISOString(),
    isDemo: true,
  }

  const existing = readDemoNotifications(safeUserId)
  writeDemoNotifications(safeUserId, [localNotification, ...existing].slice(0, 20))

  return {
    created: true,
    skipped: false,
    reason: null,
    notification: localNotification,
    source: 'local',
  }
}
