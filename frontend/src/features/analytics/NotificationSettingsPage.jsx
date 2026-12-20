import { useEffect, useRef, useState } from 'react'
import {
  FREQUENCY_OPTIONS,
  NOTIFICATION_TYPES,
  fetchNotificationPreferences,
  getDefaultPreferences,
  saveNotificationPreferences,
} from './notificationPreferencesApi.js'
import './NotificationSettingsPage.css'

const TYPE_META = Object.fromEntries(NOTIFICATION_TYPES.map(item => [item.type, item]))

export default function NotificationSettingsPage({ session }) {
  const rawUserId = session?.user?.id
  const userId = typeof rawUserId === 'string' && rawUserId.trim() ? rawUserId.trim() : null

  const [preferences, setPreferences] = useState(() => getDefaultPreferences())
  const [loading, setLoading] = useState(Boolean(userId))
  const [saving, setSaving] = useState(false)
  const [dataSource, setDataSource] = useState('local')
  const [feedback, setFeedback] = useState({ type: '', text: '' })

  const savingRef = useRef(false)
  const mountedRef = useRef(true)
  const latestUserIdRef = useRef(userId)

  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  useEffect(() => {
    latestUserIdRef.current = userId
    savingRef.current = false
    setSaving(false)
  }, [userId])

  useEffect(() => {
    if (!userId) {
      setPreferences(getDefaultPreferences())
      setLoading(false)
      setFeedback({ type: '', text: '' })
      return undefined
    }

    let active = true

    async function load() {
      setLoading(true)
      setFeedback({ type: '', text: '' })
      try {
        const result = await fetchNotificationPreferences(userId)
        if (!active || !mountedRef.current) return
        setPreferences(result.preferences)
        setDataSource(result.source)
      } catch (err) {
        if (!active || !mountedRef.current) return
        setFeedback({
          type: 'error',
          text: err?.message || 'אירעה שגיאה בטעינת העדפות ההתראות.',
        })
      } finally {
        if (active && mountedRef.current) setLoading(false)
      }
    }

    load()
    return () => {
      active = false
    }
  }, [userId])

  function handleChannelToggle(notificationType, channelKey) {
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
    setPreferences(getDefaultPreferences())
    setFeedback({
      type: 'success',
      text: 'הערכים אופסו לברירת המחדל. לחצו על "שמירת העדפות" כדי לשמור.',
    })
  }

  async function handleSave(e) {
    e.preventDefault()
    if (!userId || savingRef.current) return

    savingRef.current = true
    const activeUserId = userId
    setSaving(true)
    setFeedback({ type: '', text: '' })

    try {
      const result = await saveNotificationPreferences(activeUserId, preferences)
      if (!mountedRef.current || latestUserIdRef.current !== activeUserId) return
      setPreferences(result.preferences)
      setDataSource(result.source)
      setFeedback({
        type: 'success',
        text:
          result.source === 'api'
            ? 'העדפות ההתראות נשמרו בהצלחה בשרת.'
            : 'העדפות ההתראות נשמרו מקומית (מצב תצוגה מקדימה עד לחיבור ה-API).',
      })
    } catch (err) {
      if (!mountedRef.current || latestUserIdRef.current !== activeUserId) return
      setFeedback({
        type: 'error',
        text: err?.message || 'שמירת העדפות ההתראות נכשלה. נסו שנית.',
      })
    } finally {
      savingRef.current = false
      if (mountedRef.current) {
        setSaving(false)
      }
    }
  }

  if (!userId) {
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
        <span className={`notif-mode-badge ${dataSource === 'api' ? 'api' : ''}`}>
          {dataSource === 'api' ? 'מחובר לשרת ההתראות' : 'שמירה מקומית (LocalStorage)'}
        </span>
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
        {loading ? (
          <div className="notif-loading">טוען את העדפות ההתראות...</div>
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
            disabled={loading || saving}
          >
            איפוס לברירת מחדל
          </button>

          <div className="notif-actions">
            <button
              type="submit"
              className="notif-btn-primary"
              disabled={loading || saving}
            >
              {saving ? 'שומר העדפות...' : 'שמירת העדפות'}
            </button>
          </div>
        </footer>
      </form>
    </section>
  )
}
