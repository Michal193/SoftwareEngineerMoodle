import { useEffect, useRef, useState } from 'react'
import PublishAssignmentForm from './PublishAssignmentForm.jsx'
import {
  downloadAssignmentGuidelines,
  getAssignment,
  getAssignments,
} from './assignmentsApi.js'

const box = { border: '1px solid #ccc', borderRadius: 8, padding: 16, marginBottom: 16 }

function formatDueDate(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('he-IL')
}

export default function CourseAssignmentsSection({ session }) {
  const [courseId, setCourseId] = useState('course-1')
  const [role, setRole] = useState(session?.user?.role === 'student' ? 'student' : 'lecturer')
  const [assignments, setAssignments] = useState([])
  const [localAssignments, setLocalAssignments] = useState([])
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')
  const [selectedAssignment, setSelectedAssignment] = useState(null)
  const [detailsLoading, setDetailsLoading] = useState(false)
  const [detailsError, setDetailsError] = useState('')
  const [downloadLoading, setDownloadLoading] = useState(false)
  const [downloadError, setDownloadError] = useState('')
  const [downloadLink, setDownloadLink] = useState(null)
  const detailRequestId = useRef(0)

  const courseAssignments = assignments.filter(item => item.course_id === courseId)

  useEffect(() => {
    if (role !== 'student' || !courseId.trim()) return undefined

    let active = true
    detailRequestId.current += 1
    setLoading(true)
    setLoadError('')
    setSelectedAssignment(null)
    setDetailsLoading(false)
    setDetailsError('')
    setDownloadLink(null)
    // TODO: Replace the temporary role switch with Core role and enrollment context.
    getAssignments(courseId.trim(), session?.access_token)
      .then(serverAssignments => {
        if (active) {
          const courseLocalAssignments = localAssignments.filter(
            item => item.course_id === courseId,
          )
          const serverIds = new Set(serverAssignments.map(item => item.id))
          setAssignments([
            ...serverAssignments,
            ...courseLocalAssignments.filter(item => !serverIds.has(item.id)),
          ])
        }
      })
      .catch(error => {
        if (active) setLoadError(error.message)
      })
      .finally(() => {
        if (active) setLoading(false)
      })

    return () => {
      active = false
    }
  }, [courseId, localAssignments, role, session?.access_token])

  useEffect(() => {
    if (role !== 'student') {
      detailRequestId.current += 1
      setLoading(false)
      setSelectedAssignment(null)
      setDetailsLoading(false)
    }
  }, [role])

  function addPublishedAssignment(assignment) {
    setAssignments(current => [...current, assignment])
    setLocalAssignments(current => [...current, assignment])
  }

  async function showAssignmentDetails(assignment) {
    const requestId = ++detailRequestId.current
    setSelectedAssignment(assignment)
    setDetailsLoading(false)
    setDetailsError('')
    setDownloadError('')
    setDownloadLink(null)
    if (String(assignment.id).startsWith('local-')) return

    setDetailsLoading(true)
    try {
      const details = await getAssignment(courseId, assignment.id, session?.access_token)
      if (requestId === detailRequestId.current) setSelectedAssignment(details)
    } catch (error) {
      if (requestId === detailRequestId.current) setDetailsError(error.message)
    } finally {
      if (requestId === detailRequestId.current) setDetailsLoading(false)
    }
  }

  async function handleGuidelinesDownload() {
    if (!selectedAssignment) return
    const requestId = detailRequestId.current
    setDownloadError('')
    setDownloadLink(null)
    setDownloadLoading(true)
    try {
      // TODO: Core enrollment authorization will supply the student's trusted course access.
      const result = await downloadAssignmentGuidelines(
        courseId,
        selectedAssignment.id,
        session?.access_token,
      )
      if (requestId === detailRequestId.current) {
        setDownloadLink(result)
        window.open(result.download_url, '_blank', 'noopener,noreferrer')
      }
    } catch (error) {
      if (requestId === detailRequestId.current) setDownloadError(error.message)
    } finally {
      if (requestId === detailRequestId.current) setDownloadLoading(false)
    }
  }

  return (
    <section dir="rtl" style={box}>
      <h2>מטלות הקורס</h2>
      <div>
        <label htmlFor="course-id">מזהה קורס</label>
        <input
          id="course-id"
          value={courseId}
          onChange={event => setCourseId(event.target.value)}
        />
      </div>
      <div>
        <label htmlFor="course-role">תפקיד</label>
        {/* TODO: replace with Team Core GET /me/role once merged */}
        <select id="course-role" value={role} onChange={event => setRole(event.target.value)}>
          <option value="lecturer">מרצה</option>
          <option value="student">סטודנטית</option>
        </select>
      </div>

      {role === 'lecturer' && (
        <PublishAssignmentForm
          courseId={courseId}
          onPublished={addPublishedAssignment}
        />
      )}

      <section aria-label="מטלות שפורסמו">
        <h3>מטלות שפורסמו</h3>
        {loading && <p role="status">טוען מטלות…</p>}
        {loadError && <p role="alert">{loadError}</p>}
        {courseAssignments.length === 0 ? (
          !loading && !loadError && <p>עדיין לא פורסמו מטלות בקורס זה.</p>
        ) : (
          <ul>
            {courseAssignments.map(assignment => (
              <li key={assignment.id}>
                <article>
                  <h4>{assignment.title}</h4>
                  <p>{assignment.instructions}</p>
                  <p>מועד הגשה: {formatDueDate(assignment.due_date)}</p>
                  {assignment.topic_id && <p>מזהה נושא: {assignment.topic_id}</p>}
                  <button
                    type="button"
                    onClick={() => showAssignmentDetails(assignment)}
                  >
                    פרטי המטלה
                  </button>
                </article>
              </li>
            ))}
          </ul>
        )}
      </section>
      {selectedAssignment && (
        <section aria-label="פרטי מטלה נבחרת">
          <h3>פרטי המטלה</h3>
          {detailsLoading && <p role="status">טוען פרטי מטלה…</p>}
          {detailsError && <p role="alert">{detailsError}</p>}
          {!detailsLoading && !detailsError && (
            <>
              <h4>{selectedAssignment.title}</h4>
              <p>{selectedAssignment.instructions}</p>
              <p>מועד הגשה: {formatDueDate(selectedAssignment.due_date)}</p>
              {selectedAssignment.topic_id && (
                <p>מזהה נושא: {selectedAssignment.topic_id}</p>
              )}
              {selectedAssignment.guidelines_file_name && (
                <button
                  type="button"
                  onClick={handleGuidelinesDownload}
                  disabled={downloadLoading}
                >
                  {downloadLoading ? 'מכין הורדה…' : 'הורדת הנחיות'}
                </button>
              )}
              {downloadLoading && <p role="status">מכין קישור הורדה…</p>}
              {downloadError && <p role="alert">{downloadError}</p>}
              {downloadLink && (
                <a
                  href={downloadLink.download_url}
                  download={downloadLink.file_name}
                  target="_blank"
                  rel="noopener noreferrer"
                >
                  פתיחת קישור ההורדה
                </a>
              )}
              {!selectedAssignment.guidelines_file_name && (
                <p>לא צורף קובץ הנחיות למטלה.</p>
              )}
            </>
          )}
        </section>
      )}
    </section>
  )
}
