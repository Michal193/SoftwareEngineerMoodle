/**
 * End-to-End UI & Cross-System QA Suite for User Story #90 / Task #129
 * ("Manage Personal Notification Preferences").
 *
 * Exercises the real App navigation shell, NotificationSettingsPage, notificationPreferencesApi,
 * notificationsApi, and NotificationToast against a stateful, contract-enforcing backend-analytics
 * server simulation (strict Task #124 PUT validation, per-user storage, zero localStorage reliance).
 */
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import App from '../../App.jsx'
import NotificationSettingsPage from './NotificationSettingsPage.jsx'

vi.mock('../auth/LoginForm.jsx', () => ({
  default: ({ onLogin }) => (
    <div>
      <button
        type="button"
        onClick={() =>
          onLogin({
            access_token: 'student-jwt',
            expires_in: 3600,
            user: { id: '11111111-1111-1111-1111-111111111111', role: 'student' },
          })
        }
      >
        login-student
      </button>
      <button
        type="button"
        onClick={() =>
          onLogin({
            access_token: 'lecturer-jwt',
            expires_in: 3600,
            user: { id: '22222222-2222-2222-2222-222222222222', role: 'lecturer' },
          })
        }
      >
        login-lecturer
      </button>
    </div>
  ),
}))

vi.mock('./GradeDashboard.jsx', () => ({
  default: () => null,
}))

const CANONICAL_TYPES = [
  'grades',
  'assignment_reminders',
  'course_updates',
  'submissions',
  'system_alerts',
]
const CANONICAL_FREQUENCIES = new Set(['immediate', 'daily', 'weekly', 'none'])
const ALLOWED_PUT_ITEM_KEYS = new Set([
  'notification_type',
  'email_enabled',
  'in_app_enabled',
  'frequency',
])

const TOKENS = {
  'Bearer student-jwt': '11111111-1111-1111-1111-111111111111',
  'Bearer lecturer-jwt': '22222222-2222-2222-2222-222222222222',
}

