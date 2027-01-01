// US 52: a student picks one of her courses and downloads its learning materials.
import { useEffect, useRef, useState } from 'react'
import { getMaterials, getMyCourses, getTopics } from '../coursesApi.js'
import { downloadFile } from '../fileDownload.js'
import { ServiceError } from '../serviceErrors.js'
import '../courses.css'

function formatDate(isoDate) {
  const date = new Date(isoDate)
  return Number.isNaN(date.getTime()) ? '' : date.toLocaleDateString('he-IL')
}

function errorText(error, fallback) {
  return error instanceof ServiceError ? error.message : fallback
}

export default function CourseMaterialsList({ accessToken }) {
  const [courses, setCourses] = useState(null) // null until the list arrives
  const [courseId, setCourseId] = useState('')
  const latestCourse = useRef('') // an answer for a course that was replaced is ignored
  const [topics, setTopics] = useState([])
  const [materials, setMaterials] = useState([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')
  const [downloadingId, setDownloadingId] = useState(null)
  const [downloadError, setDownloadError] = useState('')
  const [downloadMessage, setDownloadMessage] = useState('')

  async function loadCourses() {
    setLoading(true)
    setLoadError('')
    try {
      // The server allows downloads only to students of the course.
      const result = (await getMyCourses(accessToken)).filter(course => course.role === 'student')
      setCourses(result)
      if (result.length) selectCourse(result[0].id)
      else setLoading(false)
    } catch (error) {
      setLoadError(errorText(error, 'טעינת הקורסים נכשלה.'))
      setLoading(false)
    }
  }

  async function selectCourse(id) {
    latestCourse.current = id
    setCourseId(id)
    setTopics([])
    setMaterials([])
    setLoadError('')
    setDownloadError('')
    setDownloadMessage('')
    setLoading(true)
    try {
      const [topicRows, materialRows] = await Promise.all([
        getTopics(id, accessToken),
        getMaterials(id, accessToken),
      ])
      if (latestCourse.current !== id) return
      setTopics(topicRows)
      setMaterials(materialRows)
    } catch (error) {
      if (latestCourse.current === id) setLoadError(errorText(error, 'טעינת חומרי הלימוד נכשלה.'))
    } finally {
      if (latestCourse.current === id) setLoading(false)
    }
  }

  useEffect(() => {
    loadCourses()
  }, [accessToken])

  async function handleDownload(material) {
    setDownloadError('')
    setDownloadMessage('')
    setDownloadingId(material.id)
    try {
      const fileName = await downloadFile(
        `/api/courses/${encodeURIComponent(courseId)}/materials/${encodeURIComponent(material.id)}/download`,
        accessToken,
      )
      setDownloadMessage(`הקובץ ${fileName} הורד.`)
    } catch (error) {
      setDownloadError(errorText(error, 'הורדת הקובץ נכשלה.'))
    } finally {
      setDownloadingId(null)
    }
  }

  function renderMaterials(items) {
    return (
      <ul>
        {items.map(item => (
          <li key={item.id}>
            <strong>{item.title}</strong>
            <div>שם קובץ: {item.file_name}</div>
            <div>תאריך העלאה: {formatDate(item.created_at)}</div>
            <button type="button" onClick={() => handleDownload(item)} disabled={downloadingId !== null}>
              {downloadingId === item.id ? 'מוריד...' : 'הורדה'}
              {/* Tells a screen reader which file each of the identical buttons downloads. */}
              <span className="sr-only"> של {item.title}</span>
            </button>
          </li>
        ))}
      </ul>
    )
  }

  const topicIds = new Set(topics.map(topic => topic.id))
  const unassigned = materials.filter(item => !topicIds.has(item.topic_id))

  return (
    <section className="course-screen" dir="rtl" aria-label="חומרי לימוד לפי נושאים">
      <h1>הורדת חומרי קורס</h1>
      {courses?.length === 0 && <p>עדיין אין קורסים שמשויכים אלייך.</p>}
      {courses?.length > 0 && (
        <label>
          קורס:{' '}
          <select
            value={courseId}
            onChange={event => selectCourse(event.target.value)}
            disabled={downloadingId !== null}
          >
            {courses.map(course => <option key={course.id} value={course.id}>{course.title}</option>)}
          </select>
        </label>
      )}

      {loading && <p role="status">טוען חומרי לימוד...</p>}
      {loadError && (
        <>
          <p role="alert">{loadError}</p>
          <button type="button" onClick={() => (courseId ? selectCourse(courseId) : loadCourses())}>
            ניסיון חוזר
          </button>
        </>
      )}
      {downloadError && <p role="alert">{downloadError}</p>}
      {downloadMessage && <p role="status">{downloadMessage}</p>}

      {!loading && !loadError && courseId && materials.length === 0 && (
        <p>עדיין לא הועלו חומרי לימוד לקורס זה</p>
      )}
      {materials.length > 0 && topics.map(topic => {
        const topicMaterials = materials.filter(item => item.topic_id === topic.id)
        return (
          <div key={topic.id}>
            <h2>{topic.title}</h2>
            {topicMaterials.length === 0
              ? <p>אין חומרי לימוד בנושא זה.</p>
              : renderMaterials(topicMaterials)}
          </div>
        )
      })}
      {unassigned.length > 0 && (
        <div>
          <h2>חומרי לימוד ללא נושא</h2>
          {renderMaterials(unassigned)}
        </div>
      )}
    </section>
  )
}
