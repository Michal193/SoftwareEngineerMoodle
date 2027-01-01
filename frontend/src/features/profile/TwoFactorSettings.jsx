import { useEffect, useRef, useState } from 'react'
import { SERVICES } from '../../api.js'
import OtpPrompt from '../auth/OtpPrompt.jsx'
import { OTP_UNAVAILABLE, readPendingChallenge, twoFactorRequest } from '../auth/twoFactor.js'

export default function TwoFactorSettings({ enabled, token, onChanged, onSessionExpired }) {
  const [enrollment, setEnrollment] = useState(null)
  const [pending, setPending] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const request = useRef(null)
  useEffect(() => () => request.current?.abort(), [])

  async function toggle() {
    if (request.current || enrollment) return
    const controller = new AbortController()
    request.current = controller
    setPending(true)
    setError('')
    setNotice('')
    try {
      const value = await twoFactorRequest(SERVICES.core, enabled ? 'settings' : 'enrollment/start', {
        token, method: enabled ? 'DELETE' : 'POST', signal: controller.signal,
      })
      if (controller.signal.aborted) return
      if (!enabled) {
        setEnrollment(readPendingChallenge(value))
      } else {
        if (value?.is_2fa_enabled !== false) throw new Error(OTP_UNAVAILABLE)
        onChanged(false)
        setNotice('האימות הדו־שלבי כובה.')
      }
    } catch (failure) {
      if (controller.signal.aborted) return
      if (failure.code === 'SESSION_EXPIRED') onSessionExpired()
      else setError(failure.message)
    } finally {
      request.current = null
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return <section dir="rtl" aria-labelledby="profile-2fa-title" aria-busy={pending}>
    <h2 id="profile-2fa-title">אימות דו־שלבי</h2>
    <button type="button" role="switch" aria-label="אימות דו־שלבי" aria-checked={enabled}
      disabled={pending || !!enrollment} onClick={toggle}>{enabled ? 'פעיל' : 'כבוי'}</button>
    {pending && <p role="status">מעדכנים את הגדרת האימות…</p>}
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
    {enrollment && <OtpPrompt baseUrl={SERVICES.core} purpose="enrollment" challenge={enrollment}
      token={token} onSessionExpired={onSessionExpired} onCancel={() => setEnrollment(null)}
      onVerified={value => {
        if (value?.is_2fa_enabled !== true) throw new Error(OTP_UNAVAILABLE)
        onChanged(true)
        setEnrollment(null)
        setNotice('האימות הדו־שלבי הופעל.')
      }} />}
  </section>
}
