// Task #205 (US 69): admin uploads a users CSV and sees a read-only preview.
// Nothing is saved here - saving is task #212.
import { useState } from 'react'
import { SERVICES } from '../../api.js'

const STATUS = {
  valid: { label: 'תקינה', color: '#e6f4ea' },
  error: { label: 'שגיאה', color: '#fde7e9' },
  duplicate: { label: 'כפולה', color: '#fff4e5' },
}
const COLUMNS = [
  ['national_id', 'ת"ז'], ['first_name', 'שם פרטי'], ['last_name', 'שם משפחה'],
  ['email', 'מייל'], ['role', 'תפקיד'],
]
const cell = { border: '1px solid #ddd', padding: '4px 8px', textAlign: 'right' }

export default function UserImportPreview() {
  const [file, setFile] = useState(null)
  const [result, setResult] = useState(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  async function upload(e) {
    e.preventDefault()
    if (!file) return
    setLoading(true); setError(''); setResult(null)
    try {
      const body = new FormData()
      body.append('file', file)
      const r = await fetch(`${SERVICES.core}/api/core/users/import/preview`, { method: 'POST', body })
      const data = await r.json()
      if (!r.ok) throw new Error(data.detail || 'שגיאה בקריאת הקובץ')
      setResult(data)
    } catch (err) {
      setError(String(err.message || err))
    } finally {
      setLoading(false)
    }
  }

  return (
    <section>
      <h2>ייבוא משתמשים מקובץ CSV – תצוגה מקדימה</h2>
      <p>עמודות חובה: national_id, first_name, last_name, email, role. קידוד UTF-8, עד 1,000 שורות.</p>
      <form onSubmit={upload}>
        <input type="file" accept=".csv,text/csv" onChange={e => setFile(e.target.files[0] || null)} />{' '}
        <button disabled={!file || loading}>{loading ? 'בודק…' : 'הצגת תצוגה מקדימה'}</button>
      </form>
      {error && <p role="alert" style={{ color: 'crimson' }}>הקובץ נדחה: {error}</p>}
      {result && (
        <>
          <p>
            <strong>{result.summary.total}</strong> שורות: {result.summary.valid} תקינות,{' '}
            {result.summary.error} עם שגיאות, {result.summary.duplicate} כפולות.
            {' '}שום דבר עוד לא נשמר.
          </p>
          <table style={{ borderCollapse: 'collapse', width: '100%' }}>
            <thead>
              <tr>
                <th style={cell}>שורה</th>
                {COLUMNS.map(([key, label]) => <th key={key} style={cell}>{label}</th>)}
                <th style={cell}>מצב</th>
                <th style={cell}>פירוט</th>
              </tr>
            </thead>
            <tbody>
              {result.rows.map(r => (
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
    </section>
  )
}
