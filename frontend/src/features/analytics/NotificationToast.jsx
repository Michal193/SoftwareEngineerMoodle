import { useEffect, useRef, useState } from 'react'
import './NotificationToast.css'

const EXIT_ANIMATION_MS = 240

const TYPE_LABELS = {
  grades: 'ציון חדש',
  assignment_reminders: 'תזכורת מטלה',
  course_updates: 'עדכון קורס',
  submissions: 'הגשה',
  system_alerts: 'התראת מערכת',
}

export function isSafeRelativeUrl(url) {
  return (
    typeof url === 'string' &&
    url.startsWith('/') &&
    !url.startsWith('//') &&
    !/[\\\r\n\0]/.test(url)
  )
}

function formatTime(isoString) {
  if (!isoString) return ''
  const date = new Date(isoString)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleTimeString('he-IL', { hour: '2-digit', minute: '2-digit' })
}

function ToastItem({ toast, durationMs, onDismiss, onSelect }) {
  const [exiting, setExiting] = useState(false)
  const [paused, setPaused] = useState(false)
  const remainingRef = useRef(durationMs)
  const startedAtRef = useRef(Date.now())
  const exitTimerRef = useRef(null)
  const onDismissRef = useRef(onDismiss)
  const hasSafeLink = isSafeRelativeUrl(toast.link_url)

  useEffect(() => {
    onDismissRef.current = onDismiss
  }, [onDismiss])

  function triggerDismiss(isManual = false) {
    if (exiting) return
    setExiting(true)
    exitTimerRef.current = window.setTimeout(() => {
      onDismissRef.current?.(toast.id, { manual: isManual })
    }, EXIT_ANIMATION_MS)
  }

  useEffect(() => {
    if (paused || exiting) return undefined

    startedAtRef.current = Date.now()
    const timer = window.setTimeout(() => {
      triggerDismiss(false)
    }, remainingRef.current)

    return () => {
      window.clearTimeout(timer)
      const elapsed = Date.now() - startedAtRef.current
      remainingRef.current = Math.max(0, remainingRef.current - elapsed)
    }
  }, [paused, exiting])

  useEffect(() => {
    return () => {
      if (exitTimerRef.current) {
        window.clearTimeout(exitTimerRef.current)
      }
    }
  }, [])

  function handleActivate() {
    if (exiting || !hasSafeLink) return
    setExiting(true)
    onSelect?.(toast)
  }

  function handleKeyDown(e) {
    if (!hasSafeLink || e.target !== e.currentTarget) return
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault()
      handleActivate()
    }
  }

  function handleCloseClick(e) {
    e.stopPropagation()
    triggerDismiss(true)
  }

  const badgeLabel = TYPE_LABELS[toast.notification_type] || 'התראה'
  const timeText = formatTime(toast.created_at)
  const ctaLabel =
    toast.notification_type === 'grades' ? 'מעבר לציונים ומשוב ←' : 'צפייה בפרטים ←'

  return (
    <article
      className={`toast-card${hasSafeLink ? ' toast-clickable' : ''}${exiting ? ' toast-exiting' : ''}`}
      role="status"
      tabIndex={hasSafeLink ? 0 : undefined}
      aria-label={`${toast.title}. ${toast.message}`}
      onClick={hasSafeLink ? handleActivate : undefined}
      onKeyDown={hasSafeLink ? handleKeyDown : undefined}
      onMouseEnter={() => setPaused(true)}
      onMouseLeave={() => setPaused(false)}
      onFocus={() => setPaused(true)}
      onBlur={() => setPaused(false)}
    >
      <div className="toast-body">
        <div className="toast-top-row">
          <span className="toast-badge">{badgeLabel}</span>
          {timeText && <span className="toast-time">{timeText}</span>}
        </div>
        <h3 className="toast-title">{toast.title}</h3>
        <p className="toast-message">{toast.message}</p>
        {hasSafeLink && <span className="toast-cta">{ctaLabel}</span>}
      </div>

      <button
        type="button"
        className="toast-close"
        aria-label="סגירת התראה"
        onClick={handleCloseClick}
      >
        ×
      </button>
    </article>
  )
}

export default function NotificationToast({
  toasts = [],
  durationMs = 5500,
  onDismiss,
  onSelectToast,
}) {
  if (!toasts.length) return null

  return (
    <div
      className="toast-region"
      role="region"
      aria-label="התראות חדשות"
      aria-live="polite"
    >
      {toasts.map(toast => (
        <ToastItem
          key={toast.id}
          toast={toast}
          durationMs={durationMs}
          onDismiss={onDismiss}
          onSelect={onSelectToast}
        />
      ))}
    </div>
  )
}
