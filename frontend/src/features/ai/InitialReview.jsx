// Tasks 144 and 286 (US 83): the staff member picks a submission and runs the first AI review.
// The result is a draft: it is approved or rejected in the "AI feedback approval" screen.
import { useEffect, useRef, useState } from 'react'
import { getAssignments } from '../courses/assignmentsApi.js'
import { STAFF } from '../courses/courseRoles.js'
import { getMyCourses } from '../courses/coursesApi.js'
import { fetchAssignmentSubmissions } from '../courses/submissionsApi.js'
import { analyzeSubmission, GENERIC_ERROR } from './initialReviewApi.js'

const TIMEOUT_MS = 90000

export default function InitialReview({ accessToken, onSessionExpired }) {
  const [courses, setCourses] = useState([])
  const [courseId, setCourseId] = useState('')
  const [assignments, setAssignments] = useState([])
  const [assignmentId, setAssignmentId] = useState('')
  const [submissions, setSubmissions] = useState([])
  const [submissionId, setSubmissionId] = useState('')
  const [isProcessing, setIsProcessing] = useState(false)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const running = useRef(null)
  const latestList = useRef(0) // an answer to a selection that was replaced is ignored

  async function loadList(request, onResult) {
    const requestId = ++latestList.current
    setError('')
    try {
      const list = await request()
      if (requestId === latestList.current) onResult(list)
    } catch (e) {
      if (requestId !== latestList.current) return
      if (e.status === 401) onSessionExpired?.()
      setError(GENERIC_ERROR)
    }
  }

  useEffect(() => {
    loadList(() => getMyCourses(accessToken), list => setCourses(list.filter(c => STAFF.includes(c.role))))
  }, [accessToken])

  function clearResult() {
    setResult(null)
    setError('')
  }

  function selectCourse(id) {
    clearResult()
    setCourseId(id)
    setAssignments([])
    setAssignmentId('')
    setSubmissions([])
    setSubmissionId('')
    latestList.current += 1
    if (id) loadList(() => getAssignments(id, accessToken), setAssignments)
  }

  function selectAssignment(id) {
    clearResult()
    setAssignmentId(id)
    setSubmissions([])
    setSubmissionId('')
    latestList.current += 1
    if (id) loadList(() => fetchAssignmentSubmissions({ courseId, assignmentId: id, accessToken }), setSubmissions)
  }

  // Leaving the screen cancels the request.
  useEffect(() => () => running.current?.abort('left'), [])

  async function start(event) {
    event.preventDefault()
    if (running.current) return // a double click must not start two reviews

    clearResult()

    const controller = new AbortController()
    running.current = controller
    const timer = setTimeout(() => controller.abort('timeout'), TIMEOUT_MS)
    setIsProcessing(true)
    try {
      const data = await analyzeSubmission({
        submissionId, courseId, assignmentId, accessToken, signal: controller.signal,
      })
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
          קורס{' '}
          <select value={courseId} disabled={isProcessing} onChange={e => selectCourse(e.target.value)}>
            <option value="">בחירת קורס</option>
            {courses.map(c => <option key={c.id} value={c.id}>{c.title}</option>)}
          </select>
        </label>{' '}
        <label>
          מטלה{' '}
          <select value={assignmentId} disabled={isProcessing || !courseId} onChange={e => selectAssignment(e.target.value)}>
            <option value="">בחירת מטלה</option>
            {assignments.map(a => <option key={a.id} value={a.id}>{a.title}</option>)}
          </select>
        </label>{' '}
        <label>
          הגשה{' '}
          <select
            value={submissionId}
            disabled={isProcessing || !assignmentId}
            onChange={e => { clearResult(); setSubmissionId(e.target.value) }}
          >
            <option value="">בחירת הגשה</option>
            {submissions.map(s => <option key={s.id} value={s.id}>{s.student_name}</option>)}
          </select>
        </label>{' '}
        <button type="submit" disabled={isProcessing || !submissionId}>
          הפעלת בדיקה ראשונית
        </button>
      </form>

      {isProcessing && (
        <p role="status">
          <progress aria-label="הבדיקה פועלת" /> הבינה המלאכותית בודקת את ההגשה, נא להמתין…
        </p>
      )}
      {error && <p role="alert" style={{ color: 'crimson' }}>{error}</p>}
      {result && (
        <div role="status">
          <h3>טיוטת משוב – דורשת בדיקה ואישור</h3>
          <p style={{ whiteSpace: 'pre-wrap' }}>{result.feedbackText}</p>
          <p>ציון מוצע: {result.suggestedScore ?? 'אין (לא הוגדרו קריטריונים לציון)'}</p>
          <p>
            הטיוטה נשמרה וממתינה לאישור במסך "אישור משוב AI". היא לא פורסמה לסטודנט
            והציון הרשמי לא השתנה.
          </p>
        </div>
      )}
    </section>
  )
}
