import { useCallback, useEffect, useRef, useState } from 'react'
import { SERVICES } from '../../api.js'
import { fetchSecurityLog } from './securityLogApi.js'

const PAGE_SIZE = 50

function formatTime(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? String(value ?? '') : date.toLocaleString('he-IL')
}

// Admin dashboard table of blocked access attempts (401 / 403, tag SECURITY) - #259.
// Everything is rendered as text (React escapes it), so a hostile URL cannot inject markup.
export default function SecurityLogTable({ session, onSessionExpired, fetcher }) {
  const [rows, setRows] = useState([])
  const [nextBefore, setNextBefore] = useState(null)
  const [status, setStatus] = useState('loading') // loading | ready | error
  const [message, setMessage] = useState('')
  const [loadingMore, setLoadingMore] = useState(false)
  const [statusCode, setStatusCode] = useState('') // '' = both
  const heading = useRef(null)

  const load = useCallback(async (before, signal) => {
    try {
      const page = await fetchSecurityLog(SERVICES.core, session.access_token,
        { limit: PAGE_SIZE, before, statusCode, fetcher, signal })
      setRows(previous => (before === undefined ? page.rows : [...previous, ...page.rows]))
      setNextBefore(page.nextBefore)
      setStatus('ready')
    } catch (error) {
      if (signal?.aborted) return
      if (error.code === 'SESSION_EXPIRED') { onSessionExpired?.(); return }
      setMessage(error.message)
      setStatus('error')
    }
  }, [session.access_token, fetcher, onSessionExpired, statusCode])

  useEffect(() => {
    const controller = new AbortController()
    setStatus('loading')
    load(undefined, controller.signal)
    return () => controller.abort()
  }, [load])

  useEffect(() => { heading.current?.focus() }, [])

  async function loadMore() {
    setLoadingMore(true)
    await load(nextBefore)
    setLoadingMore(false)
  }

  return <section aria-labelledby="security-log-heading">
    <h1 id="security-log-heading" ref={heading} tabIndex={-1}>יומן אבטחה</h1>
    <p>ניסיונות גישה שנחסמו (401 – לא מחוברת, 403 – אין הרשאה), מהחדש לישן.</p>
    <label>סינון לפי קוד{' '}
      <select value={statusCode} onChange={event => setStatusCode(event.target.value)} disabled={loadingMore}>
        <option value="">הכול</option>
        <option value="401">401 – לא מחוברת</option>
        <option value="403">403 – אין הרשאה</option>
      </select>
    </label>

    {status === 'loading' && <p role="status">טוען את יומן האבטחה…</p>}

    {status === 'error' && <>
      <p role="alert">{message}</p>
      <button type="button" onClick={() => { setStatus('loading'); load(undefined) }}>נסו שוב</button>
    </>}

    {status === 'ready' && rows.length === 0 && <p role="status">{nextBefore === null
      ? 'לא נרשמו ניסיונות גישה חסומים.'
      : 'לא נמצאו ניסיונות ברשומות האחרונות. אפשר לחפש ברשומות ישנות יותר.'}</p>}

    {status === 'ready' && rows.length > 0 &&
      <table>
        <caption>ניסיונות גישה חסומים</caption>
        <thead>
          <tr>
            <th scope="col">זמן</th>
            <th scope="col">תגית</th>
            <th scope="col">משתמש</th>
            <th scope="col">קוד</th>
            <th scope="col">שיטה</th>
            <th scope="col">כתובת</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(row => <tr key={row.id}>
            <td>{formatTime(row.created_at)}</td>
            <td>{row.tag}</td>
            <td dir="ltr">{row.user_id ?? 'אנונימי / לא מאומת'}</td>
            <td>{row.status_code}</td>
            <td dir="ltr">{row.http_method}</td>
            <td dir="ltr">{row.attempted_url}</td>
          </tr>)}
        </tbody>
      </table>}

    {status === 'ready' && nextBefore !== null &&
      <button type="button" onClick={loadMore} disabled={loadingMore}>
        {loadingMore ? 'טוען…' : 'טעינת רשומות ישנות יותר'}
      </button>}
  </section>
}