function createStatefulAnalyticsServer() {
  // Per-user persisted rows: Map<userId, Map<notificationType, prefRow>>
  const db = new Map()
  const putBodies = []
  const getHeaders = []
  let failNextPutStatus = null

  function getMergedForUser(userId) {
    const userMap = db.get(userId) || new Map()
    return CANONICAL_TYPES.map(type => {
      const saved = userMap.get(type)
      return saved
        ? { ...saved }
        : {
            notification_type: type,
            email_enabled: true,
            in_app_enabled: true,
            frequency: 'immediate',
            updated_at: null,
          }
    })
  }

  function validatePutPayloadStrict(body) {
    if (!body || typeof body !== 'object' || Array.isArray(body)) {
      return 'Body must be an object'
    }
    const rootKeys = Object.keys(body)
    if (rootKeys.length !== 1 || rootKeys[0] !== 'preferences') {
      return `Extra root keys forbidden: ${rootKeys.join(',')}`
    }
    if (!Array.isArray(body.preferences) || body.preferences.length === 0) {
      return 'preferences must be a non-empty array'
    }
    const seen = new Set()
    for (const item of body.preferences) {
      if (!item || typeof item !== 'object' || Array.isArray(item)) {
        return 'Each preference must be an object'
      }
      const keys = Object.keys(item)
      if (
        keys.length !== ALLOWED_PUT_ITEM_KEYS.size ||
        keys.some(k => !ALLOWED_PUT_ITEM_KEYS.has(k))
      ) {
        return `Invalid or extra item keys: ${keys.join(',')}`
      }
      if (!CANONICAL_TYPES.includes(item.notification_type)) {
        return `Unknown notification_type: ${item.notification_type}`
      }
      if (seen.has(item.notification_type)) {
        return `Duplicate notification_type: ${item.notification_type}`
      }
      seen.add(item.notification_type)
      if (typeof item.email_enabled !== 'boolean' || typeof item.in_app_enabled !== 'boolean') {
        return 'Channel flags must be strict booleans'
      }
      if (!CANONICAL_FREQUENCIES.has(item.frequency)) {
        return `Invalid frequency: ${item.frequency}`
      }
    }
    return null
  }

  const fetchMock = vi.fn(async (url, options = {}) => {
    const urlStr = String(url)
    const method = (options.method || 'GET').toUpperCase()
    const authHeader = options.headers?.Authorization || ''

    if (urlStr.includes('/api/analytics/notifications?')) {
      return Response.json([])
    }

    if (urlStr.endsWith('/api/analytics/notification-preferences')) {
      const userId = TOKENS[authHeader]
      if (!userId) {
        return Response.json({ detail: 'Invalid or expired token' }, { status: 401 })
      }

      if (method === 'GET') {
        getHeaders.push(authHeader)
        return Response.json({
          user_id: userId,
          preferences: getMergedForUser(userId),
        })
      }

      if (method === 'PUT') {
        if (failNextPutStatus !== null) {
          const status = failNextPutStatus
          failNextPutStatus = null
          return Response.json({ detail: 'Upstream error' }, { status })
        }

        const parsed = JSON.parse(options.body)
        const validationError = validatePutPayloadStrict(parsed)
        if (validationError) {
          return Response.json({ detail: validationError }, { status: 422 })
        }

        putBodies.push({ userId, body: parsed })
        if (!db.has(userId)) db.set(userId, new Map())
        const userMap = db.get(userId)
        const nowIso = new Date().toISOString()

        for (const item of parsed.preferences) {
          userMap.set(item.notification_type, {
            notification_type: item.notification_type,
            email_enabled: item.email_enabled,
            in_app_enabled: item.in_app_enabled,
            frequency: item.frequency,
            updated_at: nowIso,
          })
        }

        return Response.json({
          user_id: userId,
          preferences: getMergedForUser(userId),
        })
      }
    }

    throw new Error(`Unexpected request in E2E server: ${method} ${urlStr}`)
  })

  vi.stubGlobal('fetch', fetchMock)

  return {
    db,
    putBodies,
    getHeaders,
    fetchMock,
    failNextPutWith(status) {
      failNextPutStatus = status
    },
  }
}

async function loginAndOpenNotificationSettings(roleButtonName) {
  fireEvent.click(screen.getByRole('button', { name: roleButtonName }))
  fireEvent.click(screen.getByRole('button', { name: 'הגדרות התראות' }))
  await screen.findByText('ציונים ומשוב')
}

