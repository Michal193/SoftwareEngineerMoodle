import { useEffect, useRef, useState } from 'react'
import { getAssignments } from './assignmentsApi.js'
import { ROLE_NAMES, STAFF } from './courseRoles.js'
import { getMyCourses } from './coursesApi.js'
import ErrorBoundary from './ErrorBoundary.jsx'
import StatusMessage from '../../components/StatusMessage.jsx'
import PublishAssignmentForm from './PublishAssignmentForm.jsx'

function formatDueDate(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('he-IL')
}

// AB#281: a crash in this screen shows a message instead of a blank page.
export default function CourseAssignmentsSection({ session }) {
  return <ErrorBoundary><AssignmentsContent session={session} /></ErrorBoundary>
}

function AssignmentsContent({ session }) {
  const accessToken = session?.access_token
  const [courses, setCourses] = useState(null) // null until the list arrives
  const [courseId, setCourseId] = useState('')
  const latestCourse = useRef('') // an answer for a course that was replaced is ignored
  const [assignments, setAssignments] = useState([])
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const course = courses?.find(item => item.id === courseId)
  // Only decides what to display. backend-courses and the database check every action again.
  const canPublish = STAFF.includes(course?.role) && STAFF.includes(session?.user?.role)

  async function loadCourses() {
    setLoading(true)
    setError('')
    try {
      const result = await getMyCourses(accessToken)
      setCourses(result)
      if (result.length) selectCourse(result[0].id)
      else setLoading(false)
    } catch (requestError) {
      setError(requestError.message)
      setLoading(false)
    }
  }

  async function selectCourse(id) {
    latestCourse.current = id
    setCourseId(id)
    setAssignments([])
    setLoading(true)
    setError('')
    try {
      const result = await getAssignments(id, accessToken)
      if (latestCourse.current === id) setAssignments(result)
    } catch (requestError) {
      if (latestCourse.current === id) setError(requestError.message)
    } finally {
      if (latestCourse.current === id) setLoading(false)
    }
  }

  useEffect(() => {
    loadCourses()
  }, [accessToken])

  function addPublishedAssignment(assignment) {
    if (latestCourse.current !== assignment.course_id) return
    setAssignments(current => [...current, assignment])
  }

  return (
    <section dir="rtl" className="content-page">
      <h1>מטלות הקורס</h1>
      {courses?.length > 0 && (
        <div className="content-card field-group">
          <label>
            קורס:{' '}
            <select value={courseId} onChange={event => selectCourse(event.target.value)}>
              {courses.map(item => (
                <option key={item.id} value={item.id}>{item.title}</option>
              ))}
            </select>
          </label>{' '}
          {course && <span>התפקיד שלך בקורס: {ROLE_NAMES[course.role] ?? course.role}</span>}
        </div>
      )}
      {courses?.length === 0 && <StatusMessage tone="empty">עדיין אין קורסים שמשויכים אלייך.</StatusMessage>}

      {loading && <StatusMessage>טוען מטלות…</StatusMessage>}
      {error && <StatusMessage tone="error" onRetry={!loading ? () => (course ? selectCourse(courseId) : loadCourses()) : undefined}>שגיאה: {error}</StatusMessage>}

      {!loading && !error && canPublish && (
        <PublishAssignmentForm
          key={courseId}
          courseId={courseId}
          accessToken={accessToken}
          onPublished={addPublishedAssignment}
        />
      )}

      {!loading && !error && course && (
        <section aria-label="מטלות שפורסמו">
          <h3>מטלות שפורסמו</h3>
          {assignments.length === 0 ? (
            <StatusMessage tone="empty">עדיין לא פורסמו מטלות בקורס זה.</StatusMessage>
          ) : (
            <ul className="assignment-grid">
              {assignments.map(assignment => (
                <li key={assignment.id}>
                  <article className="assignment-tile assignment-tile--details">
                    <h4>{assignment.title}</h4>
                    <p>{assignment.instructions}</p>
                    <p>מועד הגשה: {formatDueDate(assignment.due_date)}</p>
                    {assignment.topic_id && <p>מזהה נושא: {assignment.topic_id}</p>}
                  </article>
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
    </section>
  )
}
