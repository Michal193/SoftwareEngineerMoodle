import { useRef, useState } from 'react'
import { SERVICES } from '../../api.js'
import { useCourseLibrary } from './useCourseLibrary.js'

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

export default function AISummary({ session, onSessionExpired, onSaveSessionExpired, draft, onDiscardDraft }) {
  const [source, setSource] = useState('demo')
  const [courseId, setCourseId] = useState('')
  const [materialId, setMaterialId] = useState('')
  const [detailLevel, setDetailLevel] = useState('')
  const [loading, setLoading] = useState(false)
  const [generated, setGenerated] = useState(null)
  const [error, setError] = useState('')
  const [saveStatus, setSaveStatus] = useState('')
  const savingRef = useRef(false)
  const saving = saveStatus === 'saving'

  const library = useCourseLibrary(source === 'course', session, courseId, onSessionExpired)
  const availableCourses = source === 'demo' ? courses : library.courses
  const selectedCourse = availableCourses.find(
    course => course.id === courseId
  )

  const materials = source === 'demo' ? selectedCourse?.materials ?? [] : library.materials
  const canRestoreDraft = draft && !loading && draft.source === source && draft.courseId === courseId &&
    selectedCourse && (source === 'demo' || (!library.loading && !library.error)) &&
    materials.some(material => material.id === draft.materialId)
  const summary = generated ?? (canRestoreDraft ? draft : null)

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
    if (!courseId || !materialId || !detailLevel || loading || savingRef.current) return

    setLoading(true)
    setError('')

    try {
      const material = materials.find(
        item => item.id === materialId
      )

      if (!material) {
        throw new Error('Material not found')
      }

      const base = `${SERVICES.ai}/api/ai/summary`
      const detail = { detail_level: detailLevel }
      const fromCourse = source === 'course'
      const response = await fetch(fromCourse ? `${base}/course` : base, {
        method: 'POST',
        signal: AbortSignal.timeout(30000),
        headers: {
          'Content-Type': 'application/json',
          ...(session?.access_token && { Authorization: `Bearer ${session.access_token}` }),
        },
        body: JSON.stringify(fromCourse ?
          { ...detail, course_id: courseId, material_id: materialId } : { ...detail, text: material.text })
      })

      if (response.status === 401 && onSessionExpired) {
        onSessionExpired()
        return
      }
      if ([413, 415, 422].includes(response.status) && fromCourse) {
        setError('לא ניתן לקרוא את החומר. בחרי קובץ טקסט או PDF עם טקסט שניתן לסמן.')
        return
      }

      if (response.status === 504) {
        setError('יצירת הסיכום ארכה זמן רב מדי. ניתן לנסות שוב.')
        return
      }
      if (!response.ok) throw new Error('Summary request failed')

      const { summary: generatedSummary } = await response.json()
      if (typeof generatedSummary !== 'string' || !generatedSummary.trim()) {
        throw new Error('Summary response is empty')
      }
      setGenerated({
        id: crypto.randomUUID(),
        source,
        text: generatedSummary,
        detailLevel,
        courseId,
        materialId,
        courseName: selectedCourse.name ?? selectedCourse.title,
        materialName: material.name ?? material.title
      })
      onDiscardDraft?.()
      setSaveStatus('')

    } catch (exception) {
      setError(exception.name === 'TimeoutError'
        ? 'יצירת הסיכום ארכה זמן רב מדי. ניתן לנסות שוב.'
        : 'אירעה שגיאה ביצירת הסיכום. ניתן לנסות שוב.')
    } finally {
      setLoading(false)
    }
  }

  async function saveSummary() {
    if (savingRef.current || saveStatus === 'saved' || !summary || !session?.access_token) return
    savingRef.current = true
    setSaveStatus('saving')

    try {
      const response = await fetch(`${SERVICES.ai}/api/ai/summaries/${summary.source}`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${session.access_token}`,
        },
        signal: AbortSignal.timeout(15000),
        body: JSON.stringify({
          id: summary.id,
          course_id: summary.courseId,
          material_id: summary.materialId,
          summary: summary.text,
          detail_level: summary.detailLevel,
        }),
      })
      if (response.status === 401 && onSaveSessionExpired) {
        onSaveSessionExpired(summary)
        return
      }
      if (response.status === 401 && onSessionExpired) {
        onSessionExpired()
        return
      }
      if (response.status !== 201 || (await response.json()).id !== summary.id) {
        throw new Error('Summary save was not confirmed')
      }
      if (summary === draft) {
        setGenerated(summary)
        onDiscardDraft?.()
      }
      setSaveStatus('saved')
    } catch {
      setSaveStatus('error')
    } finally {
      savingRef.current = false
    }
  }

  return (
    <section dir="rtl" className="content-page ai-study-page">
      <h2 className="ai-page-title">סיכום חומר לימודי באמצעות AI</h2>

      <p className="ai-page-intro">בחרו קורס וחומר לימודי ליצירת סיכום.</p>
      <div className="content-card ai-panel">
      {session && <p className="ai-field"><label>מקור חומר הלימוד{' '}
        <select value={source} disabled={loading || saving} onChange={event => {
          setSource(event.target.value)
          setCourseId('')
          setMaterialId('')
          setError('')
        }}>
          <option value="demo">חומרי הדגמה</option>
          <option value="course">הקורסים שלי</option>
        </select>
      </label></p>}
      {source === 'demo' && <p className="ai-note">חומרי הלימוד במסך זה הם להדגמה.</p>}
      {library.error && <><p role="alert">לא ניתן לטעון את חומרי הקורס כרגע.</p>
        <button onClick={library.reload}>ניסיון חוזר</button></>}
      {library.loading && !library.error && <p role="status">טוען חומרי קורס…</p>}
      {source === 'course' && !library.loading && !library.error && !availableCourses.length &&
        <p>אין קורסים רשומים להצגה.</p>}

      <div className="ai-form-grid">
      <div className="ai-field">
        <label htmlFor="course">בחירת קורס: </label>

        <select
          id="course"
          value={courseId}
          onChange={handleCourseChange}
          disabled={loading || saving}
        >
          <option value="">בחרו קורס</option>

          {availableCourses.map(course => (
            <option key={course.id} value={course.id}>
              {course.name ?? course.title}
            </option>
          ))}
        </select>
      </div>

      <div className="ai-field">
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
              {material.name ?? material.title}
            </option>
          ))}
        </select>
      </div>

      <div className="ai-field">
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

      </div>
      <button
        className="primary-button ai-primary-action"
        type="button"
        onClick={handleGenerateSummary}
        disabled={loading || saving || !courseId || !materialId || !detailLevel}
      >
        {loading ? 'מייצר סיכום...' : 'יצירת סיכום'}
      </button>

      {loading && <p role="status">אנא המתינו...</p>}

      {error && (
        <p role="alert" className="error-text">
          {error}
        </p>
      )}

      </div>
      {summary && (
        <div className="content-card ai-result">
          <h3>{detailLevelLabels[summary.detailLevel]}</h3>
          <p>{summary.courseName} / {summary.materialName}</p>
          <p className="ai-result-text">{summary.text}</p>
          {session && <button type="button" onClick={saveSummary}
            disabled={loading || saving || saveStatus === 'saved'}>שמירת סיכום</button>}
          {saving && <p role="status">שומר סיכום…</p>}
          {saveStatus === 'saved' && <p role="status">הסיכום נשמר בהצלחה.</p>}
          {saveStatus === 'error' && <p role="alert">לא ניתן לשמור את הסיכום. אפשר לנסות שוב.</p>}
        </div>
      )}
    </section>
  )
}
