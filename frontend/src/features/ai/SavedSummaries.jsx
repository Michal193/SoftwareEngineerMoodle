import { useEffect, useState } from 'react'
import { SERVICES } from '../../api.js'

const pageSize = 25
const dateFormat = new Intl.DateTimeFormat('he-IL', { dateStyle: 'medium' })
const levels = { short: 'סיכום קצר', detailed: 'סיכום מפורט' }

export default function SavedSummaries({ session, onSessionExpired }) {
  const [page, setPage] = useState(0)
  const [summaryId, setSummaryId] = useState(null)
  const [attempt, setAttempt] = useState(0)
  const [result, setResult] = useState(null)
  const target = summaryId ?? page
  const resultForTarget = result?.target === target && result.attempt === attempt &&
    result.token === session.access_token ? result : null

  useEffect(() => {
    const controller = new AbortController()
    let cancelled = false
    const timeout = setTimeout(() => controller.abort(), 12000)
    const token = session.access_token
    const path = summaryId
      ? `/${encodeURIComponent(summaryId)}`
      : `?limit=${pageSize + 1}&offset=${page * pageSize}`

    async function load() {
      try {
        const response = await fetch(`${SERVICES.ai}/api/ai/summaries${path}`, {
          headers: { Authorization: `Bearer ${token}` },
          cache: 'no-store',
          signal: controller.signal,
        })
        if (cancelled) return
        if (response.status === 401) {
          onSessionExpired()
          return
        }
        if (!response.ok) throw new Error('Saved summaries request failed')
        const data = await response.json()
        if (!cancelled) setResult({ target, attempt, token, data })
      } catch {
        if (!cancelled) setResult({ target, attempt, token, failed: true })
      } finally {
        clearTimeout(timeout)
      }
    }
    load()
    return () => {
      cancelled = true
      clearTimeout(timeout)
      controller.abort()
    }
  }, [attempt, onSessionExpired, page, session.access_token, summaryId, target])

  const rows = Array.isArray(resultForTarget?.data) ? resultForTarget.data : null
  const summary = summaryId && resultForTarget?.data

  return <main className="content-page ai-study-page">
    <h1>סיכומים שמורים</h1>
    {summaryId && <button onClick={() => setSummaryId(null)}>חזרה לרשימה</button>}
    {!resultForTarget && <p role="status">טוען סיכומים…</p>}
    {resultForTarget?.failed && <>
      <p role="alert">לא ניתן לטעון את הסיכומים כרגע.</p>
      <button onClick={() => setAttempt(attempt + 1)}>ניסיון חוזר</button>
    </>}
    {rows?.length === 0 && <p className="status-panel status-panel--empty">אין סיכומים בעמוד הזה.</p>}
    {!!rows?.length && <ul className="ai-saved-list">
      {rows.slice(0, pageSize).map(row => <li key={row.id} className="content-card ai-saved-item">
        <button onClick={() => setSummaryId(row.id)}>{row.course_name} / {row.material_name}</button>
        <span className="ai-item-meta">{levels[row.detail_level]} · <time dateTime={row.created_at}>{dateFormat.format(new Date(row.created_at))}</time></span>
      </li>)}
    </ul>}
    {!summaryId && page > 0 && <button onClick={() => setPage(page - 1)}>העמוד הקודם</button>}{' '}
    {!summaryId && rows?.length > pageSize && <button onClick={() => setPage(page + 1)}>העמוד הבא</button>}
    {summary && <article className="content-card ai-result">
      <h2>{summary.course_name} / {summary.material_name}</h2>
      <p>{levels[summary.detail_level]} · <time dateTime={summary.created_at}>{dateFormat.format(new Date(summary.created_at))}</time></p>
      <p className="ai-result-text">{summary.summary}</p>
    </article>}
  </main>
}
