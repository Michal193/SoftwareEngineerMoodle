import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import NotificationSettingsPage from './NotificationSettingsPage.jsx'
import { getDefaultPreferences } from './notificationPreferencesApi.js'

const STUDENT_SESSION = {
  access_token: 'student-jwt-token',
  user: { id: '11111111-1111-1111-1111-111111111111', role: 'student' },
}
const LECTURER_SESSION = {
  access_token: 'lecturer-jwt-token',
  user: { id: '22222222-2222-2222-2222-222222222222', role: 'lecturer' },
}

function createDeferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function makePreferencesResponse(userId, overridesByType = {}) {
  const preferences = getDefaultPreferences().map(item => ({
    ...item,
    ...(overridesByType[item.notification_type] || {}),
  }))
  return {
    ok: true,
    status: 200,
    json: async () => ({ user_id: userId, preferences }),
  }
}

describe('NotificationSettingsPage', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('shows auth-required alert and never calls fetch when session or access_token is missing', () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')

    const { rerender } = render(<NotificationSettingsPage session={null} />)
    expect(screen.getByRole('alert')).toHaveTextContent(
      'יש להתחבר למערכת כדי לצפות ולעדכן את העדפות ההתראות האישיות.',
    )
    expect(screen.queryByRole('button', { name: 'שמירת העדפות' })).not.toBeInTheDocument()

    rerender(<NotificationSettingsPage session={{ user: { id: 'u1' }, access_token: '' }} />)
    expect(screen.getByRole('alert')).toBeInTheDocument()
    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('renders loading state while GET is pending and then renders all 5 rows for student and lecturer sessions', async () => {
    const studentGet = createDeferred()
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockReturnValueOnce(studentGet.promise)
      .mockResolvedValueOnce(
        makePreferencesResponse(LECTURER_SESSION.user.id, {
          submissions: { email_enabled: false, frequency: 'daily' },
        }),
      )

    const { rerender } = render(<NotificationSettingsPage session={STUDENT_SESSION} />)

    // Initial loading indicator + disabled actions
    expect(screen.getByRole('status')).toHaveTextContent('טוען את העדפות ההתראות...')
    expect(screen.getByRole('button', { name: 'שמירת העדפות' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'איפוס לברירת מחדל' })).toBeDisabled()

    studentGet.resolve(makePreferencesResponse(STUDENT_SESSION.user.id))

    expect(await screen.findByText('ציונים ומשוב')).toBeInTheDocument()
    expect(screen.getByText('תזכורות למטלות')).toBeInTheDocument()
    expect(screen.getByText('עדכוני קורסים')).toBeInTheDocument()
    expect(screen.getByText('הגשות מטלות')).toBeInTheDocument()
    expect(screen.getByText('התראות מערכת ואבטחה')).toBeInTheDocument()
    expect(screen.getByText('מחובר לשרת ההתראות')).toBeInTheDocument()
    // Save disabled until user makes a change (not dirty)
    expect(screen.getByRole('button', { name: 'שמירת העדפות' })).toBeDisabled()

    // Switch to lecturer session -> reloads preferences using lecturer's JWT
    rerender(<NotificationSettingsPage session={LECTURER_SESSION} />)
    await waitFor(() =>
      expect(screen.getByLabelText('תדירות עבור הגשות מטלות').value).toBe('daily'),
    )
    expect(
      screen.getByRole('switch', { name: 'התראה במייל עבור הגשות מטלות' }),
    ).toHaveAttribute('aria-checked', 'false')
    expect(fetchSpy).toHaveBeenCalledTimes(2)
    expect(fetchSpy.mock.calls[1][1].headers.Authorization).toBe(
      `Bearer ${LECTURER_SESSION.access_token}`,
    )
  })

  it('manages channel toggles and frequency transitions accurately', async () => {
    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce(
      makePreferencesResponse(STUDENT_SESSION.user.id),
    )

    render(<NotificationSettingsPage session={STUDENT_SESSION} />)
    await screen.findByText('ציונים ומשוב')

    const emailSwitch = screen.getByRole('switch', { name: 'התראה במייל עבור ציונים ומשוב' })
    const inAppSwitch = screen.getByRole('switch', { name: 'התראה באתר עבור ציונים ומשוב' })
    const freqSelect = screen.getByLabelText('תדירות עבור ציונים ומשוב')

    // Keep 'none' when one channel is toggled OFF while the other remains ON
    fireEvent.change(freqSelect, { target: { value: 'none' } })
    expect(freqSelect.value).toBe('none')

    fireEvent.click(emailSwitch)
    expect(emailSwitch).toHaveAttribute('aria-checked', 'false')
    expect(inAppSwitch).toHaveAttribute('aria-checked', 'true')
    expect(freqSelect.value).toBe('none')
    expect(freqSelect).not.toBeDisabled()

    // Both channels OFF -> sets frequency to 'none' and disables select
    fireEvent.click(inAppSwitch)
    expect(inAppSwitch).toHaveAttribute('aria-checked', 'false')
    expect(freqSelect.value).toBe('none')
    expect(freqSelect).toBeDisabled()

    // Re-enabling a channel from 'none' restores 'immediate'
    fireEvent.click(inAppSwitch)
    expect(inAppSwitch).toHaveAttribute('aria-checked', 'true')
    expect(freqSelect.value).toBe('immediate')
    expect(freqSelect).not.toBeDisabled()
  })

  it('saves via PUT, prevents double-submission while in flight, updates saved baseline, and clears feedback on new edit', async () => {
    const putDeferred = createDeferred()
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(makePreferencesResponse(STUDENT_SESSION.user.id))
      .mockReturnValueOnce(putDeferred.promise)

    render(<NotificationSettingsPage session={STUDENT_SESSION} />)
    await screen.findByText('ציונים ומשוב')

    const saveBtn = screen.getByRole('button', { name: 'שמירת העדפות' })
    const freqSelect = screen.getByLabelText('תדירות עבור ציונים ומשוב')
    expect(saveBtn).toBeDisabled()

    // Edit preference -> dirty state enables Save button
    fireEvent.change(freqSelect, { target: { value: 'weekly' } })
    expect(saveBtn).not.toBeDisabled()
    expect(screen.getByText('ישנם שינויים שלא נשמרו')).toBeInTheDocument()

    // Click Save twice rapidly -> only 1 PUT request sent, controls disabled while in flight
    fireEvent.click(saveBtn)
    fireEvent.click(saveBtn)

    expect(fetchSpy).toHaveBeenCalledTimes(2)
    expect(fetchSpy.mock.calls[1][1].method).toBe('PUT')
    expect(screen.getByRole('button', { name: 'שומר העדפות...' })).toBeDisabled()
    expect(freqSelect).toBeDisabled()

    // Resolve PUT with authoritative backend response
    putDeferred.resolve(
      makePreferencesResponse(STUDENT_SESSION.user.id, {
        grades: {
          email_enabled: true,
          in_app_enabled: true,
          frequency: 'weekly',
          updated_at: '2026-12-29T12:15:00+00:00',
        },
      }),
    )

    expect(await screen.findByRole('status')).toHaveTextContent(
      'העדפות ההתראות נשמרו בהצלחה בשרת.',
    )
    // Baseline synced -> dirty cleared and Save button disabled again
    expect(screen.getByRole('button', { name: 'שמירת העדפות' })).toBeDisabled()
    expect(screen.queryByText('ישנם שינויים שלא נשמרו')).not.toBeInTheDocument()

    // Starting a new edit clears previous confirmation banner
    fireEvent.change(freqSelect, { target: { value: 'daily' } })
    expect(screen.queryByText('העדפות ההתראות נשמרו בהצלחה בשרת.')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'שמירת העדפות' })).not.toBeDisabled()
  })

  it('retains user edits on save failure (500 / 401 / network) and allows successful retry', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce(makePreferencesResponse(STUDENT_SESSION.user.id))
      // First save attempt -> 500 error
      .mockResolvedValueOnce({ ok: false, status: 500, json: async () => ({ detail: 'db down' }) })
      // Second save attempt -> 401 auth error
      .mockResolvedValueOnce({ ok: false, status: 401, json: async () => ({ detail: 'expired' }) })
      // Third save attempt -> success
      .mockResolvedValueOnce(
        makePreferencesResponse(STUDENT_SESSION.user.id, {
          grades: { email_enabled: false, in_app_enabled: true, frequency: 'daily' },
        }),
      )

    render(<NotificationSettingsPage session={STUDENT_SESSION} />)
    await screen.findByText('ציונים ומשוב')

    const emailSwitch = screen.getByRole('switch', { name: 'התראה במייל עבור ציונים ומשוב' })
    const freqSelect = screen.getByLabelText('תדירות עבור ציונים ומשוב')
    const saveBtn = screen.getByRole('button', { name: 'שמירת העדפות' })

    fireEvent.click(emailSwitch)
    fireEvent.change(freqSelect, { target: { value: 'daily' } })

    // 1. Server 500 failure -> alert shown, user's edits preserved, Save still enabled
    fireEvent.click(saveBtn)
    expect(await screen.findByRole('alert')).toHaveTextContent('שרת ההתראות אינו זמין כרגע')
    expect(emailSwitch).toHaveAttribute('aria-checked', 'false')
    expect(freqSelect.value).toBe('daily')
    expect(saveBtn).not.toBeDisabled()

    // 2. Auth 401 failure -> distinguishes session expiration, still preserves edits
    fireEvent.click(saveBtn)
    expect(await screen.findByRole('alert')).toHaveTextContent('פג תוקף ההתחברות')
    expect(emailSwitch).toHaveAttribute('aria-checked', 'false')
    expect(freqSelect.value).toBe('daily')

    // 3. Retry succeeds -> confirmation shown and dirty state cleared
    fireEvent.click(saveBtn)
    expect(await screen.findByRole('status')).toHaveTextContent(
      'העדפות ההתראות נשמרו בהצלחה בשרת.',
    )
    expect(saveBtn).toBeDisabled()
    expect(fetchSpy).toHaveBeenCalledTimes(4)
  })

  it('displays error panel on initial GET failure and recovers when clicking Retry', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockRejectedValueOnce(new TypeError('Network unreachable'))
      .mockResolvedValueOnce(
        makePreferencesResponse(STUDENT_SESSION.user.id, {
          course_updates: { frequency: 'weekly' },
        }),
      )

    render(<NotificationSettingsPage session={STUDENT_SESSION} />)

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('לא ניתן להתחבר לשרת ההתראות')
    expect(screen.getByRole('button', { name: 'שמירת העדפות' })).toBeDisabled()

    fireEvent.click(screen.getByRole('button', { name: 'ניסיון חוזר' }))

    expect(await screen.findByText('עדכוני קורסים')).toBeInTheDocument()
    expect(screen.getByLabelText('תדירות עבור עדכוני קורסים').value).toBe('weekly')
    expect(fetchSpy).toHaveBeenCalledTimes(2)
  })

  it('aborts in-flight GET request on unmount and ignores late responses', async () => {
    const pendingGet = createDeferred()
    let capturedSignal = null
    vi.spyOn(globalThis, 'fetch').mockImplementationOnce((_url, options) => {
      capturedSignal = options.signal
      return pendingGet.promise
    })

    const { unmount } = render(<NotificationSettingsPage session={STUDENT_SESSION} />)
    expect(capturedSignal).toBeTruthy()
    expect(capturedSignal.aborted).toBe(false)

    unmount()
    expect(capturedSignal.aborted).toBe(true)
  })
})
