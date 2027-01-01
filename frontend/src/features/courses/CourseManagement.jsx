// AB#246, AB#255: an admin creates or edits a course and assigns an active lecturer to it.
// Only active lecturers can be chosen. A lecturer who became inactive stays visible with a
// clear error, and saving is blocked until an active lecturer is selected.
import { useCallback, useEffect, useRef, useState } from 'react'
import { getActiveLecturers, getManagedCourses, saveCourse } from './courseAdminApi.js'

const INACTIVE_LECTURER = 'המרצה שנבחר אינו פעיל ולא ניתן לשבץ אותו לקורס'
const cell = { border: '1px solid #ddd', padding: '4px 8px', textAlign: 'right' }
const EMPTY = { courseId: null, title: '', lecturer: null } // lecturer: { id, name }

export default function CourseManagement({ session, onSessionExpired }) {
  const [courses, setCourses] = useState(null)
  const [lecturers, setLecturers] = useState(null)
  const [form, setForm] = useState(EMPTY)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const saving = useRef(false) // blocks a second click before React re-renders

  const failed = useCallback(failure => {
    if (failure.code === 'SESSION_EXPIRED') onSessionExpired?.()
    else setError(failure.message)
  }, [onSessionExpired])

  const load = useCallback(async () => {
    const [courseList, lecturerList] = await Promise.all([getManagedCourses(session), getActiveLecturers(session)])
    setCourses(courseList)
    setLecturers(lecturerList)
  }, [session])

  useEffect(() => { load().catch(failed) }, [load, failed])

  const inactiveSelected = Boolean(form.lecturer && lecturers && !lecturers.some(l => l.id === form.lecturer.id))
  const canSave = !busy && lecturers && form.title.trim() && form.lecturer && !inactiveSelected

  async function save(event) {
    event.preventDefault()
    if (!canSave || saving.current) return
    saving.current = true
    setBusy(true); setError(''); setMessage('')
    try {
      await saveCourse(session, form.courseId, form.title.trim(), form.lecturer.id)
      setMessage(form.courseId ? 'הקורס עודכן.' : 'הקורס נוצר.')
      setForm(EMPTY)
      await load()
    } catch (failure) {
      failed(failure)
      // The lecturer changed while the form was open: the new list marks her as inactive.
      if (failure.code === 'LECTURER_INACTIVE') await load().catch(failed)
    } finally {
      saving.current = false
      setBusy(false)
    }
  }

  function edit(course) {
    setError(''); setMessage('')
    setForm({ courseId: course.id, title: course.title, lecturer: course.lecturers[0] || null })
  }

  function chooseLecturer(id) {
    setError('')
    setForm(current => ({ ...current, lecturer: lecturers.find(l => l.id === id) || null }))
  }

  return <section dir="rtl">
    <h2>ניהול קורסים</h2>
    {message && <p role="status">{message}</p>}
    {error && !inactiveSelected && <p role="alert" style={{ color: 'crimson' }}>{error}</p>}
    {!lecturers && !error && <p>טוען…</p>}
    {lecturers && <form onSubmit={save} aria-busy={busy}>
      <fieldset disabled={busy} style={{ display: 'grid', gap: 12, maxWidth: 480, boxSizing: 'border-box' }}>
        <legend>{form.courseId ? 'עריכת קורס' : 'קורס חדש'}</legend>
        <label htmlFor="course-title">שם הקורס</label>
        <input id="course-title" value={form.title} maxLength={200} required
          onChange={e => setForm(current => ({ ...current, title: e.target.value }))} />
        <label htmlFor="course-lecturer">מרצה</label>
        <select id="course-lecturer" value={form.lecturer?.id || ''} required onChange={e => chooseLecturer(e.target.value)}
          aria-invalid={inactiveSelected} aria-describedby={inactiveSelected ? 'lecturer-error' : undefined}>
          <option value="">בחירת מרצה</option>
          {inactiveSelected && <option value={form.lecturer.id} disabled>{form.lecturer.name} (לא פעיל)</option>}
          {lecturers.map(l => <option key={l.id} value={l.id}>{l.name} – {l.email}</option>)}
        </select>
        {inactiveSelected && <p id="lecturer-error" role="alert" style={{ color: 'crimson', margin: 0 }}>{INACTIVE_LECTURER}</p>}
        {lecturers.length === 0 && <p style={{ margin: 0 }}>אין כרגע מרצים פעילים במערכת.</p>}
        <div>
          <button type="submit" disabled={!canSave}>{busy ? 'שומר…' : 'שמירה'}</button>{' '}
          {form.courseId && <button type="button" onClick={() => { setForm(EMPTY); setError('') }}>ביטול עריכה</button>}
        </div>
      </fieldset>
    </form>}
    {courses && (courses.length === 0 ? <p>אין עדיין קורסים.</p> : <div style={{ overflowX: 'auto' }}>
      <table style={{ borderCollapse: 'collapse', width: '100%', marginTop: 12 }}>
        <thead><tr>{['קורס', 'מרצה', 'פעולה'].map(h => <th key={h} style={cell}>{h}</th>)}</tr></thead>
        <tbody>{courses.map(course => <tr key={course.id}>
          <td style={cell}>{course.title}</td>
          <td style={cell}>{course.lecturers.length === 0 ? 'לא שובץ' :
            course.lecturers.map(l => (l.active ? l.name : `${l.name} (לא פעיל)`)).join(', ')}</td>
          <td style={cell}>
            <button type="button" onClick={() => edit(course)} aria-label={`עריכת ${course.title}`}
              disabled={busy || course.lecturers.length > 1}
              title={course.lecturers.length > 1 ? 'לקורס משובצים כמה מרצים, ולכן אי אפשר לערוך אותו כאן' : undefined}>עריכה</button>
          </td>
        </tr>)}</tbody>
      </table>
    </div>)}
  </section>
}
