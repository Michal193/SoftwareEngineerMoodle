import { useState } from 'react'
import StatusMessage from '../../components/StatusMessage.jsx'
import PublishAssignmentForm from './PublishAssignmentForm.jsx'

function formatDueDate(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('he-IL')
}

export default function CourseAssignmentsSection({ session }) {
  const [courseId, setCourseId] = useState('course-1')
  const canPublish = session?.user?.role === 'lecturer'
  const [assignments, setAssignments] = useState([])

  const courseAssignments = assignments.filter(item => item.course_id === courseId)

  function addPublishedAssignment(assignment) {
    setAssignments(current => [...current, assignment])
  }

  return (
    <section dir="rtl" className="content-page">
      <h1>מטלות הקורס</h1>
      <div className="content-card field-group">
        <label htmlFor="course-id">מזהה קורס</label>
        <input
          id="course-id"
          value={courseId}
          onChange={event => setCourseId(event.target.value)}
        />
      </div>
      {canPublish && (
        <PublishAssignmentForm
          courseId={courseId}
          accessToken={session.access_token}
          onPublished={addPublishedAssignment}
        />
      )}

      <section aria-label="מטלות שפורסמו">
        <h3>מטלות שפורסמו</h3>
        {courseAssignments.length === 0 ? (
          <StatusMessage tone="empty">עדיין לא פורסמו מטלות בקורס זה.</StatusMessage>
        ) : (
          <ul className="assignment-grid">
            {courseAssignments.map(assignment => (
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
    </section>
  )
}
