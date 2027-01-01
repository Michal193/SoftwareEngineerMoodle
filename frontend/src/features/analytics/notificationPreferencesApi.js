import { NO_PERMISSION } from '../../noPermission.js'
import { SERVICES } from '../../api.js'

const REQUEST_TIMEOUT_MS = 10000
const ENDPOINT = `${SERVICES.analytics}/api/analytics/notification-preferences`

export const NOTIFICATION_TYPES = [
  {
    type: 'grades',
    label: 'ציונים ומשוב',
    description: 'עדכונים מיידיים כאשר מתפרסם ציון חדש או משוב על מטלה (כולל משוב AI).',
  },
  {
    type: 'assignment_reminders',
    label: 'תזכורות למטלות',
    description: 'תזכורות לקראת מועדי הגשה קרבים של מטלות ותרגילים בקורסים.',
  },
  {
    type: 'course_updates',
    label: 'עדכוני קורסים',
    description: 'הודעות מרצים, פרסום סילבוס, מצגות וחומרי לימוד חדשים.',
  },
  {
    type: 'submissions',
    label: 'הגשות מטלות',
    description: 'אישורי הגשה לסטודנטים והתראות על הגשות חדשות למרצים ומתרגלים.',
  },
  {
    type: 'system_alerts',
    label: 'התראות מערכת ואבטחה',
    description: 'הודעות חשובות על אבטחת חשבון, אימות דו-שלבי (2FA) ותחזוקה.',
  },
]

export const FREQUENCY_OPTIONS = [
  { value: 'immediate', label: 'מיידית' },
  { value: 'daily', label: 'סיכום יומי' },
  { value: 'weekly', label: 'סיכום שבועי' },
  { value: 'none', label: 'ללא (מושבת)' },
]

const VALID_TYPES = new Set(NOTIFICATION_TYPES.map(item => item.type))
const VALID_FREQUENCIES = new Set(FREQUENCY_OPTIONS.map(opt => opt.value))

export class NotificationPreferencesApiError extends Error {
  constructor(message, { status = 0, code = 'UNKNOWN_ERROR', isAuthError = false } = {}) {
    super(message)
    this.name = 'NotificationPreferencesApiError'
    this.status = status
    this.code = code
    this.isAuthError = isAuthError
  }
}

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

function requireAccessToken(accessToken) {
  if (typeof accessToken !== 'string' || !accessToken.trim()) {
    throw new NotificationPreferencesApiError(
      'נדרש אימות תקף כדי לצפות או לשמור העדפות התראות. יש להתחבר מחדש.',
      { status: 401, code: 'AUTH_REQUIRED', isAuthError: true },
    )
  }
  return accessToken.trim()
}

export function getDefaultPreferences() {
  return NOTIFICATION_TYPES.map(item => ({
    notification_type: item.type,
    email_enabled: true,
    in_app_enabled: true,
    frequency: 'immediate',
    updated_at: null,
  }))
}

export function normalizePreferences(rawList) {
  const byType = new Map()
  if (Array.isArray(rawList)) {
    rawList.forEach(item => {
      if (item && typeof item === 'object' && VALID_TYPES.has(item.notification_type)) {
        byType.set(item.notification_type, {
          notification_type: item.notification_type,
          email_enabled: typeof item.email_enabled === 'boolean' ? item.email_enabled : true,
          in_app_enabled: typeof item.in_app_enabled === 'boolean' ? item.in_app_enabled : true,
          frequency: VALID_FREQUENCIES.has(item.frequency) ? item.frequency : 'immediate',
          updated_at: typeof item.updated_at === 'string' ? item.updated_at : null,
        })
      }
    })
  }

  return getDefaultPreferences().map(def => byType.get(def.notification_type) || def)
}

export function arePreferencesEqual(left, right) {
  const normLeft = normalizePreferences(left)
  const normRight = normalizePreferences(right)
  if (normLeft.length !== normRight.length) return false
  return normLeft.every((item, idx) => {
    const other = normRight[idx]
    return (
      item.notification_type === other.notification_type &&
      item.email_enabled === other.email_enabled &&
      item.in_app_enabled === other.in_app_enabled &&
      item.frequency === other.frequency
    )
  })
}

