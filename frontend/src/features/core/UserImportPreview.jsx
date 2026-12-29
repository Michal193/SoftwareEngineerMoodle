// Story 69: admin uploads a users CSV (AB#205 preview), confirms, and imports (AB#212).
// The preview writes nothing. The import sends the SAME file again; the server validates it again.
import { useState } from 'react'
import { previewImport, runImport, SessionEndedError } from './adminApi.js'

const STATUS = {
  valid: { label: 'תקינה', color: '#e6f4ea' },
  error: { label: 'שגיאה', color: '#fde7e9' },
  duplicate: { label: 'כפולה – תדולג', color: '#fff4e5' },
}
const OUTCOME = { imported: 'נקלט', skipped: 'דולג – כפילות', rejected: 'נדחה – שגיאה', unknown: 'נדרשת בדיקה – תוצאה לא ידועה', not_attempted: 'לא בוצע' }
const COLUMNS = [
  ['national_id', 'ת"ז'], ['first_name', 'שם פרטי'], ['last_name', 'שם משפחה'],
  ['email', 'מייל'], ['role', 'תפקיד'],
]
const cell = { border: '1px solid #ddd', padding: '4px 8px', textAlign: 'right' }

function downloadCsv(text) {
  const url = URL.createObjectURL(new Blob([text], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = 'import-report.csv'
  link.click()
  URL.revokeObjectURL(url)
}

export default function UserImportPreview({ session, onSessionExpired }) {
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState(null)
  const [report, setReport] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function run(action, onDone) {
    setLoading(true); setError('')
    try {
      onDone(await action())
    } catch (err) {
      if (err instanceof SessionEndedError) { onSessionExpired?.(); return }
      setError(String(err.message || err))
    } finally {
      setLoading(false)
    }
  }

  function choose(e) {
    setFile(e.target.files[0] || null); setPreview(null); setReport(null); setError('')
  }

  function showPreview(e) {
    e.preventDefault()
    if (file) run(() => previewImport(session, file), setPreview)
  }

  function confirmImport() {
    if (!window.confirm(`לייבא ${preview.summary.valid} שורות ולשלוח הזמנות במייל?`)) return
    run(() => runImport(session, file), data => { setReport(data); setPreview(null) })
  }

  return (
    <section>
      <h2>ייבוא משתמשים מקובץ CSV</h2>
      <p>עמודות חובה: national_id, first_name, last_name, email, role (student / lecturer / teaching_assistant).
        קידוד UTF-8, עד 1,000 שורות.</p>
      <form onSubmit={showPreview}>
        <label htmlFor="import-file">קובץ משתמשים </label>
        <input id="import-file" type="file" accept=".csv,text/csv" onChange={choose} />{' '}
        <button disabled={!file || loading}>{loading && !preview ? 'בודק…' : 'תצוגה מקדימה'}</button>
      </form>
      {error && <p role="alert" style={{ color: 'crimson' }}>{error}</p>}

      {preview && (
        <>
          <p role="status">
            <strong>{preview.summary.total}</strong> שורות: {preview.summary.valid} תקינות,{' '}
            {preview.summary.error} עם שגיאות, {preview.summary.duplicate} כפולות. שום דבר עוד לא נשמר.
          </p>
          <button onClick={confirmImport} disabled={loading || preview.summary.valid === 0}>
            {loading ? 'מייבא…' : `אישור וייבוא ${preview.summary.valid} שורות תקינות`}
          </button>
          <table style={{ borderCollapse: 'collapse', width: '100%', marginTop: 12 }}>
            <thead>
              <tr>
                <th style={cell}>שורה</th>
                {COLUMNS.map(([key, label]) => <th key={key} style={cell}>{label}</th>)}
                <th style={cell}>מצב</th>
                <th style={cell}>פירוט</th>
              </tr>
            </thead>
            <tbody>
              {preview.rows.map(r => (
                <tr key={r.row_number} style={{ background: STATUS[r.status].color }}>
                  <td style={cell}>{r.row_number}</td>
                  {COLUMNS.map(([key]) => <td key={key} style={cell}>{r.data[key]}</td>)}
                  <td style={cell}>{STATUS[r.status].label}</td>
                  <td style={cell}>{r.errors.join('; ')}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      {report && (
        <>
          <h3>דוח סוף ייבוא</h3>
          {report.complete === false && <p role="alert">
            הייבוא נעצר. יש לעיין בדוח לפני ניסיון חוזר.
            {report.summary.unknown > 0 && ' נדרשת בדיקת מנהלת לשורות עם תוצאה לא ידועה.'}
            אין להעלות שוב את הקובץ המלא ללא בדיקה.
          </p>}
          <p role="status">
            נקלטו {report.summary.imported}, דולגו {report.summary.skipped}, נדחו {report.summary.rejected}
            {' '}(מתוך {report.summary.total}).
            {(report.summary.unknown || report.summary.not_attempted) ? <>
              {' '}נדרשת בדיקה: {report.summary.unknown || 0}; לא בוצעו: {report.summary.not_attempted || 0}.
            </> : null}
          </p>
          {report.rows.length > 0 && <>
            <button onClick={() => downloadCsv(report.csv)}>הורדת הדוח כ-CSV</button>
            <table style={{ borderCollapse: 'collapse', width: '100%', marginTop: 12 }}>
              <thead><tr><th style={cell}>שורה</th><th style={cell}>ת"ז</th><th style={cell}>תוצאה</th><th style={cell}>סיבה</th></tr></thead>
              <tbody>
                {report.rows.map(r => (
                  <tr key={r.row_number}>
                    <td style={cell}>{r.row_number}</td><td style={cell}>{r.national_id}</td>
                    <td style={cell}>{OUTCOME[r.outcome]}</td><td style={cell}>{r.reason}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </>}
        </>
      )}
    </section>
  )
}
