import { useEffect, useState } from 'react'
import { fetchAssignmentSubmissions } from './submissionsApi.js'

function safeHttpsUrl(value) {
  if (typeof value !== 'string') return null

  try {
    const url = new URL(value)
    if (url.protocol !== 'https:' || url.username || url.password) return null
    return url.href
  } catch {
    return null
  }
}

function formatSubmittedAt(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? 'תאריך לא זמין' : date.toLocaleString('he-IL')
}

export default function AssignmentSubmissionsSection({
  courseId,
  assignmentId,
  accessToken,
}) {
  const [courseInput, setCourseInput] = useState(courseId ?? '')
  const [assignmentInput, setAssignmentInput] = useState(assignmentId ?? '')
  const [submissions, setSubmissions] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    setCourseInput(courseId ?? '')
  }, [courseId])

  useEffect(() => {
    setAssignmentInput(assignmentId ?? '')
  }, [assignmentId])

  async function loadSubmissions(event) {
    event.preventDefault()
    const selectedCourseId = courseInput.trim()
    const selectedAssignmentId = assignmentInput.trim()

    if (!selectedCourseId || !selectedAssignmentId) {
      setSubmissions(null)
      setError('יש להזין מזהה קורס ומזהה מטלה.')
      return
    }

    setLoading(true)
    setError('')
    setSubmissions(null)

    try {
      const result = await fetchAssignmentSubmissions({
        courseId: selectedCourseId,
        assignmentId: selectedAssignmentId,
        accessToken,
      })
      setSubmissions(result)
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : 'אירעה שגיאה בטעינת ההגשות.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <section dir="rtl" aria-labelledby="assignment-submissions-heading">
      <h2 id="assignment-submissions-heading">הגשות מטלה</h2>
      <p>
        תצוגת מרצה זמנית.
      </p>

      <form onSubmit={loadSubmissions}>
        {/* TODO (Team Core): replace the course ID text field when the course-selection/list API is available. */}
        <label>
          מזהה קורס
          <input
            name="courseId"
            value={courseInput}
            onChange={event => setCourseInput(event.target.value)}
          />
        </label>
        {' '}
        {/* TODO (Team 1 / backend-courses): keep assignment ID as free text until an assignments-list GET endpoint exists; currently only POST /api/courses/{course_id}/assignments is available. */}
        <label>
          מזהה מטלה
          <input
            name="assignmentId"
            value={assignmentInput}
            onChange={event => setAssignmentInput(event.target.value)}
          />
        </label>
        {' '}
        <button type="submit" disabled={loading}>
          הצגת הגשות
        </button>
      </form>

      {loading && <p role="status">טוען הגשות…</p>}
      {error && <p role="alert">{error}</p>}

      {submissions?.length === 0 && <p role="status">אין עדיין הגשות למטלה זו.</p>}

      {submissions?.length > 0 && (
        <table>
          <caption>הגשות הסטודנטים למטלה</caption>
          <thead>
            <tr>
              <th scope="col">שם הסטודנטית</th>
              <th scope="col">מועד הגשה</th>
              <th scope="col">קובץ</th>
            </tr>
          </thead>
          <tbody>
            {submissions.map(submission => {
              const fileUrl = safeHttpsUrl(submission?.file_url)
              return (
                <tr key={submission.id}>
                  <td>{submission.student_name}</td>
                  <td>{formatSubmittedAt(submission.submitted_at)}</td>
                  <td>
                    {fileUrl ? (
                      <a href={fileUrl} target="_blank" rel="noopener noreferrer">
                        {submission.file_name || 'פתיחת קובץ'}
                      </a>
                    ) : (
                      <span>{submission?.file_url ? 'קישור לקובץ אינו תקין' : 'אין קובץ מצורף'}</span>
                    )}
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}
    </section>
  )
}
