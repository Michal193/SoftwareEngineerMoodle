import { useEffect, useRef, useState } from 'react'
import { getAssignments } from './assignmentsApi.js'
import { ROLE_NAMES, STAFF } from './courseRoles.js'
import AssignmentGuidelines from './AssignmentGuidelines.jsx'
import { getMyCourses } from './coursesApi.js'
import ErrorBoundary from './ErrorBoundary.jsx'
import PublishAssignmentForm from './PublishAssignmentForm.jsx'
import SubmitAssignmentForm from './SubmitAssignmentForm.jsx'
import './courses.css'

const box = { border: '1px solid #ccc', borderRadius: 8, padding: 16, marginBottom: 16 }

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
    <section className="course-screen" dir="rtl" style={box}>
      <h1>מטלות הקורס</h1>
      {courses?.length > 0 && (
        <p>
          <label>
            קורס:{' '}
            <select value={courseId} onChange={event => selectCourse(event.target.value)}>
              {courses.map(item => (
                <option key={item.id} value={item.id}>{item.title}</option>
              ))}
            </select>
          </label>{' '}
          {course && <span>התפקיד שלך בקורס: {ROLE_NAMES[course.role] ?? course.role}</span>}
        </p>
      )}
      {courses?.length === 0 && <p>עדיין אין קורסים שמשויכים אלייך.</p>}

      {loading && <p role="status">טוען מטלות…</p>}
      {error && <p role="alert" style={{ color: 'crimson' }}>שגיאה: {error}</p>}
      {error && !loading && (
        <button type="button" onClick={() => (course ? selectCourse(courseId) : loadCourses())}>
          ניסיון חוזר
        </button>
      )}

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
          <h2>מטלות שפורסמו</h2>
          {assignments.length === 0 ? (
            <p>עדיין לא פורסמו מטלות בקורס זה.</p>
          ) : (
            <ul>
              {assignments.map(assignment => (
                <li key={assignment.id}>
                  <article>
                    <h3>{assignment.title}</h3>
                    <p>{assignment.instructions}</p>
                    <p>מועד הגשה: {formatDueDate(assignment.due_date)}</p>
                    {assignment.topic_id && <p>מזהה נושא: {assignment.topic_id}</p>}
                    {assignment.guidelines_file_name && (
                      <AssignmentGuidelines assignment={assignment} accessToken={accessToken} />
                    )}
                    {course.role === 'student' && (
                      <SubmitAssignmentForm
                        courseId={courseId}
                        assignment={assignment}
                        accessToken={accessToken}
                      />
                    )}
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
