// Task 144: button that starts the first review of a submission, with a processing indicator (US 83).
// The server prepares the file (tasks 141-142). The AI analysis itself is not built yet,
// so this screen only says that the file is ready and never shows made-up feedback.
// No service lists the submissions yet, so the staff member types the submission ID.
import { useEffect, useRef, useState } from 'react'
import { GENERIC_ERROR, prepareSubmission } from './initialReviewApi.js'

const ID_PATTERN = /^[A-Za-z0-9-]{1,64}$/
const TIMEOUT_MS = 60000

export default function InitialReview({ accessToken, onSessionExpired }) {
  const [submissionId, setSubmissionId] = useState('')
  const [isProcessing, setIsProcessing] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const running = useRef(null)

  // Leaving the screen cancels the request.
  useEffect(() => () => running.current?.abort('left'), [])

  async function start(event) {
    event.preventDefault()
    if (running.current) return // a double click must not start two reviews

    const id = submissionId.trim()
    setResult(null)
    setError('')
    if (!ID_PATTERN.test(id)) {
      setError('מזהה ההגשה יכול להכיל רק אותיות באנגלית, ספרות ומקף (עד 64 תווים).')
      return
    }

    const controller = new AbortController()
    running.current = controller
    const timer = setTimeout(() => controller.abort('timeout'), TIMEOUT_MS)
    setIsProcessing(true)
    try {
      const data = await prepareSubmission(id, accessToken, controller.signal)
      if (!controller.signal.aborted) setResult(data)
    } catch (e) {
      if (controller.signal.reason === 'left') return
      if (e.status === 401) onSessionExpired?.()
      setError(e.name === 'AbortError' || controller.signal.aborted ? GENERIC_ERROR : e.message)
    } finally {
      clearTimeout(timer)
      running.current = null
      setIsProcessing(false)
    }
  }

  return (
    <section dir="rtl" aria-labelledby="initial-review-heading">
      <h2 id="initial-review-heading">בדיקה ראשונית של הגשה</h2>
      <form onSubmit={start} aria-busy={isProcessing} noValidate>
        <label>
          מזהה הגשה{' '}
          <input
            dir="ltr"
            value={submissionId}
            maxLength={64}
            disabled={isProcessing}
            onChange={e => {
              setSubmissionId(e.target.value)
              setResult(null)
              setError('')
            }}
          />
        </label>{' '}
        <button type="submit" disabled={isProcessing || !submissionId.trim()}>
          הפעלת בדיקה ראשונית
        </button>
      </form>

      {isProcessing && (
        <p role="status">
          <progress aria-label="הקובץ בהכנה" /> מכינים את קובץ ההגשה לניתוח, נא להמתין…
        </p>
      )}
      {error && <p role="alert" style={{ color: 'crimson' }}>{error}</p>}
      {result && (
        <p role="status">
          הקובץ <bdi>{result.fileName}</bdi> נקרא בהצלחה ({result.characters} תווים) ומוכן לניתוח.
          שלב הניתוח של ה-AI עדיין לא חובר, ולכן לא נוצר משוב. ההגשה לא שונתה.
        </p>
      )}
    </section>
  )
}
