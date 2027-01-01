import { useState } from 'react'
import { publishQuiz } from './quizzesApi.js'
import { parseWindow, toLocalInput } from './quizWindow.js'

// US 66: chooses when the quiz opens and closes, and publishes it. After publishing, the same form
// changes the window. The server checks everything again, including the questions of the quiz.
export default function PublishQuizForm({ courseId, quiz, accessToken, onPublished }) {
  const [opens, setOpens] = useState(toLocalInput(quiz.opens_at))
  const [closes, setCloses] = useState(toLocalInput(quiz.closes_at))
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [saving, setSaving] = useState(false)
  const errorId = `publish-error-${quiz.id}`

  async function submit(event) {
    event.preventDefault()
    if (saving) return
    setNotice('')
    const window = parseWindow(opens, closes)
    setError(window.error ?? '')
    if (window.error) return

    setSaving(true)
    try {
      onPublished(await publishQuiz(courseId, quiz.id, window, accessToken))
      setNotice(quiz.is_published ? 'המועדים עודכנו.' : 'הבוחן פורסם.')
    } catch (requestError) {
      setError(requestError.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <form onSubmit={submit} noValidate aria-label={`פרסום ${quiz.title}`} aria-describedby={error ? errorId : undefined}>
      <label>
        פתיחה:{' '}
        <input type="datetime-local" value={opens} onChange={event => setOpens(event.target.value)} />
      </label>{' '}
      <label>
        סגירה:{' '}
        <input type="datetime-local" value={closes} onChange={event => setCloses(event.target.value)} />
      </label>{' '}
      <button type="submit" disabled={saving}>
        {saving ? 'שומר…' : quiz.is_published ? 'עדכון המועדים' : 'פרסום הבוחן'}
      </button>
      {error && <p id={errorId} role="alert" style={{ color: 'crimson' }}>{error}</p>}
      {notice && <p role="status">{notice}</p>}
    </form>
  )
}