export function buildPreferencesUpdatePayload(preferences) {
  if (!Array.isArray(preferences) || preferences.length === 0) {
    throw new NotificationPreferencesApiError('יש לספק לפחות העדפת התראה אחת לשמירה.', {
      status: 422,
      code: 'VALIDATION_ERROR',
    })
  }

  const seen = new Set()
  const sanitized = []

  for (const item of preferences) {
    if (!item || typeof item !== 'object' || !VALID_TYPES.has(item.notification_type)) {
      throw new NotificationPreferencesApiError('סוג התראה לא תקין בבקשת השמירה.', {
        status: 422,
        code: 'VALIDATION_ERROR',
      })
    }
    if (seen.has(item.notification_type)) {
      throw new NotificationPreferencesApiError('נמצאו סוגי התראה כפולים בבקשת השמירה.', {
        status: 422,
        code: 'VALIDATION_ERROR',
      })
    }
    if (!VALID_FREQUENCIES.has(item.frequency)) {
      throw new NotificationPreferencesApiError('תדירות שליחה לא תקינה בבקשת השמירה.', {
        status: 422,
        code: 'VALIDATION_ERROR',
      })
    }
    seen.add(item.notification_type)

    // Strictly whitelist only the 4 fields accepted by backend Pydantic (extra="forbid", StrictBool)
    sanitized.push({
      notification_type: item.notification_type,
      email_enabled: Boolean(item.email_enabled),
      in_app_enabled: Boolean(item.in_app_enabled),
      frequency: item.frequency,
    })
  }

  return { preferences: sanitized }
}

function mapHttpError(status) {
  if (status === 401) {
    return new NotificationPreferencesApiError(
      'פג תוקף ההתחברות. יש להתחבר מחדש למערכת ולנסות שוב.',
      { status: 401, code: 'UNAUTHORIZED', isAuthError: true },
    )
  }
  if (status === 403) {
    return new NotificationPreferencesApiError(
      NO_PERMISSION,
      { status: 403, code: 'FORBIDDEN', isAuthError: true },
    )
  }
  if (status === 422) {
    return new NotificationPreferencesApiError(
      'הנתונים שנשלחו אינם תקינים. יש לבדוק את ההגדרות ולנסות שוב.',
      { status: 422, code: 'VALIDATION_ERROR' },
    )
  }
  return new NotificationPreferencesApiError(
    'שרת ההתראות אינו זמין כרגע. נסו שנית בעוד מספר רגעים.',
    { status, code: 'SERVER_ERROR' },
  )
}

async function parsePreferencesResponse(response) {
  if (!response.ok) {
    throw mapHttpError(response.status)
  }

  let data
  try {
    data = await response.json()
  } catch {
    throw new NotificationPreferencesApiError(
      'התקבלה תגובה לא תקינה משרת ההתראות. נסו שנית.',
      { status: response.status, code: 'INVALID_RESPONSE' },
    )
  }

  if (!data || typeof data !== 'object' || !Array.isArray(data.preferences)) {
    throw new NotificationPreferencesApiError(
      'התקבלה תגובה לא תקינה משרת ההתראות. נסו שנית.',
      { status: response.status, code: 'INVALID_RESPONSE' },
    )
  }

  return {
    userId: typeof data.user_id === 'string' ? data.user_id : null,
    preferences: normalizePreferences(data.preferences),
    source: 'api',
  }
}

export async function fetchNotificationPreferences({ accessToken, signal } = {}) {
  const token = requireAccessToken(accessToken)

  let response
  try {
    response = await fetch(ENDPOINT, {
      method: 'GET',
      headers: {
        Authorization: `Bearer ${token}`,
        Accept: 'application/json',
      },
      cache: 'no-store',
      signal: buildRequestSignal(signal),
    })
  } catch (err) {
    if (signal?.aborted || err?.name === 'AbortError') {
      throw err
    }
    throw new NotificationPreferencesApiError(
      'לא ניתן להתחבר לשרת ההתראות. בדקו את החיבור לרשת ונסו שנית.',
      { status: 0, code: 'NETWORK_ERROR' },
    )
  }

  return parsePreferencesResponse(response)
}

export async function saveNotificationPreferences(preferences, { accessToken, signal } = {}) {
  const token = requireAccessToken(accessToken)
  const payload = buildPreferencesUpdatePayload(preferences)

  let response
  try {
    response = await fetch(ENDPOINT, {
      method: 'PUT',
      headers: {
        Authorization: `Bearer ${token}`,
        'Content-Type': 'application/json',
        Accept: 'application/json',
      },
      cache: 'no-store',
      body: JSON.stringify(payload),
      signal: buildRequestSignal(signal),
    })
  } catch (err) {
    if (signal?.aborted || err?.name === 'AbortError') {
      throw err
    }
    throw new NotificationPreferencesApiError(
      'לא ניתן לשמור את ההעדפות עקב שגיאת תקשורת. הבחירות שלך נשמרו בטופס — נסו לשמור שוב.',
      { status: 0, code: 'NETWORK_ERROR' },
    )
  }

  return parsePreferencesResponse(response)
}
