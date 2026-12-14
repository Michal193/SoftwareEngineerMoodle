import { useState } from 'react'
import { SERVICES } from '../../api.js'

const detailLevelLabels = {
  short: 'סיכום קצר',
  detailed: 'סיכום מפורט'
}

// Temporary demonstration material until the courses service provides source text.
const courses = [
  {
    id: '1',
    name: 'הנדסת תוכנה',
    materials: [
      {
        id: '101',
        name: 'מבוא להנדסת תוכנה',
        text: 'הנדסת תוכנה מתחילה באיסוף דרישות ממשתמשים. לאחר מכן הצוות מתכנן את מבנה המערכת ומחלק את העבודה לרכיבים. במהלך הפיתוח נכתבות בדיקות שמוודאות שהרכיבים עובדים בנפרד וביחד. לאחר השחרור הצוות מתקן תקלות ומתאים את המערכת לדרישות חדשות.'
      },
      {
        id: '102',
        name: 'מודל Agile',
        text: 'בפיתוח אג׳ילי הצוות עובד במחזורים קצרים ומציג בסוף כל מחזור גרסה עובדת. משוב מהמשתמשים מסייע לעדכן את סדר העדיפויות. הצוות גם בוחן את תהליך העבודה שלו ובוחר שיפור אחד או יותר למחזור הבא.'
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
        text: 'במסד נתונים יחסי המידע נשמר בטבלאות. הפקודה SELECT שולפת עמודות, ו-WHERE מסננת רשומות לפי תנאי. JOIN מחברת טבלאות לפי שדות משותפים, למשל כדי להציג הזמנות יחד עם שמות הלקוחות.'
      }
    ]
  }
]

export default function AISummary() {
  const [courseId, setCourseId] = useState('')
  const [materialId, setMaterialId] = useState('')
  const [detailLevel, setDetailLevel] = useState('')
  const [loading, setLoading] = useState(false)
  const [summary, setSummary] = useState(null)
  const [error, setError] = useState('')

  const selectedCourse = courses.find(
    course => course.id === courseId
  )

  const materials = selectedCourse?.materials || []

  function handleCourseChange(event) {
    setCourseId(event.target.value)
    setMaterialId('')
    setError('')
  }

  function handleMaterialChange(event) {
    setMaterialId(event.target.value)
    setError('')
  }

  async function handleGenerateSummary() {
    if (!courseId || !materialId || !detailLevel || loading) return

    setLoading(true)
    setError('')

    try {
      const material = materials.find(
        item => item.id === materialId
      )

      if (!material) {
        throw new Error('Material not found')
      }

      const response = await fetch(`${SERVICES.ai}/api/ai/summary`, {
        method: 'POST',
        signal: AbortSignal.timeout(30000),
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ text: material.text, detail_level: detailLevel })
      })

      if (response.status === 504) {
        setError('יצירת הסיכום ארכה זמן רב מדי. ניתן לנסות שוב.')
        return
      }
      if (!response.ok) throw new Error('Summary request failed')

      const { summary: generatedSummary } = await response.json()
      if (typeof generatedSummary !== 'string' || !generatedSummary.trim()) {
        throw new Error('Summary response is empty')
      }
      setSummary({
        text: generatedSummary,
        detailLevel,
        courseName: selectedCourse.name,
        materialName: material.name
      })

    } catch (exception) {
      setError(exception.name === 'TimeoutError'
        ? 'יצירת הסיכום ארכה זמן רב מדי. ניתן לנסות שוב.'
        : 'אירעה שגיאה ביצירת הסיכום. ניתן לנסות שוב.')
    } finally {
      setLoading(false)
    }
  }

  return (
    <section dir="rtl">
      <h2>סיכום חומר לימודי באמצעות AI</h2>

      <p>בחרו קורס וחומר לימודי ליצירת סיכום.</p>
      <p>חומרי הלימוד במסך זה הם להדגמה.</p>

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
          {Object.entries(detailLevelLabels).map(([level, label]) => (
            <option key={level} value={level}>{label}</option>
          ))}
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
          <h3>{detailLevelLabels[summary.detailLevel]}</h3>
          <p>{summary.courseName} / {summary.materialName}</p>
          <p style={{ whiteSpace: 'pre-wrap' }}>{summary.text}</p>
        </div>
      )}
    </section>
  )
}
