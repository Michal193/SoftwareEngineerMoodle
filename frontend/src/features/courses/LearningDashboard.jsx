import { useEffect, useState } from 'react'
import StatusMessage from '../../components/StatusMessage.jsx'
import { SERVICES } from '../../api.js'
import { useCourseLibrary } from '../ai/useCourseLibrary.js'

function MaterialList({ materials, courseId, token, onSessionExpired }) {
  const [download, setDownload] = useState(null)
  const [error, setError] = useState('')
  const pending = download !== null

  useEffect(() => {
    if (!download) return
    const controller = new AbortController()
    const path = [courseId, download].map(encodeURIComponent)
    async function requestDownload() {
      try {
        const response = await fetch(`${SERVICES.courses}/api/courses/${path[0]}/materials/${path[1]}/download`, {
          headers: { Authorization: `Bearer ${token}` },
          signal: controller.signal,
        })
        if (controller.signal.aborted) return
        if (response.status === 401) return onSessionExpired()
        if (!response.ok) throw new Error('Download unavailable')
        const { download_url } = await response.json()
        const url = new URL(download_url)
        if (!['https:', 'http:'].includes(url.protocol)) throw new Error('Invalid download URL')
        if (!controller.signal.aborted) window.location.assign(url.href)
      } catch {
        if (!controller.signal.aborted) setError('לא ניתן לפתוח את הקובץ כרגע. אפשר לנסות שוב.')
      } finally {
        if (!controller.signal.aborted) {
          setDownload(null)
        }
      }
    }
    requestDownload()
    return () => controller.abort()
  }, [courseId, download, onSessionExpired, token])

  return <>
    {error && <StatusMessage tone="error">{error}</StatusMessage>}
    {materials.length === 0 ? <StatusMessage tone="empty">אין חומרי לימוד זמינים בקורס.</StatusMessage> :
      <ul className="material-list" aria-busy={pending}>
        {materials.map(material => <li key={material.id}>
          <span>{material.title}</span>
          <button type="button" disabled={pending} onClick={() => {
            setError('')
            setDownload(material.id)
          }}>{pending && download === material.id ? 'פותח…' : 'פתיחת קובץ'}</button>
        </li>)}
      </ul>}
  </>
}

export default function LearningDashboard({
  session, screen, courseId, recentCourseId, onOpenCourse, onNavigate, onSessionExpired,
}) {
  const library = useCourseLibrary(true, session, courseId, onSessionExpired)
  const course = library.courses.find(item => item.id === courseId)
  const recent = library.courses.find(item => item.id === recentCourseId)

  const Container = screen === 'home' ? 'section' : 'main'

  return <Container className="learning" key={screen} aria-label={screen === 'home' ? 'קורסים רשומים' : undefined}>
    {screen !== 'home' && <h1>{screen === 'courses' ? 'הקורסים שלי' : course?.title ?? 'חומרי הקורס'}</h1>}
    {screen === 'home' && <section className="learning-hero" aria-labelledby="learning-hero-title">
      <div>
        <h2 id="learning-hero-title">{recent ? 'להמשיך ללמוד' : 'הקורסים שלי'}</h2>
        {recent && <p>{recent.title}</p>}
        <button type="button" className="secondary-cta"
          onClick={() => recent ? onOpenCourse(recent.id) : onNavigate('course-library')}>
          {recent ? 'חזרה לקורס' : 'לכל הקורסים'}
        </button>
      </div>
    </section>}
    {screen === 'course' && <button type="button" className="course-back" onClick={() => onNavigate('course-library')}>
        חזרה לקורסים שלי
      </button>}
    {library.loading && !library.error && <StatusMessage>טוען {screen === 'course' ? 'חומרי לימוד' : 'קורסים'}…</StatusMessage>}
    {library.error && <StatusMessage tone="error" onRetry={library.reload}>
        לא ניתן לטעון את {screen === 'course' ? 'חומרי הלימוד' : 'הקורסים'} כרגע.
      </StatusMessage>}
    {!library.loading && !library.error && (screen === 'course' ?
        <MaterialList materials={library.materials} courseId={courseId} token={session.access_token}
          onSessionExpired={onSessionExpired} />
        : library.courses.length === 0 ? <StatusMessage tone="empty">אין קורסים רשומים להצגה.</StatusMessage>
        : <ul className="course-grid" aria-label="הקורסים שלי">
          {(screen === 'home' ? library.courses.slice(0, 4) : library.courses).map(course => <li key={course.id}>
            <button type="button" className="course-card" onClick={() => onOpenCourse(course.id)}>
              {course.title}
            </button>
          </li>)}
        </ul>)}
  </Container>
}
