import { useEffect, useState } from 'react'
import {
  assignMaterialTopic,
  createTopic,
  getMaterials,
  getTopics,
} from './coursesApi'

const box = { border: '1px solid #ccc', borderRadius: 8, padding: 16, marginBottom: 16 }

export default function CoursesWorkspace() {
  const [courseId, setCourseId] = useState('course-1')
  const [mode, setMode] = useState('student')
  const [topics, setTopics] = useState([])
  const [materials, setMaterials] = useState([])
  const [topicTitle, setTopicTitle] = useState('')
  const [assignmentDrafts, setAssignmentDrafts] = useState({})
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [topicError, setTopicError] = useState('')
  const [assignmentError, setAssignmentError] = useState('')

  async function loadCourseContent() {
    if (!courseId.trim()) {
      setError('חובה להזין מזהה קורס')
      setTopics([])
      setMaterials([])
      return
    }

    setLoading(true)
    setError('')
    setTopicError('')
    setAssignmentError('')

    try {
      const [topicsResult, materialsResult] = await Promise.all([
        getTopics(courseId.trim()),
        getMaterials(courseId.trim()),
      ])
      setTopics(topicsResult)
      setMaterials(materialsResult)
    } catch (requestError) {
      setError(requestError.message)
      setTopics([])
      setMaterials([])
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    loadCourseContent()
  }, [])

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
      await createTopic(courseId.trim(), title)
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
      return
    }

    setAssignmentError('')
    setTopicError('')

    try {
      await assignMaterialTopic(materialId, topicId)
      await loadCourseContent()
    } catch (requestError) {
      setAssignmentError(requestError.message)
    }
  }

  return (
    <section style={box} dir="rtl">
      <h2>נושאים וחומרי לימוד</h2>

      <form
        onSubmit={event => {
          event.preventDefault()
          loadCourseContent()
        }}
        style={{ marginBottom: 16 }}
      >
        <label>
          מזהה קורס:{' '}
          <input
            value={courseId}
            onChange={event => setCourseId(event.target.value)}
            style={{ direction: 'ltr' }}
          />
        </label>{' '}
        <button type="submit">טען קורס</button>{' '}
        <button
          type="button"
          onClick={() => setMode('lecturer')}
          disabled={mode === 'lecturer'}
        >
          מצב מרצה
        </button>{' '}
        <button
          type="button"
          onClick={() => setMode('student')}
          disabled={mode === 'student'}
        >
          מצב סטודנט
        </button>
      </form>

      {loading && <p>טוען נושאים וחומרי לימוד…</p>}
      {error && <p style={{ color: 'crimson' }}>שגיאה: {error}</p>}

      {!loading && !error && mode === 'lecturer' && (
        <>
          <section style={{ ...box, marginTop: 16 }}>
            <h3>יצירת נושא חדש</h3>
            <form onSubmit={handleCreateTopic}>
              <input
                value={topicTitle}
                onChange={event => setTopicTitle(event.target.value)}
                placeholder="שם הנושא"
              />{' '}
              <button type="submit">צור נושא</button>
            </form>
            {topicError && <p style={{ color: 'crimson' }}>שגיאה: {topicError}</p>}
          </section>

          <section style={{ ...box, marginTop: 16 }}>
            <h3>שיוך חומר לנושא</h3>
            {materials.length === 0 ? (
              <p>אין חומרים בקורס.</p>
            ) : (
              <ul style={{ listStyle: 'none', padding: 0 }}>
                {materials.map(material => (
                  <li
                    key={material.id}
                    style={{ borderBottom: '1px solid #ddd', padding: '12px 0' }}
                  >
                    <strong>{material.title}</strong>
                    {' — '}
                    <span>{material.file_name}</span>
                    <br />
                    <select
                      value={
                        assignmentDrafts[material.id] ??
                        material.topic_id ??
                        ''
                      }
                      onChange={event =>
                        setAssignmentDraft(material.id, event.target.value)
                      }
                      disabled={topics.length === 0}
                    >
                      <option value="">בחר נושא</option>
                      {topics.map(topic => (
                        <option key={topic.id} value={topic.id}>
                          {topic.title}
                        </option>
                      ))}
                    </select>{' '}
                    <button
                      type="button"
                      onClick={() => handleAssignMaterial(material.id)}
                      disabled={topics.length === 0}
                    >
                      שמור שיוך
                    </button>
                  </li>
                ))}
              </ul>
            )}
            {topics.length === 0 && materials.length > 0 && (
              <p>אין נושאים זמינים לשיוך. צרו נושא תחילה.</p>
            )}
            {assignmentError && (
              <p style={{ color: 'crimson' }}>שגיאה: {assignmentError}</p>
            )}
          </section>
        </>
      )}

      {!loading && !error && mode === 'student' && (
        <section style={{ marginTop: 16 }}>
          {topics.length === 0 ? (
            <p>אין נושאים בקורס.</p>
          ) : (
            topics.map(topic => {
              const assignedMaterials = materials.filter(
                material => material.topic_id === topic.id,
              )

              return (
                <section key={topic.id} style={box}>
                  <h3>{topic.title}</h3>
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
