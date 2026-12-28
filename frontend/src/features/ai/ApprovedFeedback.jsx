// Task 159: the student sees the feedback and score only after the lecturer's final approval (US 87).
// The database (RLS) is what enforces this: a student can only read her own approved rows.
// The filter on status here is a second safety net, not the protection itself.
import { useEffect, useState } from 'react'
import { listFeedback } from './feedbackApi.js'

export default function ApprovedFeedback({ accessToken, onSessionExpired }) {
  const [reload, setReload] = useState(0)
  const [items, setItems] = useState([])
  const [isLoading, setIsLoading] = useState(true)
  const [error, setError] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    setIsLoading(true)
    setError('')
    setItems([])

    listFeedback('approved', accessToken, controller.signal)
      .then(data => {
        if (controller.signal.aborted) return
        if (!Array.isArray(data)) throw new Error('התקבלו נתונים לא תקינים.')
        setItems(data.filter(item => item?.status === 'approved'))
      })
      .catch(e => {
        if (controller.signal.aborted) return
        if (e.status === 401) return onSessionExpired?.()
        setError(e.message)
      })
      .finally(() => {
        if (!controller.signal.aborted) setIsLoading(false)
      })

    return () => controller.abort()
  }, [reload, accessToken, onSessionExpired])

  return (
    <section dir="rtl" className="content-page ai-study-page">
      <div className="ai-page-heading">
        <h1>ציון ומשוב מאושר</h1>
        <button type="button" disabled={isLoading} onClick={() => setReload(n => n + 1)}>רענון</button>
      </div>

      {isLoading && <p role="status">טוען משוב…</p>}
      {error && <p role="alert" className="error-text">{error}</p>}
      {!isLoading && !error && items.length === 0 && <p className="status-panel status-panel--empty">עדיין אין משוב מאושר להצגה.</p>}

      {items.map(item => (
        <article className="content-card ai-result" key={item.id}>
          <h2>מטלה {item.assignment_id} · הגשה {item.submission_id}</h2>
          <p className="ai-score"><strong>ציון: {Number(item.score)}</strong></p>
          <p className="ai-result-text">{item.feedback_text}</p>
        </article>
      ))}
    </section>
  )
}
