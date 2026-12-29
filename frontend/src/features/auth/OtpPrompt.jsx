import { useEffect, useId, useRef, useState } from 'react'
import { readPendingChallenge, twoFactorRequest } from './twoFactor.js'

export default function OtpPrompt({ baseUrl, purpose, challenge, token, onVerified, onCancel,
  onSessionExpired }) {
  const fieldId = useId()
  const [current, setCurrent] = useState(challenge)
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [remaining, setRemaining] = useState(Math.ceil(challenge.retry_after_seconds))
  const request = useRef(null)
  const deadline = useRef(Date.now() + challenge.retry_after_seconds * 1000)

  useEffect(() => {
    const timer = setInterval(() => setRemaining(Math.max(0, Math.ceil((deadline.current - Date.now()) / 1000))), 250)
    return () => { clearInterval(timer); request.current?.abort() }
  }, [])

  function startCooldown(seconds) {
    deadline.current = Date.now() + seconds * 1000
    setRemaining(Math.max(0, Math.ceil(seconds)))
  }

  async function send(action) {
    if (request.current) return
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const response = await twoFactorRequest(baseUrl, `${purpose}/${action}`, {
        token, signal: controller.signal,
        body: { challenge_id: current.challenge_id, ...(action === 'verify' ? { code } : {}) },
      })
      if (controller.signal.aborted) return
      if (action === 'verify') {
        onVerified(response)
      } else {
        const updated = readPendingChallenge(response)
        setCurrent(updated)
        setCode('')
        startCooldown(updated.retry_after_seconds)
        setNotice('קוד חדש נשלח לאימייל שלך.')
      }
    } catch (failure) {
      if (controller.signal.aborted) return
      if (failure.code === 'SESSION_EXPIRED' && onSessionExpired) onSessionExpired()
      else setError(failure.message)
      if (Number.isFinite(failure.retryAfter)) startCooldown(failure.retryAfter)
    } finally {
      request.current = null
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  return <form dir="rtl" aria-busy={busy} onSubmit={event => { event.preventDefault(); if (code.length === 6) send('verify') }}>
    <p>הזיני את הקוד בן שש הספרות שנשלח לאימייל שלך.</p>
    <label htmlFor={fieldId}>קוד אימות</label>
    <input id={fieldId} value={code} onChange={event => setCode(event.target.value.replace(/[^0-9]/g, '').slice(0, 6))}
      inputMode="numeric" autoComplete="one-time-code" dir="ltr" disabled={busy} autoFocus />
    <button type="submit" disabled={busy || code.length !== 6}>{busy ? 'ממתינים…' : 'אימות הקוד'}</button>
    <button type="button" onClick={() => send('resend')} disabled={busy || remaining > 0}>
      {remaining > 0 ? `שליחה מחדש בעוד ${remaining} שניות` : 'שליחת קוד מחדש'}
    </button>
    <button type="button" onClick={onCancel}>חזרה</button>
    {error && <p role="alert">{error}</p>}
    {notice && <p role="status">{notice}</p>}
  </form>
}
