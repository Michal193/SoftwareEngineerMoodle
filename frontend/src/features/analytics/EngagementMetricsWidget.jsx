import { useEffect, useState } from 'react'
import { getCourseEngagement } from './engagementApi.js'

const EMPTY_FILTERS = {
  dateFrom: '',
  dateTo: '',
  materialType: '',
  studentId: '',
  sortBy: 'material',
  sortOrder: 'asc',
}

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

function formatDwellTime(value) {
  const numericSeconds = Number(value)
  const totalSeconds = Number.isFinite(numericSeconds) && numericSeconds >= 0
    ? Math.round(numericSeconds)
    : 0
  const minutes = Math.floor(totalSeconds / 60)
  const seconds = totalSeconds % 60

  if (minutes && seconds) {
    return `${minutes} ${minutes === 1 ? 'דקה' : 'דקות'} ו-${seconds} ${seconds === 1 ? 'שנייה' : 'שניות'}`
  }
  if (minutes) {
    return `${minutes} ${minutes === 1 ? 'דקה' : 'דקות'}`
  }
  return `${seconds} ${seconds === 1 ? 'שנייה' : 'שניות'}`
}

function errorMessage(error) {
  if (error.status === 401 || error.status === 403) {
    return 'אין הרשאה לצפות בנתוני המעורבות של קורס זה.'
  }
  if (error.status === 422) {
    return 'המסננים או טווח התאריכים אינם תקינים. בדקו את הערכים ונסו שוב.'
  }
  if (error.status === 503) {
    return 'לא ניתן לאמת הרשאות לקורס כרגע. נסו שוב מאוחר יותר.'
  }
  return 'אירעה שגיאה בטעינת נתוני המעורבות. נסו שוב מאוחר יותר.'
}

function formatActivityDate(value) {
  if (!value) return 'לא זמין'
  const timestamp = Date.parse(value)
  if (!Number.isFinite(timestamp)) return 'לא זמין'
  return new Intl.DateTimeFormat('he-IL', {
    dateStyle: 'short',
    timeStyle: 'short',
  }).format(timestamp)
}

