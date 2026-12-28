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
  const seenIdsRef = useRef(new Set())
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

  const resetNotifications = useCallback(() => {
    generationRef.current += 1
    seenIdsRef.current.clear()
    toastsRef.current = []
    setToasts([])
  }, [])

  useEffect(() => {
    generationRef.current += 1
    const effectGeneration = generationRef.current
    seenIdsRef.current.clear()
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
        const fresh = []
        for (const item of incoming) {
          if (!item || item.id === null || item.id === undefined) continue
          if (seenIdsRef.current.has(item.id)) continue
          seenIdsRef.current.add(item.id)
          fresh.push(item)
        }

        if (fresh.length > 0) {
          const cap = maxVisibleRef.current
          setToasts(prev => {
            const next = [...fresh, ...prev].slice(0, cap)
            toastsRef.current = next
            return next
          })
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
      setToasts(prev => {
        const next = prev.filter(item => item.id !== notificationId)
        toastsRef.current = next
        return next
      })
      if (manual && userId) {
        await markNotificationRead(dismissedToast || notificationId, {
          accessToken,
          userId,
        })
      }
    },
    [accessToken, userId, checkSessionActive],
  )

  const handleSelectToast = useCallback(
    async toast => {
      if (!toast || !checkSessionActive()) return false
      const callGeneration = generationRef.current
      setToasts(prev => {
        const next = prev.filter(item => item.id !== toast.id)
        toastsRef.current = next
        return next
      })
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
    [accessToken, userId, checkSessionActive],
  )

  const pushNotification = useCallback(
    notification => {
      if (!notification || notification.id === null || notification.id === undefined) return
      if (!checkSessionActive()) return
      if (seenIdsRef.current.has(notification.id)) return
      seenIdsRef.current.add(notification.id)
      const cap = maxVisibleRef.current
      setToasts(prev => {
        const next = [notification, ...prev].slice(0, cap)
        toastsRef.current = next
        return next
      })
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
