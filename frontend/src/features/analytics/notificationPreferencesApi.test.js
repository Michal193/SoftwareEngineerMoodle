import {
  NotificationPreferencesApiError,
  arePreferencesEqual,
  fetchNotificationPreferences,
  getDefaultPreferences,
  saveNotificationPreferences,
} from './notificationPreferencesApi.js'

const USER_ID = '11111111-1111-1111-1111-111111111111'
const TOKEN = 'super-secret-jwt-token'

describe('notificationPreferencesApi', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('fetchNotificationPreferences sends Bearer header to /api/analytics/notification-preferences and normalizes response', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        user_id: USER_ID,
        preferences: [
          {
            notification_type: 'grades',
            email_enabled: false,
            in_app_enabled: true,
            frequency: 'daily',
            updated_at: '2026-12-29T10:00:00+00:00',
          },
          {
            notification_type: 'unknown_future_type',
            email_enabled: false,
            in_app_enabled: false,
            frequency: 'none',
          },
        ],
      }),
    })

    const result = await fetchNotificationPreferences({ accessToken: `  ${TOKEN}  ` })

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, options] = fetchSpy.mock.calls[0]
    expect(url).toContain('/api/analytics/notification-preferences')
    expect(options.method).toBe('GET')
    expect(options.headers).toEqual({
      Authorization: `Bearer ${TOKEN}`,
      Accept: 'application/json',
    })
    expect(options.cache).toBe('no-store')

    expect(result.source).toBe('api')
    expect(result.userId).toBe(USER_ID)
    expect(result.preferences).toHaveLength(5)
    expect(result.preferences[0]).toEqual({
      notification_type: 'grades',
      email_enabled: false,
      in_app_enabled: true,
      frequency: 'daily',
      updated_at: '2026-12-29T10:00:00+00:00',
    })
    // Missing canonical types filled with safe defaults
    expect(result.preferences[1]).toEqual({
      notification_type: 'assignment_reminders',
      email_enabled: true,
      in_app_enabled: true,
      frequency: 'immediate',
      updated_at: null,
    })
  })

  it('saveNotificationPreferences sends strictly whitelisted payload stripping extra/server/UI fields', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      ok: true,
      status: 200,
      json: async () => ({
        user_id: USER_ID,
        preferences: [
          {
            notification_type: 'grades',
            email_enabled: false,
            in_app_enabled: true,
            frequency: 'weekly',
            updated_at: '2026-12-29T12:00:00+00:00',
          },
        ],
      }),
    })

    const result = await saveNotificationPreferences(
      [
        {
          id: 99,
          user_id: '22222222-2222-2222-2222-222222222222',
          notification_type: 'grades',
          email_enabled: 0,
          in_app_enabled: 1,
          frequency: 'weekly',
          updated_at: '2026-01-01T00:00:00Z',
          created_at: '2026-01-01T00:00:00Z',
          uiOnlyFlag: 'strip-me',
        },
      ],
      { accessToken: TOKEN },
    )

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, options] = fetchSpy.mock.calls[0]
    expect(url).toContain('/api/analytics/notification-preferences')
    expect(options.method).toBe('PUT')
    expect(options.headers).toEqual({
      Authorization: `Bearer ${TOKEN}`,
      'Content-Type': 'application/json',
      Accept: 'application/json',
    })

    const sentBody = JSON.parse(options.body)
    expect(sentBody).toEqual({
      preferences: [
        {
          notification_type: 'grades',
          email_enabled: false,
          in_app_enabled: true,
          frequency: 'weekly',
        },
      ],
    })
    expect(typeof sentBody.preferences[0].email_enabled).toBe('boolean')
    expect(typeof sentBody.preferences[0].in_app_enabled).toBe('boolean')
    expect(result.source).toBe('api')
    expect(result.preferences[0].updated_at).toBe('2026-12-29T12:00:00+00:00')
  })

  it('rejects missing or blank auth token cleanly without calling fetch', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')

    for (const badToken of [undefined, null, '', '   ']) {
      await expect(fetchNotificationPreferences({ accessToken: badToken })).rejects.toMatchObject({
        name: 'NotificationPreferencesApiError',
        status: 401,
        code: 'AUTH_REQUIRED',
        isAuthError: true,
      })

      await expect(
        saveNotificationPreferences(getDefaultPreferences(), { accessToken: badToken }),
      ).rejects.toMatchObject({
        name: 'NotificationPreferencesApiError',
        status: 401,
        code: 'AUTH_REQUIRED',
        isAuthError: true,
      })
    }

    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it('rejects invalid or duplicate preferences client-side before sending PUT', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')

    await expect(saveNotificationPreferences([], { accessToken: TOKEN })).rejects.toMatchObject({
      code: 'VALIDATION_ERROR',
      status: 422,
    })

    await expect(
      saveNotificationPreferences(
        [{ notification_type: 'bad_type', email_enabled: true, in_app_enabled: true, frequency: 'immediate' }],
        { accessToken: TOKEN },
      ),
    ).rejects.toMatchObject({ code: 'VALIDATION_ERROR', status: 422 })

    await expect(
      saveNotificationPreferences(
        [{ notification_type: 'grades', email_enabled: true, in_app_enabled: true, frequency: 'hourly' }],
        { accessToken: TOKEN },
      ),
    ).rejects.toMatchObject({ code: 'VALIDATION_ERROR', status: 422 })

    await expect(
      saveNotificationPreferences(
        [
          { notification_type: 'grades', email_enabled: true, in_app_enabled: true, frequency: 'immediate' },
          { notification_type: 'grades', email_enabled: false, in_app_enabled: false, frequency: 'none' },
        ],
        { accessToken: TOKEN },
      ),
    ).rejects.toMatchObject({ code: 'VALIDATION_ERROR', status: 422 })

    expect(fetchSpy).not.toHaveBeenCalled()
  })

  it.each([
    [401, 'UNAUTHORIZED', true],
    [403, 'FORBIDDEN', true],
    [422, 'VALIDATION_ERROR', false],
    [500, 'SERVER_ERROR', false],
    [502, 'SERVER_ERROR', false],
    [503, 'SERVER_ERROR', false],
  ])(
    'maps HTTP %s to structured NotificationPreferencesApiError without leaking secrets',
    async (status, expectedCode, expectedAuthError) => {
      vi.spyOn(globalThis, 'fetch').mockResolvedValue({
        ok: false,
        status,
        json: async () => ({ detail: `Internal trace with ${TOKEN}` }),
      })

      try {
        await fetchNotificationPreferences({ accessToken: TOKEN })
        throw new Error('Expected fetchNotificationPreferences to reject')
      } catch (err) {
        expect(err).toBeInstanceOf(NotificationPreferencesApiError)
        expect(err.status).toBe(status)
        expect(err.code).toBe(expectedCode)
        expect(err.isAuthError).toBe(expectedAuthError)
        expect(err.message).not.toContain(TOKEN)
        expect(err.message).not.toContain('Internal trace')
      }
    },
  )

  it('maps network errors and malformed responses to safe NotificationPreferencesApiError', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(fetchNotificationPreferences({ accessToken: TOKEN })).rejects.toMatchObject({
      code: 'NETWORK_ERROR',
      status: 0,
    })

    vi.spyOn(globalThis, 'fetch').mockRejectedValueOnce(new TypeError('Failed to fetch'))
    await expect(
      saveNotificationPreferences(getDefaultPreferences(), { accessToken: TOKEN }),
    ).rejects.toMatchObject({
      code: 'NETWORK_ERROR',
      status: 0,
    })

    vi.spyOn(globalThis, 'fetch').mockResolvedValueOnce({
      ok: true,
      status: 200,
      json: async () => ({ unexpected: true }),
    })
    await expect(fetchNotificationPreferences({ accessToken: TOKEN })).rejects.toMatchObject({
      code: 'INVALID_RESPONSE',
    })
  })

  it('compares preference snapshots accurately via arePreferencesEqual', () => {
    const base = getDefaultPreferences()
    const withUpdatedAt = base.map(p => ({ ...p, updated_at: '2026-12-29T10:00:00Z' }))
    expect(arePreferencesEqual(base, withUpdatedAt)).toBe(true)

    const changed = base.map(p =>
      p.notification_type === 'grades' ? { ...p, email_enabled: false } : p,
    )
    expect(arePreferencesEqual(base, changed)).toBe(false)
  })
})
