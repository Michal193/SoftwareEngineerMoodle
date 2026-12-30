import { useEffect, useRef, useState } from 'react'
import {
  assignMaterialTopic,
  createTopic,
  getMaterials,
  getMyCourses,
  getTopics,
} from './coursesApi'
import { ROLE_NAMES, STAFF } from './courseRoles.js'
import ErrorBoundary from './ErrorBoundary.jsx'
import UploadMaterialForm from './UploadMaterialForm.jsx'
import './courses.css'

const box = { border: '1px solid #ccc', borderRadius: 8, padding: 16, marginBottom: 16 }

// AB#281: a crash in this screen shows a message instead of a blank page.
export default function CoursesWorkspace({ session }) {
  return <ErrorBoundary><CourseContent session={session} /></ErrorBoundary>
}

function CourseContent({ session }) {
  const accessToken = session?.access_token
  const [courses, setCourses] = useState(null) // null until the list arrives
  const [courseId, setCourseId] = useState('')
  const latestCourse = useRef('') // an answer for a course that was replaced is ignored
  const [topics, setTopics] = useState([])
  const [materials, setMaterials] = useState([])
  const [topicTitle, setTopicTitle] = useState('')
  const [assignmentDrafts, setAssignmentDrafts] = useState({})
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [topicError, setTopicError] = useState('')
  const [assignmentError, setAssignmentError] = useState('')
  const [assignmentSuccess, setAssignmentSuccess] = useState('')
  const course = courses?.find(item => item.id === courseId)
  // Only decides what to display. backend-courses and the database check every action again.
  const canManage = STAFF.includes(course?.role) && STAFF.includes(session?.user?.role)
  const safeTopics = Array.isArray(topics) ? topics : []
  const safeMaterials = Array.isArray(materials) ? materials : []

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

  function selectCourse(id) {
    latestCourse.current = id
    setCourseId(id)
    setTopics([])
    setMaterials([])
    setAssignmentDrafts({})
    return loadCourseContent(id)
  }

  // quiet: refresh the lists without hiding the screen, so messages in the forms stay visible.
  async function loadCourseContent(id = courseId, { quiet = false } = {}) {
    if (!quiet) setLoading(true)
    setError('')
    setTopicError('')
    setAssignmentError('')
    setAssignmentSuccess('')

    try {
      const [topicsResult, materialsResult] = await Promise.all([
        getTopics(id, accessToken),
        getMaterials(id, accessToken),
      ])
      if (latestCourse.current !== id) return
      setTopics(topicsResult)
      setMaterials(materialsResult)
    } catch (requestError) {
      if (latestCourse.current !== id) return
      setError(requestError.message)
      setTopics([])
      setMaterials([])
    } finally {
      if (latestCourse.current === id) setLoading(false)
    }
  }

  useEffect(() => {
    loadCourses()
  }, [accessToken])

  function setAssignmentDraft(materialId, topicId) {
    setAssignmentDrafts(current => ({ ...current, [materialId]: topicId }))
  }

  async function handleCreateTopic(event) {
    event.preventDefault()
    const title = topicTitle.trim()

    if (!title) {
      setTopicError('חובה להזין שם לנושא')
      return
    }

    setTopicError('')
    setAssignmentError('')

    try {
      await createTopic(courseId, title, accessToken)
      setTopicTitle('')
      await loadCourseContent()
    } catch (requestError) {
      setTopicError(requestError.message)
    }
  }

  async function handleAssignMaterial(materialId) {
    const topicId = assignmentDrafts[materialId] ?? ''
    if (!topicId) {
      setAssignmentError('חובה לבחור נושא לחומר')
      setAssignmentSuccess('')
      return
    }

    setAssignmentError('')
    setAssignmentSuccess('')
    setTopicError('')

    try {
      await assignMaterialTopic(materialId, topicId, accessToken)
      await loadCourseContent()
      setAssignmentSuccess('השיוך נשמר בהצלחה')
    } catch (requestError) {
      setAssignmentError(requestError.message)
    }
  }

  return (
    <section className="course-screen" style={box} dir="rtl">
      <h1>נושאים וחומרי לימוד</h1>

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

      {loading && <p role="status">טוען נושאים וחומרי לימוד…</p>}
      {error && <p role="alert" style={{ color: 'crimson' }}>שגיאה: {error}</p>}
      {error && !loading && (
        <button type="button" onClick={() => (course ? loadCourseContent() : loadCourses())}>
          ניסיון חוזר
        </button>
      )}

      {!loading && !error && canManage && (
        <>
          <section style={{ ...box, marginTop: 16 }}>
            <h2>יצירת נושא חדש</h2>
            <form onSubmit={handleCreateTopic}>
              <label htmlFor="new-topic-title">שם הנושא</label>{' '}
              <input
                id="new-topic-title"
                value={topicTitle}
                onChange={event => setTopicTitle(event.target.value)}
              />{' '}
              <button type="submit">צור נושא</button>
            </form>
            {topicError && <p role="alert" style={{ color: 'crimson' }}>שגיאה: {topicError}</p>}
          </section>

          <UploadMaterialForm
            courseId={courseId}
            accessToken={accessToken}
            onUploadSuccess={() => loadCourseContent(courseId, { quiet: true })}
          />

          <section style={{ ...box, marginTop: 16 }}>
            <h2>שיוך חומר לנושא</h2>
            {safeMaterials.length === 0 ? (
              <p>אין חומרים בקורס.</p>
            ) : (
              <ul style={{ listStyle: 'none', padding: 0 }}>
                {safeMaterials.map(material => {
                  const assignedTopic = safeTopics.find(
                    topic => topic.id === material.topic_id,
                  )

                  return (
                    <li
                      key={material.id}
                      style={{ borderBottom: '1px solid #ddd', padding: '12px 0' }}
                    >
                      <strong>{material.title}</strong>
                      {' — '}
                      <span>{material.file_name}</span>
                      <p>
                        {assignedTopic
                          ? `משויך לנושא: ${assignedTopic.title}`
                          : material.topic_id
                            ? 'משויך לנושא שאינו זמין'
                            : 'לא משויך לנושא'}
                      </p>
                      <select
                        aria-label={`נושא עבור ${material.title}`}
                        value={
                          assignmentDrafts[material.id] ??
                          material.topic_id ??
                          ''
                        }
                        onChange={event =>
                          setAssignmentDraft(material.id, event.target.value)
                        }
                        disabled={safeTopics.length === 0}
                      >
                        <option value="">בחר נושא</option>
                        {safeTopics.map(topic => (
                          <option key={topic.id} value={topic.id}>
                            {topic.title}
                          </option>
                        ))}
                      </select>{' '}
                      <button
                        type="button"
                        onClick={() => handleAssignMaterial(material.id)}
                        disabled={safeTopics.length === 0}
                      >
                        שמור שיוך
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
            {safeTopics.length === 0 && safeMaterials.length > 0 && (
              <p>אין נושאים זמינים לשיוך. צרו נושא תחילה.</p>
            )}
            {assignmentSuccess && (
              <p role="status" style={{ color: 'green' }}>
                {assignmentSuccess}
              </p>
            )}
            {assignmentError && (
              <p role="alert" style={{ color: 'crimson' }}>שגיאה: {assignmentError}</p>
            )}
          </section>
        </>
      )}

      {!loading && !error && course && (
        <section style={{ marginTop: 16 }}>
          {safeTopics.length === 0 ? (
            <p>אין נושאים בקורס.</p>
          ) : (
            safeTopics.map(topic => {
              const assignedMaterials = safeMaterials.filter(
                material => material.topic_id === topic.id,
              )

              return (
                <section key={topic.id} style={box}>
                  <h2>{topic.title}</h2>
                  {assignedMaterials.length === 0 ? (
                    <p>אין חומרים משויכים לנושא זה.</p>
                  ) : (
                    <ul>
                      {assignedMaterials.map(material => (
                        <li key={material.id}>
                          {material.file_url ? (
                            <a
                              href={material.file_url}
                              target="_blank"
                              rel="noreferrer"
                              style={{ direction: 'ltr' }}
                            >
                              {material.title} — {material.file_name}
                              <span className="sr-only"> (נפתח בלשונית חדשה)</span>
                            </a>
                          ) : (
                            <span>
                              {material.title} — {material.file_name}
                            </span>
                          )}
                        </li>
                      ))}
                    </ul>
                  )}
                </section>
              )
            })
          )}
        </section>
      )}
    </section>
  )
}
