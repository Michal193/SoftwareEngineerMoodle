import { NO_PERMISSION } from '../../noPermission.js'
import { useEffect, useState } from 'react'
import EngagementMetricsWidget from './EngagementMetricsWidget.jsx'
import { getCourseAnalytics } from './courseAnalyticsApi.js'
import GradeDistributionChart from './GradeDistributionChart.jsx'

function resolveAuthToken(explicitToken) {
  if (explicitToken) return explicitToken
  if (typeof window === 'undefined') return ''

  try {
    const storage = window.localStorage
    if (!storage || typeof storage.getItem !== 'function') return ''
    return storage.getItem('access_token') || storage.getItem('supabase_token') || ''
  } catch {
    return ''
  }
}

function formatNumber(value) {
  const number = Number(value)
  return Number.isFinite(number)
    ? number.toLocaleString('he-IL', { maximumFractionDigits: 2 })
    : 'לא זמין'
}

function formatGrade(value) {
  return value === null || value === undefined ? 'לא זמין' : formatNumber(value)
}

function formatSubmissionRate(value) {
  return value === null || value === undefined ? 'לא זמין' : `${formatNumber(value)}%`
}

function errorMessage(error) {
  if (error.status === 401) return 'אין הרשאה לצפות בנתוני הניתוח של קורס זה.'
  if (error.status === 403) return NO_PERMISSION
  if (error.status === 503) {
    return 'לא ניתן לאמת הרשאות לקורס כרגע. נסו שוב מאוחר יותר.'
  }
  return 'אירעה שגיאה בטעינת נתוני הקורס. נסו שוב מאוחר יותר.'
}

function SummaryCard({ title, value, detail }) {
  return (
    <article
      aria-label={title}
      style={{
        flex: '1 1 190px',
        minWidth: 0,
        padding: 18,
        border: '1px solid #d1d5db',
        borderRadius: 10,
        backgroundColor: '#ffffff',
        boxShadow: '0 1px 2px rgba(0, 0, 0, 0.05)',
      }}
    >
      <h2 style={{ margin: '0 0 12px', fontSize: 16, color: '#374151' }}>{title}</h2>
      <p style={{ margin: 0, fontSize: 28, fontWeight: 700, color: '#111827' }}>{value}</p>
      <small style={{ color: '#6b7280' }}>{detail}</small>
    </article>
  )
}

export default function CourseAnalyticsDashboard({ courseId = '', token = '' }) {
  const initialCourseId = courseId.trim()
  const [courseInput, setCourseInput] = useState(initialCourseId)
  const [selectedCourseId, setSelectedCourseId] = useState(initialCourseId)
  const [reloadKey, setReloadKey] = useState(0)
  const [summary, setSummary] = useState(null)
  const [loading, setLoading] = useState(Boolean(initialCourseId))
  const [error, setError] = useState('')
  const authToken = resolveAuthToken(token)

  useEffect(() => {
    if (courseId.trim()) {
      setCourseInput(courseId.trim())
      setSelectedCourseId(courseId.trim())
    }
  }, [courseId])

  useEffect(() => {
    if (!selectedCourseId) return undefined

    const controller = new AbortController()
    setLoading(true)
    setError('')
    setSummary(null)

    async function loadSummary() {
      try {
        const result = await getCourseAnalytics(selectedCourseId, {
          token: authToken,
          signal: controller.signal,
        })
        setSummary(result)
      } catch (requestError) {
        if (!controller.signal.aborted) {
          setError(errorMessage(requestError))
        }
      } finally {
        if (!controller.signal.aborted) {
          setLoading(false)
        }
      }
    }

    loadSummary()
    return () => controller.abort()
  }, [authToken, reloadKey, selectedCourseId])

  function applyCourseFilter(event) {
    event.preventDefault()
    const nextCourseId = courseInput.trim()
    if (!nextCourseId) {
      setSelectedCourseId('')
      setSummary(null)
      setLoading(false)
      setError('יש להזין מזהה קורס כדי להציג נתונים.')
      return
    }
    setError('')
    setSelectedCourseId(nextCourseId)
    setReloadKey((value) => value + 1)
  }

  return (
    <main
      dir="rtl"
      style={{
        maxWidth: 1100,
        margin: '0 auto',
        padding: '24px 16px',
        color: '#111827',
      }}
    >
      <header style={{ marginBottom: 22 }}>
        <h1 style={{ margin: '0 0 8px' }}>לוח ניתוח נתוני קורס</h1>
        <p style={{ margin: 0, color: '#4b5563' }}>
          סקירה של הישגי הקורס והשתתפות הסטודנטים.
        </p>
      </header>

      <form
        onSubmit={applyCourseFilter}
        aria-label="סינון נתוני קורס"
        style={{
          display: 'flex',
          alignItems: 'end',
          flexWrap: 'wrap',
          gap: 10,
          marginBottom: 22,
        }}
      >
        <label htmlFor="analytics-course-id" style={{ display: 'grid', gap: 6 }}>
          מזהה קורס
          <input
            id="analytics-course-id"
            name="course_id"
            type="text"
            value={courseInput}
            onChange={(event) => setCourseInput(event.target.value)}
            placeholder="לדוגמה CS101"
            style={{
              minWidth: 220,
              padding: '9px 10px',
              border: '1px solid #9ca3af',
              borderRadius: 6,
              font: 'inherit',
            }}
          />
        </label>
        <button
          type="submit"
          disabled={loading}
          style={{
            padding: '10px 16px',
            border: '1px solid #1d4ed8',
            borderRadius: 6,
            backgroundColor: loading ? '#93c5fd' : '#2563eb',
            color: '#ffffff',
            fontWeight: 600,
            cursor: loading ? 'wait' : 'pointer',
          }}
        >
          {loading ? 'טוען...' : 'הצגת נתונים'}
        </button>
      </form>

      {loading && <p role="status">טוען נתוני קורס...</p>}

      {!loading && error && (
        <div
          role="alert"
          style={{
            padding: '12px 14px',
            borderRadius: 8,
            backgroundColor: '#fef2f2',
            border: '1px solid #fecaca',
            color: '#991b1b',
          }}
        >
          {error}
        </div>
      )}

      {!loading && !error && !summary && (
        <div
          style={{
            padding: 22,
            border: '1px dashed #d1d5db',
            borderRadius: 8,
            color: '#6b7280',
            textAlign: 'center',
          }}
        >
          בחרו מזהה קורס כדי להציג את נתוני הניתוח.
        </div>
      )}

      {!loading && !error && summary && (
        <>
          <p style={{ margin: '0 0 12px', color: '#4b5563' }}>
            נתונים עבור קורס {summary.course_id}
          </p>
          <section
            aria-label="סיכום נתוני הקורס"
            style={{
              display: 'flex',
              flexWrap: 'wrap',
              gap: 14,
              marginBottom: 22,
            }}
          >
            <SummaryCard
              title="ממוצע ציונים"
              value={formatGrade(summary.average_grade)}
              detail="נקודות מתוך 100"
            />
            <SummaryCard
              title="חציון ציונים"
              value={formatGrade(summary.median_grade)}
              detail="נקודות מתוך 100"
            />
            <SummaryCard
              title="אחוז הגשת מטלות"
              value={formatSubmissionRate(summary.submission_rate)}
              detail="שיעור הגשה בקורס"
            />
          </section>
          <GradeDistributionChart analytics={summary} />
          <EngagementMetricsWidget courseId={selectedCourseId} token={authToken} />
        </>
      )}
    </main>
  )
}