describe('Notification Preferences E2E & QA (US #90 / Task #129)', () => {
  beforeEach(() => {
    window.localStorage.clear()
    vi.restoreAllMocks()
  })

  afterEach(() => {
    cleanup()
    vi.unstubAllGlobals()
  })

  it('A. navigates from real App shell to Notification Settings for both student and lecturer and loads all 5 types + 4 frequencies', async () => {
    const server = createStatefulAnalyticsServer()
    render(<App />)

    // Student journey
    await loginAndOpenNotificationSettings('login-student')
    expect(screen.getByRole('heading', { name: 'הגדרות התראות אישיות' })).toBeVisible()
    expect(screen.getByText('ציונים ומשוב')).toBeVisible()
    expect(screen.getByText('תזכורות למטלות')).toBeVisible()
    expect(screen.getByText('עדכוני קורסים')).toBeVisible()
    expect(screen.getByText('הגשות מטלות')).toBeVisible()
    expect(screen.getByText('התראות מערכת ואבטחה')).toBeVisible()

    const gradeFreqSelect = screen.getByLabelText('תדירות עבור ציונים ומשוב')
    const optionValues = Array.from(gradeFreqSelect.querySelectorAll('option')).map(o => o.value)
    expect(optionValues).toEqual(['immediate', 'daily', 'weekly', 'none'])
    expect(server.getHeaders).toContain('Bearer student-jwt')

    // Sign out via real App UI and repeat as Lecturer
    fireEvent.click(screen.getByRole('button', { name: 'עמוד הבית' }))
    fireEvent.click(screen.getByRole('button', { name: 'סיום ההתחברות במסך זה' }))

    await loginAndOpenNotificationSettings('login-lecturer')
    expect(screen.getByRole('heading', { name: 'הגדרות התראות אישיות' })).toBeVisible()
    expect(screen.getByText('הגשות מטלות')).toBeVisible()
    expect(server.getHeaders).toContain('Bearer lecturer-jwt')
  }, 15000)

  it('B. persists preference changes across full page refresh with zero localStorage reliance and enforces strict PUT payload', async () => {
    const server = createStatefulAnalyticsServer()
    const { unmount } = render(<App />)

    await loginAndOpenNotificationSettings('login-student')

    // 1. Toggle grades in-app OFF
    fireEvent.click(screen.getByRole('switch', { name: 'התראה באתר עבור ציונים ומשוב' }))
    // 2. Change assignment_reminders frequency to 'weekly'
    fireEvent.change(screen.getByLabelText('תדירות עבור תזכורות למטלות'), {
      target: { value: 'weekly' },
    })
    // 3. Disable BOTH channels on course_updates -> auto-sets frequency to 'none'
    fireEvent.click(screen.getByRole('switch', { name: 'התראה במייל עבור עדכוני קורסים' }))
    fireEvent.click(screen.getByRole('switch', { name: 'התראה באתר עבור עדכוני קורסים' }))

    // Save to backend
    const saveBtn = screen.getByRole('button', { name: 'שמירת העדפות' })
    expect(saveBtn).not.toBeDisabled()
    fireEvent.click(saveBtn)

    expect(await screen.findByText('העדפות ההתראות נשמרו בהצלחה בשרת.')).toBeVisible()
    expect(saveBtn).toBeDisabled()

    // Assert strict Task #124 PUT contract (whitelisted 4 fields, real booleans, no extra keys)
    expect(server.putBodies).toHaveLength(1)
    const sentItems = server.putBodies[0].body.preferences
    expect(sentItems).toHaveLength(5)
    for (const item of sentItems) {
      expect(Object.keys(item).sort()).toEqual([
        'email_enabled',
        'frequency',
        'in_app_enabled',
        'notification_type',
      ])
      expect(typeof item.email_enabled).toBe('boolean')
      expect(typeof item.in_app_enabled).toBe('boolean')
    }

    // Confirm zero localStorage reliance before simulating full page refresh
    expect(window.localStorage.length).toBe(0)

    // Simulate full browser page refresh: unmount entire App and mount a fresh instance
    unmount()
    render(<App />)
    await loginAndOpenNotificationSettings('login-student')

    // Verify all 5 types restored accurately from backend GET
    expect(
      screen.getByRole('switch', { name: 'התראה במייל עבור ציונים ומשוב' }),
    ).toHaveAttribute('aria-checked', 'true')
    expect(
      screen.getByRole('switch', { name: 'התראה באתר עבור ציונים ומשוב' }),
    ).toHaveAttribute('aria-checked', 'false')
    expect(screen.getByLabelText('תדירות עבור תזכורות למטלות').value).toBe('weekly')
    expect(
      screen.getByRole('switch', { name: 'התראה במייל עבור עדכוני קורסים' }),
    ).toHaveAttribute('aria-checked', 'false')
    expect(
      screen.getByRole('switch', { name: 'התראה באתר עבור עדכוני קורסים' }),
    ).toHaveAttribute('aria-checked', 'false')
    expect(screen.getByLabelText('תדירות עבור עדכוני קורסים').value).toBe('none')
    expect(screen.getByLabelText('תדירות עבור עדכוני קורסים')).toBeDisabled()
    expect(screen.getByLabelText('תדירות עבור הגשות מטלות').value).toBe('immediate')
    expect(screen.getByLabelText('תדירות עבור התראות מערכת ואבטחה').value).toBe('immediate')
  }, 15000)

  it('C. reflects persisted preferences after refresh before sending grade notifications (AC #2)', async () => {
    createStatefulAnalyticsServer()

    // Step 1: Disable grades in-app pop-up, save, and simulate full page refresh
    const firstMount = render(<App />)
    await loginAndOpenNotificationSettings('login-student')
    fireEvent.click(screen.getByRole('switch', { name: 'התראה באתר עבור ציונים ומשוב' }))
    fireEvent.click(screen.getByRole('button', { name: 'שמירת העדפות' }))
    await screen.findByText('העדפות ההתראות נשמרו בהצלחה בשרת.')
    firstMount.unmount()

    // Step 2: Fresh App mount after refresh -> trigger grade notification -> MUST be skipped
    const secondMount = render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'login-student' }))
    fireEvent.click(screen.getByRole('button', { name: 'הדמיית התראת ציון (דמו)' }))

    expect(
      await screen.findByText('התראות באתר עבור ציונים מושבתות בהעדפות שלך.'),
    ).toBeVisible()
    expect(screen.queryByText('פורסם ציון חדש: מטלה 1')).not.toBeInTheDocument()

    // Step 3: Re-enable grades in-app pop-up in UI, save, and refresh again
    fireEvent.click(screen.getByRole('button', { name: 'הגדרות התראות' }))
    await screen.findByText('ציונים ומשוב')
    fireEvent.click(screen.getByRole('switch', { name: 'התראה באתר עבור ציונים ומשוב' }))
    fireEvent.click(screen.getByRole('button', { name: 'שמירת העדפות' }))
    await screen.findByText('העדפות ההתראות נשמרו בהצלחה בשרת.')
    secondMount.unmount()

    // Step 4: Fresh App mount after refresh -> trigger grade notification -> toast MUST appear
    const thirdMount = render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'login-student' }))
    fireEvent.click(screen.getByRole('button', { name: 'הדמיית התראת ציון (דמו)' }))

    expect(await screen.findByText('פורסם ציון חדש: מטלה 1')).toBeVisible()

    // Step 5: Set grades frequency='none' while keeping in_app_enabled=true -> save -> refresh -> MUST skip
    fireEvent.click(screen.getByRole('button', { name: 'הגדרות התראות' }))
    await screen.findByText('ציונים ומשוב')
    fireEvent.change(screen.getByLabelText('תדירות עבור ציונים ומשוב'), {
      target: { value: 'none' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'שמירת העדפות' }))
    await screen.findByText('העדפות ההתראות נשמרו בהצלחה בשרת.')
    thirdMount.unmount()
    window.localStorage.clear()

    render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'login-student' }))
    fireEvent.click(screen.getByRole('button', { name: 'הדמיית התראת ציון (דמו)' }))

    expect(
      await screen.findByText('התראות באתר עבור ציונים מושבתות בהעדפות שלך.'),
    ).toBeVisible()
    expect(screen.queryByText('פורסם ציון חדש: מטלה 1')).not.toBeInTheDocument()
  }, 15000)

  it('D1. enforces strict multi-user isolation across sessions and refreshes', async () => {
    createStatefulAnalyticsServer()

    // Student A saves custom settings
    const mountA = render(<App />)
    await loginAndOpenNotificationSettings('login-student')
    fireEvent.click(screen.getByRole('switch', { name: 'התראה במייל עבור ציונים ומשוב' }))
    fireEvent.change(screen.getByLabelText('תדירות עבור ציונים ומשוב'), {
      target: { value: 'daily' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'שמירת העדפות' }))
    await screen.findByText('העדפות ההתראות נשמרו בהצלחה בשרת.')
    mountA.unmount()

    // Refresh & log in as Lecturer B -> sees clean Lecturer B defaults (no Student A leakage)
    const mountB = render(<App />)
    await loginAndOpenNotificationSettings('login-lecturer')
    expect(
      screen.getByRole('switch', { name: 'התראה במייל עבור ציונים ומשוב' }),
    ).toHaveAttribute('aria-checked', 'true')
    expect(screen.getByLabelText('תדירות עבור ציונים ומשוב').value).toBe('immediate')

    // Lecturer B saves conflicting settings
    fireEvent.change(screen.getByLabelText('תדירות עבור ציונים ומשוב'), {
      target: { value: 'weekly' },
    })
    fireEvent.click(screen.getByRole('switch', { name: 'התראה במייל עבור הגשות מטלות' }))
    fireEvent.click(screen.getByRole('button', { name: 'שמירת העדפות' }))
    await screen.findByText('העדפות ההתראות נשמרו בהצלחה בשרת.')
    mountB.unmount()

    // Refresh & log back in as Student A -> Student A's exact settings remain intact
    render(<App />)
    await loginAndOpenNotificationSettings('login-student')
    expect(
      screen.getByRole('switch', { name: 'התראה במייל עבור ציונים ומשוב' }),
    ).toHaveAttribute('aria-checked', 'false')
    expect(screen.getByLabelText('תדירות עבור ציונים ומשוב').value).toBe('daily')
    expect(
      screen.getByRole('switch', { name: 'התראה במייל עבור הגשות מטלות' }),
    ).toHaveAttribute('aria-checked', 'true')
  }, 15000)

  it('D2. handles expired 401 auth cleanly and recovers from save failure (503) with persistence after refresh', async () => {
    const server = createStatefulAnalyticsServer()

    // 1. Expired 401 session -> clear auth alert, Save disabled, never leaks token
    const expiredView = render(
      <NotificationSettingsPage
        session={{
          access_token: 'expired-secret-jwt',
          user: { id: '11111111-1111-1111-1111-111111111111', role: 'student' },
        }}
      />,
    )
    const authAlert = await screen.findByRole('alert')
    expect(authAlert).toHaveTextContent('פג תוקף ההתחברות')
    expect(authAlert.textContent).not.toContain('expired-secret-jwt')
    expect(screen.getByRole('button', { name: 'שמירת העדפות' })).toBeDisabled()
    expiredView.unmount()

    // 2. Transient 503 on PUT -> error alert, user edits retained, retry succeeds & persists across refresh
    const mount1 = render(<App />)
    await loginAndOpenNotificationSettings('login-student')

    fireEvent.click(screen.getByRole('switch', { name: 'התראה במייל עבור הגשות מטלות' }))
    fireEvent.change(screen.getByLabelText('תדירות עבור הגשות מטלות'), {
      target: { value: 'daily' },
    })

    server.failNextPutWith(503)
    const saveBtn = screen.getByRole('button', { name: 'שמירת העדפות' })
    fireEvent.click(saveBtn)

    expect(await screen.findByRole('alert')).toHaveTextContent('שרת ההתראות אינו זמין כרגע')
    // Edits preserved in form and Save remains enabled for retry
    expect(
      screen.getByRole('switch', { name: 'התראה במייל עבור הגשות מטלות' }),
    ).toHaveAttribute('aria-checked', 'false')
    expect(screen.getByLabelText('תדירות עבור הגשות מטלות').value).toBe('daily')
    expect(saveBtn).not.toBeDisabled()

    // Retry Save -> succeeds
    fireEvent.click(saveBtn)
    expect(await screen.findByText('העדפות ההתראות נשמרו בהצלחה בשרת.')).toBeVisible()
    await waitFor(() => expect(saveBtn).toBeDisabled())
    mount1.unmount()

    // Refresh -> retried save persisted in backend
    render(<App />)
    await loginAndOpenNotificationSettings('login-student')
    expect(
      screen.getByRole('switch', { name: 'התראה במייל עבור הגשות מטלות' }),
    ).toHaveAttribute('aria-checked', 'false')
    expect(screen.getByLabelText('תדירות עבור הגשות מטלות').value).toBe('daily')
  }, 15000)
})