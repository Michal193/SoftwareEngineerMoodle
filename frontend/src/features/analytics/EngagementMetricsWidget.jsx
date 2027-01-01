import { NO_PERMISSION } from '../../noPermission.js'
import { useEffect, useState } from 'react'
import { getCourseEngagement } from './engagementApi.js'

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
  if (error.status === 401) return 'אין הרשאה לצפות בנתוני המעורבות של קורס זה.'
  if (error.status === 403) return NO_PERMISSION
  if (error.status === 503) {
    return 'לא ניתן לאמת הרשאות לקורס כרגע. נסו שוב מאוחר יותר.'
  }
  return 'אירעה שגיאה בטעינת נתוני המעורבות. נסו שוב מאוחר יותר.'
}

export default function EngagementMetricsWidget({ courseId = '', token = '' }) {
  const authToken = resolveAuthToken(token)
  const [materials, setMaterials] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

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
  }, [authToken, courseId])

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
        <p>אין עדיין נתוני צפייה בחומרי הלמידה בקורס זה.</p>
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
