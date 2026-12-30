import { useEffect, useRef, useState } from 'react'
import { getAssignments } from './assignmentsApi.js'
import { STAFF } from './courseRoles.js'
import { getMyCourses } from './coursesApi.js'
import SubmissionViewer from './SubmissionViewer.jsx'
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

// The lecturer picks one of her courses and then an assignment of that course.
// This only controls the display: the server and the database check the access again.
export default function AssignmentSubmissionsSection({ accessToken }) {
  const [courses, setCourses] = useState(null) // null until the list arrives
  const [courseId, setCourseId] = useState('')
  const [assignments, setAssignments] = useState(null)
  const [assignmentId, setAssignmentId] = useState('')
  const [submissions, setSubmissions] = useState(null)
  const [viewedIndex, setViewedIndex] = useState(null) // the submission shown in the viewer
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const latestRequest = useRef(0) // an answer to a selection that was replaced is ignored

  // Runs one request, and shows its result only if nothing newer was requested meanwhile.
  async function load(request, onResult) {
    const requestId = ++latestRequest.current
    setLoading(true)
    setError('')
    try {
      const result = await request()
      if (requestId === latestRequest.current) onResult(result)
    } catch (requestError) {
      if (requestId === latestRequest.current) setError(requestError.message)
    } finally {
      if (requestId === latestRequest.current) setLoading(false)
    }
  }

  function loadCourses() {
    return load(
      () => getMyCourses(accessToken),
      result => setCourses(result.filter(course => STAFF.includes(course.role))),
    )
  }

  function selectCourse(id) {
    setCourseId(id)
    setAssignments(null)
    setAssignmentId('')
    setSubmissions(null)
    setViewedIndex(null)
    if (id) return load(() => getAssignments(id, accessToken), setAssignments)
    latestRequest.current += 1
    setLoading(false)
    setError('')
  }

  function selectAssignment(id) {
    latestRequest.current += 1
    setLoading(false)
    setError('')
    setAssignmentId(id)
    setSubmissions(null)
    setViewedIndex(null)
  }

  function loadSubmissions(event) {
    event.preventDefault()
    setSubmissions(null)
    setViewedIndex(null)
    return load(
      () => fetchAssignmentSubmissions({ courseId, assignmentId, accessToken }),
      setSubmissions,
    )
  }

  useEffect(() => {
    loadCourses()
  }, [accessToken])

  return (
    <section dir="rtl" aria-labelledby="assignment-submissions-heading">
      <h2 id="assignment-submissions-heading">הגשות מטלה</h2>

      {courses?.length === 0 && <p>אין קורסים שבהם יש לך תפקיד הוראה.</p>}
      {courses?.length > 0 && (
        <form onSubmit={loadSubmissions}>
          <label>
            קורס:{' '}
            <select value={courseId} onChange={event => selectCourse(event.target.value)}>
              <option value="">בחירת קורס</option>
              {courses.map(course => <option key={course.id} value={course.id}>{course.title}</option>)}
            </select>
          </label>{' '}
          {assignments?.length > 0 && (
            <label>
              מטלה:{' '}
              <select value={assignmentId} onChange={event => selectAssignment(event.target.value)}>
                <option value="">בחירת מטלה</option>
                {assignments.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
              </select>
            </label>
          )}{' '}
          <button type="submit" disabled={loading || !assignmentId}>הצגת הגשות</button>
        </form>
      )}
      {assignments?.length === 0 && <p>עדיין לא פורסמו מטלות בקורס זה.</p>}

      {loading && <p role="status">טוען…</p>}
      {error && <p role="alert">{error}</p>}
      {error && !loading && !assignmentId && (
        <button type="button" onClick={() => (courseId ? selectCourse(courseId) : loadCourses())}>
          ניסיון חוזר
        </button>
      )}

      {submissions?.length === 0 && <p role="status">אין עדיין הגשות למטלה זו.</p>}

      {submissions?.length > 0 && (
        <table>
          <caption>הגשות הסטודנטים למטלה</caption>
          <thead>
            <tr>
              <th scope="col">שם הסטודנטית</th>
              <th scope="col">מועד הגשה</th>
              <th scope="col">קובץ</th>
              <th scope="col">צפייה</th>
            </tr>
          </thead>
          <tbody>
            {submissions.map((submission, index) => {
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
                  <td>
                    <button
                      type="button"
                      aria-label={`צפייה בהגשה של ${submission.student_name}`}
                      onClick={() => setViewedIndex(index)}
                    >
                      צפייה
                    </button>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      )}

      {viewedIndex !== null && submissions && (
        <SubmissionViewer
          submissions={submissions}
          index={viewedIndex}
          onIndexChange={setViewedIndex}
          accessToken={accessToken}
          onClose={() => setViewedIndex(null)}
        />
      )}
    </section>
  )
}
