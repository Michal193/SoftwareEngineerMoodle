import { useEffect, useRef, useState } from 'react'
import {
  FREQUENCY_OPTIONS,
  NOTIFICATION_TYPES,
  arePreferencesEqual,
  fetchNotificationPreferences,
  getDefaultPreferences,
  saveNotificationPreferences,
} from './notificationPreferencesApi.js'
import './NotificationSettingsPage.css'

const TYPE_META = Object.fromEntries(NOTIFICATION_TYPES.map(item => [item.type, item]))

export default function NotificationSettingsPage({ session }) {
  const rawUserId = session?.user?.id
  const rawToken = session?.access_token
  const userId = typeof rawUserId === 'string' && rawUserId.trim() ? rawUserId.trim() : null
  const accessToken = typeof rawToken === 'string' && rawToken.trim() ? rawToken.trim() : null
  const sessionKey = userId && accessToken ? `${userId}:${accessToken}` : null

  const [preferences, setPreferences] = useState(() => getDefaultPreferences())
  const [savedPreferences, setSavedPreferences] = useState(() => getDefaultPreferences())
  const [loadStatus, setLoadStatus] = useState(() => (sessionKey ? 'loading' : 'unauthenticated'))
  const [loadError, setLoadError] = useState('')
  const [loadAttempt, setLoadAttempt] = useState(0)
  const [saving, setSaving] = useState(false)
  const [feedback, setFeedback] = useState({ type: '', text: '' })

  const savingRef = useRef(false)
  const mountedRef = useRef(true)
  const activeSessionKeyRef = useRef(sessionKey)
  const saveAbortRef = useRef(null)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      saveAbortRef.current?.abort()
    }
  }, [])

  useEffect(() => {
    activeSessionKeyRef.current = sessionKey
    saveAbortRef.current?.abort()
    saveAbortRef.current = null
    savingRef.current = false
    setSaving(false)
  }, [sessionKey])

  useEffect(() => {
    if (!sessionKey) {
      const defaults = getDefaultPreferences()
      setPreferences(defaults)
      setSavedPreferences(defaults)
      setLoadStatus('unauthenticated')
      setLoadError('')
      setFeedback({ type: '', text: '' })
      return undefined
    }

    const controller = new AbortController()
    let active = true

    async function load() {
      setLoadStatus('loading')
      setLoadError('')
      setFeedback({ type: '', text: '' })
      try {
        const result = await fetchNotificationPreferences({
          accessToken,
          signal: controller.signal,
        })
        if (!active || !mountedRef.current || activeSessionKeyRef.current !== sessionKey) return
        setPreferences(result.preferences)
        setSavedPreferences(result.preferences)
        setLoadStatus('ready')
      } catch (err) {
        if (controller.signal.aborted || err?.name === 'AbortError') return
        if (!active || !mountedRef.current || activeSessionKeyRef.current !== sessionKey) return
        setLoadStatus('error')
        setLoadError(err?.message || 'אירעה שגיאה בטעינת העדפות ההתראות.')
      }
    }

    load()
    return () => {
      active = false
      controller.abort()
    }
  }, [sessionKey, accessToken, loadAttempt])

  const isLoading = loadStatus === 'loading'
  const isReady = loadStatus === 'ready'
  const isDirty = isReady && !arePreferencesEqual(preferences, savedPreferences)

  function handleRetryLoad() {
    setLoadAttempt(prev => prev + 1)
  }

  function handleChannelToggle(notificationType, channelKey) {
    if (!isReady || saving) return
    setFeedback({ type: '', text: '' })
    setPreferences(prev =>
      prev.map(pref => {
        if (pref.notification_type !== notificationType) return pref

        const nextValue = !pref[channelKey]
        const updated = { ...pref, [channelKey]: nextValue }
        const bothOff = !updated.email_enabled && !updated.in_app_enabled

        // When both channels are off, set frequency to 'none';
        // only restore 'immediate' when a channel is explicitly toggled ON from 'none'.
        if (bothOff) {
          updated.frequency = 'none'
        } else if (updated[channelKey] === true && updated.frequency === 'none') {
          updated.frequency = 'immediate'
        }
        return updated
      }),
    )
  }

  function handleFrequencyChange(notificationType, nextFrequency) {
    if (!isReady || saving) return
    setFeedback({ type: '', text: '' })
    setPreferences(prev =>
      prev.map(pref =>
        pref.notification_type === notificationType
          ? { ...pref, frequency: nextFrequency }
          : pref,
      ),
    )
  }

  function handleResetDefaults() {
    if (!isReady || saving) return
    setPreferences(getDefaultPreferences())
    setFeedback({
      type: 'success',
      text: 'הערכים אופסו לברירת המחדל. לחצו על "שמירת העדפות" כדי לשמור בשרת.',
    })
  }

  async function handleSave(e) {
    e.preventDefault()
    if (!sessionKey || !isReady || !isDirty || savingRef.current) return

    savingRef.current = true
    const requestSessionKey = sessionKey
    const controller = new AbortController()
    saveAbortRef.current = controller
    setSaving(true)
    setFeedback({ type: '', text: '' })

    try {
      const result = await saveNotificationPreferences(preferences, {
        accessToken,
        signal: controller.signal,
      })
      if (
        controller.signal.aborted ||
        !mountedRef.current ||
        activeSessionKeyRef.current !== requestSessionKey
      ) {
        return
      }
      setPreferences(result.preferences)
      setSavedPreferences(result.preferences)
      setFeedback({
        type: 'success',
        text: 'העדפות ההתראות נשמרו בהצלחה בשרת.',
      })
    } catch (err) {
      if (controller.signal.aborted || err?.name === 'AbortError') return
      if (!mountedRef.current || activeSessionKeyRef.current !== requestSessionKey) return
      setFeedback({
        type: 'error',
        text: err?.message || 'שמירת העדפות ההתראות נכשלה. נסו שנית.',
      })
    } finally {
      if (saveAbortRef.current === controller) {
        saveAbortRef.current = null
      }
      savingRef.current = false
      if (mountedRef.current) {
        setSaving(false)
      }
    }
  }

  if (!sessionKey) {
    return (
      <section className="notif-page" aria-labelledby="notif-settings-heading">
        <header className="notif-header">
          <div>
            <h1 id="notif-settings-heading" className="notif-title">
              הגדרות התראות אישיות
            </h1>
          </div>
        </header>
        <div className="notif-alert error" role="alert">
          יש להתחבר למערכת כדי לצפות ולעדכן את העדפות ההתראות האישיות.
        </div>
      </section>
    )
  }

  return (
    <section className="notif-page" aria-labelledby="notif-settings-heading">
      <header className="notif-header">
        <div>
          <h1 id="notif-settings-heading" className="notif-title">
            הגדרות התראות אישיות
          </h1>
          <p className="notif-subtitle">
            בחרו אילו התראות תרצו לקבל, באילו ערוצים (דוא״ל או התראה באתר), ובאיזו תדירות.
          </p>
        </div>
        <span className="notif-mode-badge api">מחובר לשרת ההתראות</span>
      </header>

      {feedback.text && (
        <div
          className={`notif-alert ${feedback.type}`}
          role={feedback.type === 'error' ? 'alert' : 'status'}
          aria-live="polite"
        >
          {feedback.text}
        </div>
      )}

      <form className="notif-card" onSubmit={handleSave}>
        {isLoading ? (
          <div className="notif-loading" role="status" aria-live="polite">
            טוען את העדפות ההתראות...
          </div>
        ) : loadStatus === 'error' ? (
          <div className="notif-error-panel" role="alert">
            <p className="notif-error-text">{loadError}</p>
            <button type="button" className="notif-btn-primary" onClick={handleRetryLoad}>
              ניסיון חוזר
            </button>
          </div>
        ) : (
          <>
            <div className="notif-list-header" aria-hidden="true">
              <span>סוג התראה</span>
              <span className="notif-col-center">דוא״ל</span>
              <span className="notif-col-center">באתר (Pop-up)</span>
              <span>תדירות שליחה</span>
            </div>

            <div>
              {preferences.map(pref => {
                const meta = TYPE_META[pref.notification_type]
                const channelsDisabled = !pref.email_enabled && !pref.in_app_enabled
                const selectId = `freq-${pref.notification_type}`

                return (
                  <div key={pref.notification_type} className="notif-row">
                    <div className="notif-row-info">
                      <h3>{meta?.label || pref.notification_type}</h3>
                      <p>{meta?.description}</p>
                    </div>

                    <div className="notif-control-cell">
                      <span className="notif-mobile-label">התראה במייל</span>
                      <button
                        type="button"
                        role="switch"
                        aria-checked={pref.email_enabled}
                        aria-label={`התראה במייל עבור ${meta?.label || pref.notification_type}`}
                        className="notif-switch"
                        disabled={saving}
                        onClick={() =>
                          handleChannelToggle(pref.notification_type, 'email_enabled')
                        }
                      >
                        <span className="notif-switch-thumb" />
                      </button>
                    </div>

                    <div className="notif-control-cell">
                      <span className="notif-mobile-label">התראה באתר</span>
                      <button
                        type="button"
                        role="switch"
                        aria-checked={pref.in_app_enabled}
                        aria-label={`התראה באתר עבור ${meta?.label || pref.notification_type}`}
                        className="notif-switch"
                        disabled={saving}
                        onClick={() =>
                          handleChannelToggle(pref.notification_type, 'in_app_enabled')
                        }
                      >
                        <span className="notif-switch-thumb" />
                      </button>
                    </div>

                    <div className="notif-select-wrap">
                      <label htmlFor={selectId} className="notif-mobile-label">
                        תדירות שליחה
                      </label>
                      <select
                        id={selectId}
                        className="notif-select"
                        aria-label={`תדירות עבור ${meta?.label || pref.notification_type}`}
                        value={channelsDisabled ? 'none' : pref.frequency}
                        disabled={saving || channelsDisabled}
                        onChange={e =>
                          handleFrequencyChange(pref.notification_type, e.target.value)
                        }
                      >
                        {FREQUENCY_OPTIONS.map(opt => (
                          <option key={opt.value} value={opt.value}>
                            {opt.label}
                          </option>
                        ))}
                      </select>
                      {channelsDisabled && (
                        <span className="notif-muted-hint">
                          הפעילו לפחות ערוץ אחד לבחירת תדירות
                        </span>
                      )}
                    </div>
                  </div>
                )
              })}
            </div>
          </>
        )}

        <footer className="notif-footer">
          <button
            type="button"
            className="notif-btn-secondary"
            onClick={handleResetDefaults}
            disabled={!isReady || saving}
          >
            איפוס לברירת מחדל
          </button>

          <div className="notif-actions">
            {isDirty && !saving && (
              <span className="notif-unsaved-hint">ישנם שינויים שלא נשמרו</span>
            )}
            <button
              type="submit"
              className="notif-btn-primary"
              disabled={!isReady || saving || !isDirty}
            >
              {saving ? 'שומר העדפות...' : 'שמירת העדפות'}
            </button>
          </div>
        </footer>
      </form>
    </section>
  )
}
