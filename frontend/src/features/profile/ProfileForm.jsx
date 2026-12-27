import { useEffect, useRef, useState } from 'react'
import StatusMessage from '../../components/StatusMessage.jsx'
import { SERVICES } from '../../api.js'
import { profileRequest } from '../auth/profile.js'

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
        setProfile(data)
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

  return <main className="content-page content-page--form">
    <h1>הפרופיל שלי</h1>
    {pending && <StatusMessage>טוען פרופיל…</StatusMessage>}
    {error && <StatusMessage tone="error">{error}</StatusMessage>}
    {error && !profile && !pending && <button type="button" onClick={() => setLoadAttempt(attempt => attempt + 1)}>ניסיון טעינה נוסף</button>}
    {notice && <StatusMessage tone="success">{notice}</StatusMessage>}
    {profile && <form className="content-card" onSubmit={save}>
      <fieldset disabled={pending} className="field-stack">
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
  </main>
}
