export const DEFAULT_USER_ID = '11111111-1111-1111-1111-111111111111'
const STORAGE_KEY_PREFIX = 'moodle_notification_preferences_'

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

export function getActiveUserId() {
  try {
    return window.localStorage.getItem('moodle_user_id') || DEFAULT_USER_ID
  } catch {
    return DEFAULT_USER_ID
  }
}

export function getDefaultPreferences() {
  return NOTIFICATION_TYPES.map(item => ({
    notification_type: item.type,
    email_enabled: true,
    in_app_enabled: true,
    frequency: 'immediate',
  }))
}

function normalizePreferences(rawList) {
  const byType = new Map()
  if (Array.isArray(rawList)) {
    rawList.forEach(item => {
      if (item && VALID_TYPES.has(item.notification_type)) {
        byType.set(item.notification_type, {
          notification_type: item.notification_type,
          email_enabled: typeof item.email_enabled === 'boolean' ? item.email_enabled : true,
          in_app_enabled: typeof item.in_app_enabled === 'boolean' ? item.in_app_enabled : true,
          frequency: VALID_FREQUENCIES.has(item.frequency) ? item.frequency : 'immediate',
        })
      }
    })
  }

  return getDefaultPreferences().map(def => byType.get(def.notification_type) || def)
}

function readLocalPreferences(userId) {
  try {
    const raw = window.localStorage.getItem(`${STORAGE_KEY_PREFIX}${userId}`)
    if (!raw) return getDefaultPreferences()
    return normalizePreferences(JSON.parse(raw))
  } catch {
    return getDefaultPreferences()
  }
}

function writeLocalPreferences(userId, preferences) {
  const normalized = normalizePreferences(preferences)
  try {
    window.localStorage.setItem(`${STORAGE_KEY_PREFIX}${userId}`, JSON.stringify(normalized))
  } catch {
    // Ignore storage quota errors in restricted environments
  }
  return normalized
}

export async function fetchNotificationPreferences(userId = getActiveUserId()) {
  return { preferences: readLocalPreferences(userId), source: 'local' }
}

export async function saveNotificationPreferences(userId = getActiveUserId(), preferences = []) {
  const saved = writeLocalPreferences(userId, preferences)
  return { preferences: saved, source: 'local' }
}
