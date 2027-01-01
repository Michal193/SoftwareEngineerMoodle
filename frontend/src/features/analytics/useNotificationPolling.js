import { useCallback, useEffect, useRef, useState } from 'react'
import { isSafeRelativeUrl } from './NotificationToast.jsx'
import { fetchUnreadNotifications, markNotificationRead } from './notificationsApi.js'

export const DEFAULT_POLL_INTERVAL_MS = 10000
export const DEFAULT_POLL_LIMIT = 20
export const MAX_VISIBLE_TOASTS = 4

function isDocumentHidden() {
  return typeof document !== 'undefined' && document.hidden === true
}

export function useNotificationPolling({
  accessToken,
  userId,
  sessionKey,
  enabled = true,
  intervalMs = DEFAULT_POLL_INTERVAL_MS,
  limit = DEFAULT_POLL_LIMIT,
  maxVisible = MAX_VISIBLE_TOASTS,
  onSessionExpired,
  isSessionActive,
  onNavigate,
} = {}) {
  const [toasts, setToasts] = useState([])
  const toastsRef = useRef([])
  // Tracks only notification IDs that have actually been displayed to the user
  const seenIdsRef = useRef(new Set())
  // Holds overflow unread notifications beyond maxVisible until a slot opens up
  const pendingQueueRef = useRef([])
  const generationRef = useRef(0)

  const onSessionExpiredRef = useRef(onSessionExpired)
  const isSessionActiveRef = useRef(isSessionActive)
  const onNavigateRef = useRef(onNavigate)
  const maxVisibleRef = useRef(
    Number.isInteger(maxVisible) && maxVisible > 0 ? maxVisible : MAX_VISIBLE_TOASTS,
  )

  useEffect(() => {
    onSessionExpiredRef.current = onSessionExpired
  }, [onSessionExpired])

  useEffect(() => {
    isSessionActiveRef.current = isSessionActive
  }, [isSessionActive])

  useEffect(() => {
    onNavigateRef.current = onNavigate
  }, [onNavigate])

  useEffect(() => {
    maxVisibleRef.current =
      Number.isInteger(maxVisible) && maxVisible > 0 ? maxVisible : MAX_VISIBLE_TOASTS
  }, [maxVisible])

  const checkSessionActive = useCallback(() => {
    return typeof isSessionActiveRef.current === 'function'
      ? Boolean(isSessionActiveRef.current())
      : true
  }, [])

  // Promotes queued overflow notifications into freed visible slots and records them
  // in seenIdsRef only when they actually enter the visible toast list.
  const fillFromPendingQueue = useCallback(currentToasts => {
    const cap = maxVisibleRef.current
    const next = [...currentToasts]

    while (next.length < cap && pendingQueueRef.current.length > 0) {
      const queued = pendingQueueRef.current.shift()
      if (!queued || queued.id === null || queued.id === undefined) continue
      if (seenIdsRef.current.has(queued.id)) continue
      seenIdsRef.current.add(queued.id)
      next.push(queued)
    }

    return next
  }, [])

  const resetNotifications = useCallback(() => {
    generationRef.current += 1
    seenIdsRef.current.clear()
    pendingQueueRef.current = []
    toastsRef.current = []
    setToasts([])
  }, [])

  useEffect(() => {
    generationRef.current += 1
    const effectGeneration = generationRef.current
    seenIdsRef.current.clear()
    pendingQueueRef.current = []
    toastsRef.current = []
    setToasts([])

    const safeUserId = typeof userId === 'string' && userId.trim() ? userId.trim() : null
    if (!enabled || !safeUserId) {
      return undefined
    }

    const safeInterval =
      Number.isFinite(intervalMs) && intervalMs > 0 ? intervalMs : DEFAULT_POLL_INTERVAL_MS

    let cancelled = false
    let stopped = false
    let inFlight = false
    let timerId = null
    let activeController = null

    function clearTimer() {
      if (timerId !== null) {
        clearTimeout(timerId)
        timerId = null
      }
    }

    function isStillValid() {
      return (
        !cancelled &&
        !stopped &&
        generationRef.current === effectGeneration &&
        checkSessionActive()
      )
    }

    function scheduleNextPoll() {
      clearTimer()
      if (!isStillValid() || isDocumentHidden()) return
      timerId = setTimeout(() => {
        timerId = null
        runPoll()
      }, safeInterval)
    }

    async function runPoll() {
      if (inFlight || !isStillValid() || isDocumentHidden()) return

      clearTimer()
      inFlight = true
      const controller = new AbortController()
      activeController = controller

      try {
        const result = await fetchUnreadNotifications({
          accessToken,
          userId: safeUserId,
          limit,
          signal: controller.signal,
        })

        if (!isStillValid() || controller.signal.aborted) return

        if (result?.sessionExpired) {
          stopped = true
          clearTimer()
          onSessionExpiredRef.current?.()
          return
        }

        const incoming = Array.isArray(result?.notifications) ? result.notifications : []
        const queuedIds = new Set(pendingQueueRef.current.map(item => item.id))
        const batchIds = new Set()
        const fresh = []

        for (const item of incoming) {
          if (!item || item.id === null || item.id === undefined) continue
          // Skip IDs already shown, already waiting in the overflow queue, or duplicated in this batch
          if (seenIdsRef.current.has(item.id) || queuedIds.has(item.id) || batchIds.has(item.id)) {
            continue
          }
          batchIds.add(item.id)
          fresh.push(item)
        }

        if (fresh.length > 0) {
          // Mutate refs outside React's state updater to stay safe under StrictMode double-invocations
          const cap = maxVisibleRef.current
          const next = [...fresh, ...toastsRef.current].slice(0, cap)
          const displayedIds = new Set(next.map(item => item.id))

          for (const item of fresh) {
            if (displayedIds.has(item.id)) {
              seenIdsRef.current.add(item.id)
            } else {
              pendingQueueRef.current.push(item)
            }
          }

          toastsRef.current = next
          setToasts(next)
        }
      } catch {
        // Stay silent and resilient on transient errors; retry on the next interval.
      } finally {
        if (activeController === controller) {
          activeController = null
        }
        inFlight = false
        if (isStillValid() && !isDocumentHidden()) {
          scheduleNextPoll()
        }
      }
    }

    function handleVisibilityChange() {
      if (cancelled || stopped) return
      if (isDocumentHidden()) {
        clearTimer()
        return
      }
      runPoll()
    }

    function handleWindowFocus() {
      if (cancelled || stopped || isDocumentHidden()) return
      runPoll()
    }

    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', handleVisibilityChange)
    }
    if (typeof window !== 'undefined') {
      window.addEventListener('focus', handleWindowFocus)
    }

    if (!isDocumentHidden()) {
      runPoll()
    }

    return () => {
      cancelled = true
      clearTimer()
      if (activeController) {
        activeController.abort()
        activeController = null
      }
      if (typeof document !== 'undefined') {
        document.removeEventListener('visibilitychange', handleVisibilityChange)
      }
      if (typeof window !== 'undefined') {
        window.removeEventListener('focus', handleWindowFocus)
      }
    }
  }, [accessToken, userId, sessionKey, enabled, intervalMs, limit, checkSessionActive])

  const handleDismissToast = useCallback(
    async (notificationId, { manual = false } = {}) => {
      if (!checkSessionActive()) return
      const dismissedToast = toastsRef.current.find(item => item.id === notificationId) || null
      const remaining = toastsRef.current.filter(item => item.id !== notificationId)
      const next = fillFromPendingQueue(remaining)
      toastsRef.current = next
      setToasts(next)
      if (manual && userId) {
        await markNotificationRead(dismissedToast || notificationId, {
          accessToken,
          userId,
        })
      }
    },
    [accessToken, userId, checkSessionActive, fillFromPendingQueue],
  )

  const handleSelectToast = useCallback(
    async toast => {
      if (!toast || !checkSessionActive()) return false
      const callGeneration = generationRef.current
      const remaining = toastsRef.current.filter(item => item.id !== toast.id)
      const next = fillFromPendingQueue(remaining)
      toastsRef.current = next
      setToasts(next)
      if (userId) {
        await markNotificationRead(toast, {
          accessToken,
          userId,
        })
      }
      const stillActive = generationRef.current === callGeneration && checkSessionActive()
      if (stillActive && isSafeRelativeUrl(toast.link_url)) {
        onNavigateRef.current?.({ ...toast, pathname: toast.link_url })
        return true
      }
      return false
    },
    [accessToken, userId, checkSessionActive, fillFromPendingQueue],
  )

  const pushNotification = useCallback(
    notification => {
      if (!notification || notification.id === null || notification.id === undefined) return
      if (!checkSessionActive()) return
      if (seenIdsRef.current.has(notification.id)) return
      // Remove from pending queue if it was waiting there so it is not promoted twice
      pendingQueueRef.current = pendingQueueRef.current.filter(
        item => item.id !== notification.id,
      )
      seenIdsRef.current.add(notification.id)
      const cap = maxVisibleRef.current
      const next = [notification, ...toastsRef.current].slice(0, cap)
      toastsRef.current = next
      setToasts(next)
    },
    [checkSessionActive],
  )

  return {
    toasts,
    handleDismissToast,
    handleSelectToast,
    pushNotification,
    resetNotifications,
  }
}

export default useNotificationPolling