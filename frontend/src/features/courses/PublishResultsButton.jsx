import { useState } from 'react'
import { publishResults } from './quizTakingApi.js'

// US 68: the course staff publishes the results of a quiz that closed. Only then students see their grades.
export default function PublishResultsButton({ courseId, quiz, accessToken, onPublished }) {
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  async function publish() {
    setSaving(true)
    setError('')
    try {
      onPublished(await publishResults(courseId, quiz.id, accessToken))
    } catch (requestError) {
      setError(requestError.detail === 'Quiz has not closed yet'
        ? 'אפשר לפרסם את התוצאות רק אחרי שהבוחן נסגר.'
        : requestError.message)
    } finally {
      setSaving(false)
    }
  }

  if (!quiz.is_published) return null
  if (quiz.results_published) return <p role="status">התוצאות פורסמו לסטודנטים.</p>
  return (
    <p>
      <button type="button" aria-label={`פרסום התוצאות של ${quiz.title}`} onClick={publish} disabled={saving}>
        {saving ? 'מפרסם…' : 'פרסום התוצאות'}
      </button>
      {error && <span role="alert"> {error}</span>}
    </p>
  )
}
