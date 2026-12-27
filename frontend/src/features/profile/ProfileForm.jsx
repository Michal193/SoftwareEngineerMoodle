import { useEffect, useRef, useState } from 'react'
import { SERVICES } from '../../api.js'
import { profileRequest } from '../auth/profile.js'
import TwoFactorSettings from './TwoFactorSettings.jsx'

export default function ProfileForm({ session, onSessionExpired }) {
  const [profile, setProfile] = useState(null)
  const [mobile, setMobile] = useState('')
  const [pending, setPending] = useState(true)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [loadAttempt, setLoadAttempt] = useState(0)
  const request = useRef(null)
  const saving = useRef(false)

  useEffect(() => {
    const controller = new AbortController()
    request.current = controller
    setProfile(null)
    setPending(true)
    setError('')
    setNotice('')
    profileRequest(SERVICES.core, session.access_token, undefined, { signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) { setProfile(data); setMobile(data.mobile || '') } })
      .catch(failure => {
        if (controller.signal.aborted) return
        if (failure.code === 'SESSION_EXPIRED') onSessionExpired()
        else setError(failure.message)
      })
      .finally(() => { if (!controller.signal.aborted) setPending(false) })
    return () => request.current?.abort()
  }, [session.access_token, onSessionExpired, loadAttempt])

  async function save(event) {
    event.preventDefault()
    if (pending || saving.current) return
    saving.current = true
    const controller = new AbortController()
    request.current = controller
    setPending(true)
    setNotice('')
    setError('')
    try {
      const data = await profileRequest(SERVICES.core, session.access_token, mobile, { signal: controller.signal })
      if (!controller.signal.aborted) {
        setProfile(previous => ({ ...previous, ...data }))
        setMobile(data.mobile || '')
        setNotice('מספר הנייד נשמר בהצלחה.')
      }
    } catch (failure) {
      if (controller.signal.aborted) return
      if (failure.code === 'SESSION_EXPIRED') onSessionExpired()
      else setError(failure.message)
    } finally {
      saving.current = false
      if (!controller.signal.aborted) setPending(false)
    }
  }

  return <main style={{ maxWidth: 480, margin: '40px auto', padding: 16 }}>
    <h1>הפרופיל שלי</h1>
    {pending && <p role="status">טוען…</p>}
    {error && <p role="alert">{error}</p>}
    {error && !profile && !pending && <button type="button" onClick={() => setLoadAttempt(attempt => attempt + 1)}>ניסיון טעינה נוסף</button>}
    {notice && <p role="status">{notice}</p>}
    {profile && <form onSubmit={save}>
      <fieldset disabled={pending} style={{ display: 'grid', gap: 12 }}>
        <legend>פרטי משתמש</legend>
        <label htmlFor="profile-name">שם מלא</label>
        <input id="profile-name" value={profile.full_name || ''} readOnly />
        <label htmlFor="profile-national-id">תעודת זהות</label>
        <input id="profile-national-id" value={profile.national_id || ''} readOnly />
        <label htmlFor="profile-email">אימייל אקדמי</label>
        <input id="profile-email" value={profile.academic_email || ''} dir="ltr" readOnly />
        <label htmlFor="profile-mobile">מספר נייד</label>
        <input id="profile-mobile" type="tel" autoComplete="tel" dir="ltr" maxLength={32}
          value={mobile} onChange={e => { setMobile(e.target.value); setNotice('') }} />
        <button type="submit">שמירת מספר נייד</button>
      </fieldset>
    </form>}
    {typeof profile?.is_2fa_enabled === 'boolean' && <TwoFactorSettings
      key={session.access_token} enabled={profile.is_2fa_enabled} token={session.access_token}
      onSessionExpired={onSessionExpired}
      onChanged={enabled => setProfile(previous => previous && { ...previous, is_2fa_enabled: enabled })} />}
  </main>
}