export default function EngagementMetricsWidget({ courseId = '', token = '' }) {
  const authToken = resolveAuthToken(token)
  const [materials, setMaterials] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [filterValues, setFilterValues] = useState(EMPTY_FILTERS)
  const [appliedFilters, setAppliedFilters] = useState(EMPTY_FILTERS)

  const hasAppliedFilters = Boolean(
    appliedFilters.dateFrom?.trim()
      || appliedFilters.dateTo?.trim()
      || appliedFilters.materialType?.trim()
      || appliedFilters.studentId?.trim(),
  )

  useEffect(() => {
    const controller = new AbortController()

    async function loadEngagement() {
      setLoading(true)
      setError('')
      setMaterials([])

      if (!courseId.trim()) {
        setError('יש לבחור קורס כדי להציג נתוני מעורבות.')
        setLoading(false)
        return
      }

      try {
        const summary = await getCourseEngagement(courseId, {
          token: authToken,
          signal: controller.signal,
          filters: appliedFilters,
        })
        setMaterials(summary.materials)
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

    loadEngagement()
    return () => controller.abort()
  }, [appliedFilters, authToken, courseId])

  function updateFilter(event) {
    const { name, value } = event.target
    setFilterValues((current) => ({ ...current, [name]: value }))
  }

  function applyFilters(event) {
    event.preventDefault()
    setAppliedFilters({ ...filterValues })
  }

  function clearFilters() {
    setFilterValues(EMPTY_FILTERS)
    setAppliedFilters(EMPTY_FILTERS)
  }

  return (
    <section
      dir="rtl"
      aria-labelledby="engagement-heading"
      style={{
        border: '1px solid #d1d5db',
        borderRadius: 8,
        padding: 16,
        marginBottom: 16,
      }}
    >
      <h2 id="engagement-heading" style={{ marginTop: 0 }}>
        מדדי מעורבות בחומרי הלמידה
      </h2>

      <form onSubmit={applyFilters} aria-label="סינון ומיון נתוני מעורבות">
        <fieldset
          style={{
            display: 'flex',
            flexWrap: 'wrap',
            alignItems: 'end',
            gap: 12,
            margin: '0 0 16px',
            padding: 12,
            border: '1px solid #d1d5db',
            borderRadius: 8,
          }}
        >
          <legend>מסננים ומיון</legend>
          <label htmlFor="engagement-date-from" style={{ display: 'grid', gap: 4 }}>
            מתאריך
            <input
              id="engagement-date-from"
              name="dateFrom"
              type="date"
              value={filterValues.dateFrom}
              onChange={updateFilter}
            />
          </label>
          <label htmlFor="engagement-date-to" style={{ display: 'grid', gap: 4 }}>
            עד תאריך
            <input
              id="engagement-date-to"
              name="dateTo"
              type="date"
              value={filterValues.dateTo}
              min={filterValues.dateFrom || undefined}
              onChange={updateFilter}
            />
          </label>
          <label htmlFor="engagement-material-type" style={{ display: 'grid', gap: 4 }}>
            סוג חומר
            <input
              id="engagement-material-type"
              name="materialType"
              type="text"
              value={filterValues.materialType}
              placeholder="למשל application/pdf"
              onChange={updateFilter}
            />
          </label>
          <label htmlFor="engagement-student-id" style={{ display: 'grid', gap: 4 }}>
            מזהה תלמיד
            <input
              id="engagement-student-id"
              name="studentId"
              type="text"
              value={filterValues.studentId}
              onChange={updateFilter}
            />
          </label>
          <label htmlFor="engagement-sort-by" style={{ display: 'grid', gap: 4 }}>
            מיון לפי
            <select
              id="engagement-sort-by"
              name="sortBy"
              value={filterValues.sortBy}
              onChange={updateFilter}
            >
              <option value="material">חומר</option>
              <option value="date">תאריך פעילות</option>
              <option value="total_views">סך הצפיות</option>
              <option value="unique_viewers">תלמידים שצפו</option>
              <option value="average_dwell_seconds">זמן צפייה ממוצע</option>
            </select>
          </label>
          <label htmlFor="engagement-sort-order" style={{ display: 'grid', gap: 4 }}>
            כיוון מיון
            <select
              id="engagement-sort-order"
              name="sortOrder"
              value={filterValues.sortOrder}
              onChange={updateFilter}
            >
              <option value="asc">עולה</option>
              <option value="desc">יורד</option>
            </select>
          </label>
          <button type="submit" disabled={loading}>
            החלת מסננים
          </button>
          <button type="button" onClick={clearFilters}>
            ניקוי מסננים
          </button>
        </fieldset>
      </form>

      {loading && <p role="status">טוען נתוני מעורבות...</p>}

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

      {!loading && !error && materials.length === 0 && (
        <p>
          {hasAppliedFilters
            ? 'לא נמצאו נתונים התואמים למסננים שנבחרו.'
            : 'אין עדיין נתוני צפייה בחומרי הלמידה בקורס זה.'}
        </p>
      )}

      {!loading && !error && materials.length > 0 && (
        <div style={{ overflowX: 'auto' }}>
          <table
            aria-label="מדדי מעורבות בחומרי הלמידה"
            style={{
              width: '100%',
              borderCollapse: 'collapse',
              textAlign: 'right',
            }}
          >
            <thead>
              <tr>
                <th scope="col" style={{ padding: 10, borderBottom: '1px solid #d1d5db' }}>
                  חומר לימוד
                </th>
                <th scope="col" style={{ padding: 10, borderBottom: '1px solid #d1d5db' }}>
                  סוג חומר
                </th>
                <th scope="col" style={{ padding: 10, borderBottom: '1px solid #d1d5db' }}>
                  פעילות אחרונה
                </th>
                <th scope="col" style={{ padding: 10, borderBottom: '1px solid #d1d5db' }}>
                  תלמידים שצפו
                </th>
                <th scope="col" style={{ padding: 10, borderBottom: '1px solid #d1d5db' }}>
                  סך הצפיות
                </th>
                <th scope="col" style={{ padding: 10, borderBottom: '1px solid #d1d5db' }}>
                  זמן צפייה ממוצע
                </th>
              </tr>
            </thead>
            <tbody>
              {materials.map((material) => (
                <tr key={material.material_id}>
                  <th scope="row" style={{ padding: 10, borderBottom: '1px solid #e5e7eb' }}>
                    {material.material_title || material.material_id}
                  </th>
                  <td style={{ padding: 10, borderBottom: '1px solid #e5e7eb' }}>
                    {material.material_type || 'לא זמין'}
                  </td>
                  <td style={{ padding: 10, borderBottom: '1px solid #e5e7eb' }}>
                    <time dateTime={material.last_activity_at || undefined}>
                      {formatActivityDate(material.last_activity_at)}
                    </time>
                  </td>
                  <td style={{ padding: 10, borderBottom: '1px solid #e5e7eb' }}>
                    {material.unique_viewers}
                  </td>
                  <td style={{ padding: 10, borderBottom: '1px solid #e5e7eb' }}>
                    {material.total_views}
                  </td>
                  <td style={{ padding: 10, borderBottom: '1px solid #e5e7eb' }}>
                    {formatDwellTime(material.average_dwell_seconds)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  )
}
