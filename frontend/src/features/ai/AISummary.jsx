
import { useState } from 'react'

// Temporary mock data
const courses = [
  {
    id: '1',
    name: 'הנדסת תוכנה',
    materials: [
      {
        id: '101',
        name: 'מבוא להנדסת תוכנה',
        summary: 'הנדסת תוכנה עוסקת בתכנון, פיתוח, בדיקה ותחזוקה של מערכות תוכנה.'
      },
      {
        id: '102',
        name: 'מודל Agile',
        summary: 'Agile היא גישה לפיתוח תוכנה המבוססת על עבודה במחזורים קצרים ושיפור מתמיד.'
      }
    ]
  },
  {
    id: '2',
    name: 'בסיסי נתונים',
    materials: [
      {
        id: '201',
        name: 'מבוא ל-SQL',
        summary: 'SQL היא שפה לניהול ושליפת נתונים מבסיסי נתונים.'
      }
    ]
  }
]

export default function AISummary() {
  const [courseId, setCourseId] = useState('')
  const [materialId, setMaterialId] = useState('')
  const [detailLevel, setDetailLevel] = useState('')
  const [loading, setLoading] = useState(false)
  const [summary, setSummary] = useState('')
  const [error, setError] = useState('')

  const selectedCourse = courses.find(
    course => course.id === courseId
  )

  const materials = selectedCourse?.materials || []

  function handleCourseChange(event) {
    setCourseId(event.target.value)
    setMaterialId('')
    setSummary('')
    setError('')
  }

  function handleMaterialChange(event) {
    setMaterialId(event.target.value)
    setSummary('')
    setError('')
  }

  async function handleGenerateSummary() {
    if (!courseId || !materialId || !detailLevel || loading) return

    setLoading(true)
    setSummary('')
    setError('')

    try {
      // Temporary mock response
      await new Promise(resolve => setTimeout(resolve, 1500))

      const material = materials.find(
        item => item.id === materialId
      )

      if (!material) {
        throw new Error('Material not found')
      }

      setSummary(material.summary)

    } catch {
      setError('אירעה שגיאה ביצירת הסיכום. ניתן לנסות שוב.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <section dir="rtl">
      <h2>סיכום חומר לימודי באמצעות AI</h2>

      <p>בחרו קורס וחומר לימודי ליצירת סיכום.</p>

      <div>
        <label htmlFor="course">בחירת קורס: </label>

        <select
          id="course"
          value={courseId}
          onChange={handleCourseChange}
          disabled={loading}
        >
          <option value="">בחרו קורס</option>

          {courses.map(course => (
            <option key={course.id} value={course.id}>
              {course.name}
            </option>
          ))}
        </select>
      </div>

      <br />

      <div>
        <label htmlFor="material">בחירת חומר לימודי: </label>

        <select
          id="material"
          value={materialId}
          onChange={handleMaterialChange}
          disabled={!courseId || loading}
        >
          <option value="">בחרו חומר לימודי</option>

          {materials.map(material => (
            <option key={material.id} value={material.id}>
              {material.name}
            </option>
          ))}
        </select>
      </div>

      <br />

      <div>
        <label htmlFor="detail-level">רמת פירוט: </label>
        <select
          id="detail-level"
          value={detailLevel}
          onChange={event => setDetailLevel(event.target.value)}
          disabled={loading}
        >
          <option value="">בחרו רמת פירוט</option>
          <option value="short">סיכום קצר</option>
          <option value="detailed">סיכום מפורט</option>
        </select>
      </div>

      <br />

      <button
        type="button"
        onClick={handleGenerateSummary}
        disabled={loading || !courseId || !materialId || !detailLevel}
      >
        {loading ? 'מייצר סיכום...' : 'יצירת סיכום'}
      </button>

      {loading && <p role="status">אנא המתינו...</p>}

      {error && (
        <p role="alert" style={{ color: 'crimson' }}>
          {error}
        </p>
      )}

      {summary && (
        <div>
          <h3>הסיכום שלך</h3>
          <p>{summary}</p>
        </div>
      )}
    </section>
  )
}
