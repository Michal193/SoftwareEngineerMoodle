import { act, renderHook } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useNotificationPolling } from './useNotificationPolling.js'
import { fetchUnreadNotifications, markNotificationRead } from './notificationsApi.js'

vi.mock('./notificationsApi.js', () => ({
  fetchUnreadNotifications: vi.fn(),
  markNotificationRead: vi.fn(),
}))

function createDeferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function makeNotification(id, overrides = {}) {
  return {
    id,
    notification_type: 'grades',
    title: `פורסם ציון חדש #${id}`,
    message: `הציון שלך במטלה ${id} הוא 95.`,
    link_url: `/courses/cs101/assignments/hw${id}/grades`,
    created_at: '2026-12-28T10:00:00Z',
    is_read: false,
    ...overrides,
  }
}

function setDocumentHidden(hidden) {
  Object.defineProperty(document, 'hidden', {
    configurable: true,
    get: () => hidden,
  })
}

async function flushMicrotasks() {
  await act(async () => {
    await Promise.resolve()
    await Promise.resolve()
  })
}

describe('useNotificationPolling', () => {
  beforeEach(() => {
    vi.useFakeTimers()
    vi.clearAllMocks()
    setDocumentHidden(false)
    fetchUnreadNotifications.mockResolvedValue({ notifications: [], sessionExpired: false })
    markNotificationRead.mockResolvedValue({ id: 1, is_read: true })
  })

  afterEach(() => {
    setDocumentHidden(false)
    vi.useRealTimers()
  })

  it('polls immediately on mount and schedules the next poll only after the in-flight request finishes', async () => {
    const firstRequest = createDeferred()
    fetchUnreadNotifications
      .mockReturnValueOnce(firstRequest.promise)
      .mockResolvedValueOnce({ notifications: [makeNotification(2)], sessionExpired: false })

    const { result } = renderHook(() =>
      useNotificationPolling({
        accessToken: 'jwt-token',
        userId: 'student-1',
        intervalMs: 10000,
      }),
    )

    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(1)
    expect(fetchUnreadNotifications).toHaveBeenCalledWith(
      expect.objectContaining({
        accessToken: 'jwt-token',
        userId: 'student-1',
        limit: 20,
        signal: expect.any(AbortSignal),
      }),
    )

    // Advance well past multiple intervals while first request is still pending -> no overlap
    await act(async () => {
      vi.advanceTimersByTime(35000)
    })
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(1)

    // Resolve first request -> next poll should be scheduled for intervalMs from now
    await act(async () => {
      firstRequest.resolve({ notifications: [makeNotification(1)], sessionExpired: false })
      await firstRequest.promise
    })
    expect(result.current.toasts.map(t => t.id)).toEqual([1])

    await act(async () => {
      vi.advanceTimersByTime(9999)
    })
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(1)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(1)
    })
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(2)
    expect(result.current.toasts.map(t => t.id)).toEqual([2, 1])
  })

  it('surfaces new unread notifications without refresh, deduplicates seen IDs, and caps visible toasts at 4', async () => {
    fetchUnreadNotifications
      .mockResolvedValueOnce({
        notifications: [makeNotification(1), makeNotification(1), makeNotification(2)],
        sessionExpired: false,
      })
      .mockResolvedValueOnce({
        notifications: [
          makeNotification(2),
          makeNotification(3),
          makeNotification(4),
          makeNotification(5),
          makeNotification(6),
        ],
        sessionExpired: false,
      })

    const { result } = renderHook(() =>
      useNotificationPolling({
        accessToken: 'jwt-token',
        userId: 'student-1',
        intervalMs: 5000,
      }),
    )

    await flushMicrotasks()
    expect(result.current.toasts.map(t => t.id)).toEqual([1, 2])

    // Auto-dismiss #1, then receive poll #2 containing already-seen #2 + 4 fresh notifications
    await act(async () => {
      await result.current.handleDismissToast(1, { manual: false })
    })
    expect(result.current.toasts.map(t => t.id)).toEqual([2])

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000)
    })

    // #2 is not duplicated; 4 fresh items prepended and capped at 4 visible toasts
    expect(result.current.toasts).toHaveLength(4)
    expect(result.current.toasts.map(t => t.id)).toEqual([3, 4, 5, 6])
  })

  it('pauses polling while document.hidden is true and refreshes immediately on visibilitychange and focus', async () => {
    const { result } = renderHook(() =>
      useNotificationPolling({
        accessToken: 'jwt-token',
        userId: 'student-1',
        intervalMs: 10000,
      }),
    )

    await flushMicrotasks()
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(1)

    // Hide tab -> timer cleared, no polling while hidden
    setDocumentHidden(true)
    act(() => {
      document.dispatchEvent(new Event('visibilitychange'))
    })

    await act(async () => {
      vi.advanceTimersByTime(60000)
    })
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(1)

    // Focus while still hidden -> must remain paused
    act(() => {
      window.dispatchEvent(new Event('focus'))
    })
    await flushMicrotasks()
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(1)

    // Return to tab -> immediate poll without waiting for interval
    fetchUnreadNotifications.mockResolvedValueOnce({
      notifications: [makeNotification(10)],
      sessionExpired: false,
    })
    setDocumentHidden(false)
    await act(async () => {
      document.dispatchEvent(new Event('visibilitychange'))
    })
    await flushMicrotasks()
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(2)
    expect(result.current.toasts.map(t => t.id)).toEqual([10])

    // Window focus while visible -> immediate refresh
    fetchUnreadNotifications.mockResolvedValueOnce({
      notifications: [makeNotification(11)],
      sessionExpired: false,
    })
    await act(async () => {
      window.dispatchEvent(new Event('focus'))
    })
    await flushMicrotasks()
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(3)
    expect(result.current.toasts.map(t => t.id)).toEqual([11, 10])
  })

  it('does not poll on mount if the tab starts hidden until it becomes visible', async () => {
    setDocumentHidden(true)

    renderHook(() =>
      useNotificationPolling({
        accessToken: 'jwt-token',
        userId: 'student-1',
        intervalMs: 10000,
      }),
    )

    await flushMicrotasks()
    await act(async () => {
      vi.advanceTimersByTime(30000)
    })
    expect(fetchUnreadNotifications).not.toHaveBeenCalled()

    setDocumentHidden(false)
    await act(async () => {
      document.dispatchEvent(new Event('visibilitychange'))
    })
    await flushMicrotasks()
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(1)
  })

  it('invokes onSessionExpired and stops all further polling on 401 sessionExpired', async () => {
    const onSessionExpired = vi.fn()
    fetchUnreadNotifications.mockResolvedValueOnce({
      notifications: [],
      sessionExpired: true,
    })

    renderHook(() =>
      useNotificationPolling({
        accessToken: 'expired-token',
        userId: 'student-1',
        intervalMs: 5000,
        onSessionExpired,
      }),
    )

    await flushMicrotasks()
    expect(onSessionExpired).toHaveBeenCalledTimes(1)
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(1)

    // Neither timers nor visibility/focus events should poll again
    await act(async () => {
      vi.advanceTimersByTime(30000)
      document.dispatchEvent(new Event('visibilitychange'))
      window.dispatchEvent(new Event('focus'))
    })
    await flushMicrotasks()
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(1)
  })

  it('handles transient network errors silently and retries on the next interval', async () => {
    fetchUnreadNotifications
      .mockRejectedValueOnce(new TypeError('Failed to fetch'))
      .mockResolvedValueOnce({
        notifications: [makeNotification(99)],
        sessionExpired: false,
      })

    const { result } = renderHook(() =>
      useNotificationPolling({
        accessToken: 'jwt-token',
        userId: 'student-1',
        intervalMs: 5000,
      }),
    )

    await flushMicrotasks()
    expect(result.current.toasts).toEqual([])
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(1)

    await act(async () => {
      await vi.advanceTimersByTimeAsync(5000)
    })
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(2)
    expect(result.current.toasts.map(t => t.id)).toEqual([99])
  })

  it('aborts in-flight requests on unmount and resets state cleanly on logout or user switch', async () => {
    const firstReq = createDeferred()
    let capturedSignal = null
    fetchUnreadNotifications.mockImplementationOnce(({ signal }) => {
      capturedSignal = signal
      return firstReq.promise
    })

    const { unmount } = renderHook(() =>
      useNotificationPolling({
        accessToken: 'jwt-token',
        userId: 'student-1',
        intervalMs: 5000,
      }),
    )

    expect(capturedSignal).toBeInstanceOf(AbortSignal)
    expect(capturedSignal.aborted).toBe(false)
    unmount()
    expect(capturedSignal.aborted).toBe(true)

    // Now test logout and user switch state reset (including seenIds reset)
    const userAReq = createDeferred()
    let userASignal = null
    fetchUnreadNotifications
      .mockResolvedValueOnce({
        notifications: [makeNotification(42, { title: 'User A Grade' })],
        sessionExpired: false,
      })
      .mockImplementationOnce(({ signal }) => {
        userASignal = signal
        return userAReq.promise
      })
      .mockResolvedValueOnce({
        notifications: [makeNotification(42, { title: 'User B Grade' })],
        sessionExpired: false,
      })

    const { result, rerender } = renderHook(
      ({ userId, accessToken }) =>
        useNotificationPolling({
          accessToken,
          userId,
          intervalMs: 5000,
        }),
      { initialProps: { userId: 'student-a', accessToken: 'token-a' } },
    )

    await flushMicrotasks()
    expect(result.current.toasts.map(t => t.title)).toEqual(['User A Grade'])

    // Trigger second poll for user A so it is in-flight during logout
    await act(async () => {
      vi.advanceTimersByTime(5000)
    })
    expect(userASignal.aborted).toBe(false)

    // Logout: userId becomes null -> aborts in-flight poll, clears toasts, stops polling
    rerender({ userId: null, accessToken: null })
    expect(userASignal.aborted).toBe(true)
    expect(result.current.toasts).toEqual([])

    // Stale response from user A arrives after logout -> must be ignored
    await act(async () => {
      userAReq.resolve({
        notifications: [makeNotification(77, { title: 'Stale User A' })],
        sessionExpired: false,
      })
      await userAReq.promise
    })
    expect(result.current.toasts).toEqual([])

    // Login as user B with same notification ID 42 -> seenIds was reset so it displays
    rerender({ userId: 'student-b', accessToken: 'token-b' })
    await flushMicrotasks()
    expect(result.current.toasts.map(t => t.title)).toEqual(['User B Grade'])
  })

  it('marks read on manual dismiss and click (not auto-dismiss) and enforces isSafeRelativeUrl before navigation', async () => {
    const safeToast = makeNotification(1, { link_url: '/courses/cs101/assignments/hw1/grades' })
    const unsafeToast = makeNotification(2, { link_url: 'https://evil.example/steal' })
    const autoToast = makeNotification(3)
    const manualToast = makeNotification(4)

    fetchUnreadNotifications.mockResolvedValueOnce({
      notifications: [safeToast, unsafeToast, autoToast, manualToast],
      sessionExpired: false,
    })

    const onNavigate = vi.fn()
    const { result } = renderHook(() =>
      useNotificationPolling({
        accessToken: 'jwt-token',
        userId: 'student-1',
        onNavigate,
      }),
    )

    await flushMicrotasks()
    expect(result.current.toasts).toHaveLength(4)

    // Auto-timeout dismiss -> removes toast, does NOT mark read
    await act(async () => {
      await result.current.handleDismissToast(3, { manual: false })
    })
    expect(markNotificationRead).not.toHaveBeenCalled()
    expect(result.current.toasts.map(t => t.id)).toEqual([1, 2, 4])

    // Manual dismiss -> removes toast AND marks read
    await act(async () => {
      await result.current.handleDismissToast(4, { manual: true })
    })
    expect(markNotificationRead).toHaveBeenCalledTimes(1)
    expect(markNotificationRead).toHaveBeenCalledWith(manualToast, {
      accessToken: 'jwt-token',
      userId: 'student-1',
    })
    expect(result.current.toasts.map(t => t.id)).toEqual([1, 2])

    // Clicking toast with unsafe URL -> marks read, does NOT navigate
    await act(async () => {
      await result.current.handleSelectToast(unsafeToast)
    })
    expect(markNotificationRead).toHaveBeenCalledTimes(2)
    expect(markNotificationRead).toHaveBeenLastCalledWith(unsafeToast, {
      accessToken: 'jwt-token',
      userId: 'student-1',
    })
    expect(onNavigate).not.toHaveBeenCalled()

    // Clicking toast with safe relative URL -> marks read AND navigates
    await act(async () => {
      await result.current.handleSelectToast(safeToast)
    })
    expect(markNotificationRead).toHaveBeenCalledTimes(3)
    expect(markNotificationRead).toHaveBeenLastCalledWith(safeToast, {
      accessToken: 'jwt-token',
      userId: 'student-1',
    })
    expect(onNavigate).toHaveBeenCalledTimes(1)
    expect(onNavigate).toHaveBeenCalledWith({
      ...safeToast,
      pathname: '/courses/cs101/assignments/hw1/grades',
    })
    expect(result.current.toasts).toEqual([])
  })

  it('ignores late navigation if user logs out while markNotificationRead is in-flight', async () => {
    const toast = makeNotification(5, { link_url: '/courses/cs101/assignments/hw5/grades' })
    fetchUnreadNotifications.mockResolvedValueOnce({
      notifications: [toast],
      sessionExpired: false,
    })

    const deferredRead = createDeferred()
    markNotificationRead.mockReturnValueOnce(deferredRead.promise)
    const onNavigate = vi.fn()

    const { result, rerender } = renderHook(
      ({ userId, accessToken }) =>
        useNotificationPolling({
          accessToken,
          userId,
          onNavigate,
        }),
      { initialProps: { userId: 'student-1', accessToken: 'token-1' } },
    )

    await flushMicrotasks()

    let selectPromise
    act(() => {
      selectPromise = result.current.handleSelectToast(toast)
    })

    // User logs out before markNotificationRead finishes
    rerender({ userId: null, accessToken: null })

    await act(async () => {
      deferredRead.resolve({ id: 5, is_read: true })
      await selectPromise
    })

    expect(onNavigate).not.toHaveBeenCalled()
  })

  it('queues overflow notifications beyond 4, displays the 5th once when slots free up, and never duplicates dismissed items', async () => {
    const fiveUnread = [
      makeNotification(1),
      makeNotification(2),
      makeNotification(3),
      makeNotification(4),
      makeNotification(5),
    ]

    fetchUnreadNotifications
      .mockResolvedValueOnce({ notifications: fiveUnread, sessionExpired: false })
      .mockResolvedValueOnce({ notifications: fiveUnread, sessionExpired: false })
      .mockResolvedValueOnce({ notifications: fiveUnread, sessionExpired: false })

    const { result } = renderHook(() =>
      useNotificationPolling({
        accessToken: 'jwt-token',
        userId: 'student-1',
        intervalMs: 10000,
      }),
    )

    await flushMicrotasks()
    expect(result.current.toasts.map(t => t.id)).toEqual([1, 2, 3, 4])

    // Dismiss all four initial toasts without marking them read
    for (const id of [1, 2, 3, 4]) {
      await act(async () => {
        await result.current.handleDismissToast(id, { manual: false })
      })
    }
    expect(markNotificationRead).not.toHaveBeenCalled()

    // Notification 5 promoted into freed slot; 1..4 are not redisplayed
    expect(result.current.toasts.map(t => t.id)).toEqual([5])

    // Second poll via window focus returns the same 5 unread items -> 5 stays once, 1..4 stay dismissed
    await act(async () => {
      window.dispatchEvent(new Event('focus'))
    })
    await flushMicrotasks()
    expect(fetchUnreadNotifications).toHaveBeenCalledTimes(2)
    expect(result.current.toasts.map(t => t.id)).toEqual([5])

    // Dismiss 5 and poll again -> nothing reappears
    await act(async () => {
      await result.current.handleDismissToast(5, { manual: false })
    })
    expect(result.current.toasts).toEqual([])

    await act(async () => {
      window.dispatchEvent(new Event('focus'))
    })
    await flushMicrotasks()
    expect(result.current.toasts).toEqual([])
  })

  it('clears queued overflow notifications on logout and account change', async () => {
    const userAFive = [
      makeNotification(1, { title: 'User A #1' }),
      makeNotification(2, { title: 'User A #2' }),
      makeNotification(3, { title: 'User A #3' }),
      makeNotification(4, { title: 'User A #4' }),
      makeNotification(5, { title: 'User A #5' }),
    ]

    fetchUnreadNotifications
      .mockResolvedValueOnce({ notifications: userAFive, sessionExpired: false })
      .mockResolvedValueOnce({
        notifications: [makeNotification(10, { title: 'User B #10' })],
        sessionExpired: false,
      })

    const { result, rerender } = renderHook(
      ({ userId, accessToken }) =>
        useNotificationPolling({ accessToken, userId, intervalMs: 10000 }),
      { initialProps: { userId: 'student-a', accessToken: 'token-a' } },
    )

    await flushMicrotasks()
    expect(result.current.toasts.map(t => t.id)).toEqual([1, 2, 3, 4])

    // Logout clears visible and queued (#5) items
    rerender({ userId: null, accessToken: null })
    expect(result.current.toasts).toEqual([])

    // Switch to User B and dismiss their toast -> User A's queued #5 must never appear
    rerender({ userId: 'student-b', accessToken: 'token-b' })
    await flushMicrotasks()
    expect(result.current.toasts.map(t => t.id)).toEqual([10])

    await act(async () => {
      await result.current.handleDismissToast(10, { manual: false })
    })
    expect(result.current.toasts).toEqual([])
  })
})
