import { useState } from 'react'
import { publishAssignment } from './assignmentsApi.js'

import StatusMessage from '../../components/StatusMessage.jsx'

export default function PublishAssignmentForm({ courseId, accessToken, onPublished }) {
  const [title, setTitle] = useState('')
  const [instructions, setInstructions] = useState('')
  const [dueDate, setDueDate] = useState('')
  const [topicId, setTopicId] = useState('')
  const [loading, setLoading] = useState(false)
  const [errors, setErrors] = useState({})
  const [serverError, setServerError] = useState('')
  const [notice, setNotice] = useState('')

  async function submit(event) {
    event.preventDefault()
    if (loading) return

    const nextErrors = {}
    if (!title.trim()) nextErrors.title = 'יש להזין כותרת למטלה.'
    if (!instructions.trim()) nextErrors.instructions = 'יש להזין הנחיות למטלה.'
    if (!dueDate.trim()) nextErrors.due_date = 'יש לבחור מועד הגשה.'
    else if (Number.isNaN(new Date(dueDate).getTime())) {
      nextErrors.due_date = 'יש לבחור מועד הגשה תקין.'
    }
    setErrors(nextErrors)
    setServerError('')
    setNotice('')
    if (Object.keys(nextErrors).length > 0) return

    setLoading(true)
    try {
      const result = await publishAssignment(courseId, {
        title: title.trim(),
        instructions: instructions.trim(),
        due_date: new Date(dueDate).toISOString(),
        topic_id: topicId.trim() || null,
      }, accessToken)
      onPublished(result.assignment)
      setNotice(result.notice || 'המטלה פורסמה בהצלחה.')
      setTitle('')
      setInstructions('')
      setDueDate('')
      setTopicId('')
    } catch (error) {
      setServerError(error.message || 'אירעה שגיאה בפרסום המטלה. נסו שוב.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <section dir="rtl" className="content-card">
      <h3>פרסום מטלה</h3>
      <form onSubmit={submit} noValidate aria-busy={loading}>
        <div className="field-group">
          <label htmlFor="assignment-title">כותרת המטלה</label>
          <input
            id="assignment-title"
            value={title}
            onChange={event => setTitle(event.target.value)}
            aria-invalid={Boolean(errors.title)}
            aria-describedby={errors.title ? 'assignment-title-error' : undefined}
          />
          {errors.title && <p id="assignment-title-error" role="alert">{errors.title}</p>}
        </div>
        <div className="field-group">
          <label htmlFor="assignment-instructions">הנחיות</label>
          <textarea
            id="assignment-instructions"
            value={instructions}
            onChange={event => setInstructions(event.target.value)}
            aria-invalid={Boolean(errors.instructions)}
            aria-describedby={errors.instructions ? 'assignment-instructions-error' : undefined}
          />
          {errors.instructions && (
            <p id="assignment-instructions-error" role="alert">{errors.instructions}</p>
          )}
        </div>
        <div className="field-group">
          <label htmlFor="assignment-due-date">מועד הגשה</label>
          <input
            id="assignment-due-date"
            type="datetime-local"
            value={dueDate}
            onChange={event => setDueDate(event.target.value)}
            aria-invalid={Boolean(errors.due_date)}
            aria-describedby={errors.due_date ? 'assignment-due-date-error' : undefined}
          />
          {errors.due_date && <p id="assignment-due-date-error" role="alert">{errors.due_date}</p>}
        </div>
        <div className="field-group">
          <label htmlFor="assignment-topic-id">מזהה נושא (אופציונלי)</label>
          <input
            id="assignment-topic-id"
            value={topicId}
            onChange={event => setTopicId(event.target.value)}
          />
        </div>
        <button className="primary-button" type="submit" disabled={loading}>
          {loading ? 'מפרסמת…' : 'פרסום מטלה'}
        </button>
      </form>
      {loading && <StatusMessage>שומרת את המטלה…</StatusMessage>}
      {serverError && <StatusMessage tone="error">{serverError}</StatusMessage>}
      {notice && <StatusMessage tone="success">{notice}</StatusMessage>}
    </section>
  )
}
