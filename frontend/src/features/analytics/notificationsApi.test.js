import {
  fetchUnreadNotifications,
  markNotificationRead,
  triggerSampleGradeNotification,
} from './notificationsApi.js'

const USER_ID = '11111111-1111-1111-1111-111111111111'

describe('notificationsApi', () => {
  beforeEach(() => {
    window.localStorage.clear()
    vi.restoreAllMocks()
  })

  it('fetchUnreadNotifications sends Bearer header + cache no-store and filters malformed items', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      status: 200,
      ok: true,
      json: async () => [
        { id: 1, title: 'Valid', message: 'Grade 95', is_read: false },
        { id: null, title: 'Missing ID', message: 'Ignored' },
        { id: 2, title: '', message: 'Empty title ignored' },
        { id: 3, title: 'No message', message: '   ' },
      ],
    })

    const result = await fetchUnreadNotifications({
      accessToken: 'jwt-token',
      userId: USER_ID,
      limit: 15,
    })

    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, options] = fetchSpy.mock.calls[0]
    expect(url).toContain('/api/analytics/notifications?unread_only=true&limit=15')
    expect(options.headers).toEqual({ Authorization: 'Bearer jwt-token' })
    expect(options.cache).toBe('no-store')
    expect(result.sessionExpired).toBe(false)
    expect(result.notifications).toEqual([
      { id: 1, title: 'Valid', message: 'Grade 95', is_read: false },
    ])
  })

  it('fetchUnreadNotifications does not send requests when unauthenticated and flags sessionExpired on 401', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch')

    const noUser = await fetchUnreadNotifications({ accessToken: 'tok', userId: '' })
    expect(noUser).toEqual({ notifications: [], sessionExpired: false })
    expect(fetchSpy).not.toHaveBeenCalled()

    const noToken = await fetchUnreadNotifications({ accessToken: '', userId: USER_ID })
    expect(noToken).toEqual({ notifications: [], sessionExpired: false })
    expect(fetchSpy).not.toHaveBeenCalled()

    fetchSpy.mockResolvedValue({ status: 401, ok: false })
    const expired = await fetchUnreadNotifications({ accessToken: 'expired', userId: USER_ID })
    expect(expired).toEqual({ notifications: [], sessionExpired: true })
  })

  it('markNotificationRead sends PATCH for server notifications and skips network for local demo items', async () => {
    const fetchSpy = vi.spyOn(globalThis, 'fetch').mockResolvedValue({
      status: 200,
      ok: true,
      json: async () => ({ id: 77, is_read: true }),
    })

    const serverRes = await markNotificationRead(
      { id: 77, title: 'Server notif', message: 'Body' },
      { accessToken: 'jwt-token', userId: USER_ID },
    )
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    const [url, options] = fetchSpy.mock.calls[0]
    expect(url).toContain('/api/analytics/notifications/77/read')
    expect(options.method).toBe('PATCH')
    expect(options.headers).toEqual({ Authorization: 'Bearer jwt-token' })
    expect(options.cache).toBe('no-store')
    expect(serverRes).toEqual({ id: 77, is_read: true })

    fetchSpy.mockClear()

    // Create a local demo item and mark it read -> must NOT hit network
    const demoCreated = await triggerSampleGradeNotification({ userId: USER_ID })
    expect(demoCreated.created).toBe(true)
    expect(demoCreated.notification.isDemo).toBe(true)

    const demoRead = await markNotificationRead(demoCreated.notification, {
      accessToken: 'jwt-token',
      userId: USER_ID,
    })
    expect(fetchSpy).not.toHaveBeenCalled()
    expect(demoRead.is_read).toBe(true)

    const afterPoll = await fetchUnreadNotifications({ accessToken: '', userId: USER_ID })
    expect(afterPoll.notifications).toEqual([])
  })

  it('triggerSampleGradeNotification respects grade preferences from API and never calls POST /notifications/grades', async () => {
    const fetchSpy = vi
      .spyOn(globalThis, 'fetch')
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => ({
          user_id: USER_ID,
          preferences: [
            {
              notification_type: 'grades',
              email_enabled: true,
              in_app_enabled: false,
              frequency: 'immediate',
              updated_at: '2026-12-29T10:00:00+00:00',
            },
          ],
        }),
      })
      .mockResolvedValueOnce({
        status: 200,
        ok: true,
        json: async () => ({
          user_id: USER_ID,
          preferences: [
            {
              notification_type: 'grades',
              email_enabled: true,
              in_app_enabled: true,
              frequency: 'immediate',
              updated_at: '2026-12-29T10:05:00+00:00',
            },
          ],
        }),
      })

    const skipped = await triggerSampleGradeNotification({
      userId: USER_ID,
      accessToken: 'jwt-token',
    })
    expect(skipped.created).toBe(false)
    expect(skipped.skipped).toBe(true)
    expect(fetchSpy).toHaveBeenCalledTimes(1)
    expect(fetchSpy.mock.calls[0][0]).toContain('/api/analytics/notification-preferences')
    expect(fetchSpy.mock.calls[0][1].headers.Authorization).toBe('Bearer jwt-token')

    const created = await triggerSampleGradeNotification({
      userId: USER_ID,
      accessToken: 'jwt-token',
      grade: 99,
    })
    expect(created.created).toBe(true)
    expect(created.notification.isDemo).toBe(true)
    expect(created.notification.grade).toBe('99')
    expect(fetchSpy).toHaveBeenCalledTimes(2)
    expect(
      fetchSpy.mock.calls.every(([url]) => !String(url).includes('/notifications/grades')),
    ).toBe(true)
  })
})
