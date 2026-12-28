import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import book from '../src/assets/moodle-book.png'
import PageDock from '../src/components/PageDock.jsx'
import StatusMessage from '../src/components/StatusMessage.jsx'
import '../src/site.css'

const roles = { student: 'סטודנטית', lecturer: 'מרצה', assistant: 'מתרגלת', admin: 'מנהלת' }
const screens = {
  login: 'כניסה',
  recovery: 'איפוס סיסמה',
  otp: 'אימות דו־שלבי',
  home: 'לוח למידה',
  course: 'קורס',
  assignments: 'הגשת מטלות',
  grades: 'ציונים והגשות',
  profile: 'הגדרות אבטחה',
  admin: 'ייבוא וניהול משתמשים',
  activity: 'פעילות והודעות',
}
const authPages = ['login', 'recovery', 'otp']
const rolePages = {
  student: ['home', 'course', 'assignments', 'grades', 'profile', 'activity'],
  lecturer: ['home', 'course', 'assignments', 'grades', 'profile', 'activity'],
  assistant: ['home', 'course', 'assignments', 'grades', 'profile', 'activity'],
  admin: ['admin', 'profile', 'activity'],
}

function AdminPreview() {
  const [stage, setStage] = useState('upload')
  const [blocked, setBlocked] = useState(false)
  const dialog = useRef(null)

  return <>
    <h1>ייבוא וניהול משתמשים</h1>
    <section className="content-card">
      <h2>ייבוא משתמשים</h2>
      {stage === 'upload' && <div className="field-stack">
        <label htmlFor="csv-preview">קובץ CSV</label>
        <input type="file" id="csv-preview" accept=".csv,text/csv" />
        <button type="button" onClick={() => setStage('review')}>תצוגה מקדימה לנתוני דוגמה</button>
      </div>}
      {stage === 'review' && <>
        <StatusMessage>שורה אחת מוכנה לייבוא.</StatusMessage>
        <div className="table-scroll" tabIndex={0} role="region" aria-label="תצוגה מקדימה לייבוא">
          <table className="data-table">
            <caption>משתמשים בקובץ הדוגמה</caption>
            <thead><tr><th scope="col">שם</th><th scope="col">אימייל</th><th scope="col">תפקיד</th></tr></thead>
            <tbody><tr><td>נועה לוי</td><td><bdi>noa@example.invalid</bdi></td><td>סטודנטית</td></tr></tbody>
          </table>
        </div>
        <div className="action-row">
          <button className="primary-button" type="button" onClick={() => setStage('report')}>הדמיית ייבוא</button>
          <button type="button" onClick={() => setStage('upload')}>חזרה</button>
        </div>
      </>}
      {stage === 'report' && <>
        <StatusMessage tone="success">דוח הדוגמה מציג ייבוא מוצלח של משתמשת אחת.</StatusMessage>
        <button type="button" onClick={() => setStage('upload')}>חזרה לייבוא</button>
      </>}
    </section>
    <section className="content-card">
      <h2>ניהול חשבונות</h2>
      <div className="table-scroll" tabIndex={0} role="region" aria-label="חשבונות במערכת">
        <table className="data-table">
          <thead><tr><th scope="col">משתמשת</th><th scope="col">סטטוס</th><th scope="col">פעולה</th></tr></thead>
          <tbody><tr><td>נועה לוי</td><td><span className="badge">{blocked ? 'חסומה' : 'פעילה'}</span></td>
            <td><button type="button" onClick={() => dialog.current.showModal()}>{blocked ? 'ביטול חסימה' : 'חסימה'}</button></td></tr></tbody>
        </table>
      </div>
      <dialog className="dialog" ref={dialog} aria-labelledby="block-title">
        <h2 id="block-title">{blocked ? 'לבטל את החסימה של נועה לוי?' : 'לחסום את החשבון של נועה לוי?'}</h2>
        <form method="dialog" className="action-row">
          <button autoFocus>ביטול</button>
          <button className="primary-button" onClick={() => setBlocked(value => !value)}>אישור</button>
        </form>
      </dialog>
    </section>
  </>
}

function AccountPreview({ page, go, enter }) {
  const [requested, setRequested] = useState(false)
  return <div className="screen--auth">
    <div className="auth-art" aria-hidden="true"><img src={book} alt="" /></div>
    <div className="auth-body">
      <div className="auth-form">
        <h1>{screens[page]}</h1>
        <form onSubmit={event => {
          event.preventDefault()
          if (page === 'recovery') setRequested(true)
          else if (page === 'otp') enter()
          else go('otp')
        }}>
          <fieldset>
            {page === 'login' && <>
              <label htmlFor="sample-user">שם משתמש</label>
              <input id="sample-user" defaultValue="student" />
              <label htmlFor="sample-password">סיסמה</label>
              <input id="sample-password" type="password" defaultValue="preview-only" />
            </>}
            {page === 'recovery' && <>
              <label htmlFor="sample-email">כתובת אימייל</label>
              <input id="sample-email" type="email" dir="ltr" defaultValue="noa@example.invalid" required />
            </>}
            {page === 'otp' && <>
              <label htmlFor="sample-code">קוד אימות בן שש ספרות</label>
              <input id="sample-code" dir="ltr" inputMode="numeric" pattern="[0-9]{6}" maxLength={6}
                autoComplete="off" defaultValue="123456" required />
            </>}
            <button type="submit" className="primary-button">{page === 'recovery' ? 'הדמיית שליחת קישור' : 'המשך'}</button>
          </fieldset>
        </form>
        {requested && <StatusMessage tone="success">הדוגמה מציגה אישור בקשה לאיפוס סיסמה.</StatusMessage>}
        {page === 'login' ? <button type="button" className="auth-switch" onClick={() => go('recovery')}>שכחת סיסמה?</button>
          : <button type="button" className="auth-switch" onClick={() => go('login')}>חזרה לכניסה</button>}
      </div>
    </div>
  </div>
}

const sampleAssignments = [
  { id: 'trees', title: 'תרגיל 3 | עצים בינאריים', course: 'מבני נתונים', due: '2027-01-28', dateLabel: '28 בינואר',
    instructions: 'ממשו מעבר על עץ בינארי והוסיפו בדיקות לקוד.' },
  { id: 'graphs', title: 'תרגיל 4 | גרפים', course: 'מבני נתונים', due: '2027-02-04', dateLabel: '4 בפברואר',
    instructions: 'ממשו חיפוש לרוחב והדגימו אותו על גרף קטן.' },
  { id: 'requirements', title: 'מסמך דרישות', course: 'הנדסת תוכנה', due: '2027-02-08', dateLabel: '8 בפברואר',
    instructions: 'הגישו מסמך דרישות קצר עם שני סיפורי משתמש ותנאי קבלה.' },
]

function AssignmentTiles({ assignments, onOpen }) {
  if (!assignments.length) return <StatusMessage tone="empty">אין מטלות פתוחות להגשה.</StatusMessage>

  return <ul className="assignment-grid" aria-label="מטלות פתוחות">
    {assignments.map(item => <li key={item.id}>
      <button className="assignment-tile" type="button" onClick={() => onOpen(item.id)}>
        <strong>{item.title}</strong>
        <span className="assignment-tile__course">{item.course}</span>
        <time dateTime={item.due}>עד {item.dateLabel}</time>
      </button>
    </li>)}
  </ul>
}

function AssignmentPreview({ assignment, staff, submitted, onSubmit, onBack }) {
  return <div className="content-page content-page--form">
    <button type="button" className="course-back" onClick={onBack}>חזרה למטלות</button>
    <h1>{assignment.title}</h1>
    <section className="content-card">
      <span className="badge">{submitted ? 'הוגש' : 'פתוחה להגשות'}</span>
      <p>תאריך הגשה <time dateTime={assignment.due}>{assignment.dateLabel}</time></p>
      <p>{assignment.instructions}</p>
      {staff ? <p>הגשות לבדיקה מופיעות במסך ציונים והגשות.</p> :
        !submitted && <form className="field-stack" onSubmit={event => { event.preventDefault(); onSubmit() }}>
          <label htmlFor="assignment-file">קובץ פתרון</label>
          <input id="assignment-file" type="file" required />
          <button type="submit" className="primary-button">הדמיית הגשה</button>
        </form>}
    </section>
    {submitted && <StatusMessage tone="success">תצוגת דוגמה של הגשה שנקלטה.</StatusMessage>}
  </div>
}

function Preview() {
  const [role, setRole] = useState('student')
  const [page, setPage] = useState('login')
  const [course, setCourse] = useState('מבני נתונים')
  const [assignmentId, setAssignmentId] = useState(null)
  const [submittedIds, setSubmittedIds] = useState([])
  const content = useRef(null)
  const first = useRef(true)
  const isAuth = authPages.includes(page)
  const home = rolePages[role][0]
  const activeAssignment = sampleAssignments.find(item => item.id === assignmentId)
  const openAssignments = role === 'student'
    ? sampleAssignments.filter(item => !submittedIds.includes(item.id))
    : sampleAssignments
  useEffect(() => {
    if (first.current) { first.current = false; return }
    content.current?.focus()
  }, [page])

  function openCourse(title) {
    setCourse(title)
    setPage('course')
  }

  function openAssignment(id) {
    setAssignmentId(id)
    setPage('assignment')
  }

  function renderPage() {
    switch (page) {
      case 'admin': return <AdminPreview />
      case 'home': return <>
        <h1>{role === 'student' ? 'לוח הלמידה שלי' : 'לוח ההוראה שלי'}</h1>
        <section className="learning-hero"><div><h2>מבני נתונים</h2>
          <button type="button" className="secondary-cta" onClick={() => openCourse('מבני נתונים')}>לקורס</button>
        </div></section>
        <ul className="course-grid" aria-label="קורסים לדוגמה">
          <li><button type="button" className="course-card" onClick={() => openCourse('מבני נתונים')}>מבני נתונים</button></li>
          <li><button type="button" className="course-card" onClick={() => openCourse('הנדסת תוכנה')}>הנדסת תוכנה</button></li>
        </ul>
        <section><h2>מטלות קרובות</h2>
          <AssignmentTiles assignments={openAssignments} onOpen={openAssignment} />
        </section>
      </>
      case 'course': return <>
        <h1>{course}</h1>
        <section className="content-card"><h2>חומרי לימוד</h2><p>מצגת פתיחה</p></section>
        <section><h2>מטלות</h2>
          <AssignmentTiles assignments={openAssignments.filter(item => item.course === course)} onOpen={openAssignment} />
        </section>
      </>
      case 'assignments': return <>
        <h1>הגשת מטלות</h1>
        <AssignmentTiles assignments={openAssignments} onOpen={openAssignment} />
      </>
      case 'assignment': return <AssignmentPreview assignment={activeAssignment} staff={role !== 'student'}
        submitted={submittedIds.includes(assignmentId)} onSubmit={() => setSubmittedIds(ids => [...ids, assignmentId])}
        onBack={() => setPage('assignments')} />
      case 'grades': return <>
        <h1>ציונים והגשות</h1>
        <div className="content-card table-scroll" tabIndex={0} role="region" aria-label="טבלת ציונים והגשות">
          <table className="data-table">
            <thead><tr><th scope="col">מטלה</th><th scope="col">ציון</th><th scope="col">משוב</th></tr></thead>
            <tbody><tr><td>תרגיל 2</td><td>92</td><td>מימוש נכון. כדאי להוסיף מקרה קצה לעץ ריק.</td></tr></tbody>
          </table>
        </div>
      </>
      case 'profile': return <>
        <h1>הגדרות אבטחה</h1>
        <section className="content-card"><h2>אימות דו־שלבי</h2>
          <label><input type="checkbox" /> בקשת קוד אימות נוסף בעת כניסה</label>
        </section>
      </>
      case 'activity': return <>
        <h1>פעילות והודעות</h1>
        <StatusMessage>התרגיל הבא במבני נתונים פתוח להגשה.</StatusMessage>
        <section className="content-card">
          <h2>פעילות הקורס</h2><p>תרגולים אחרונים <strong>2</strong></p>
        </section>
      </>
      default: return <AccountPreview key={page} page={page} go={setPage} enter={() => setPage(home)} />
    }
  }

  return <div className={isAuth ? 'site' : 'site site--signed-in'}>
    <header className="site-header">
      <button type="button" className="brand" dir="ltr" onClick={() => setPage('login')}><img src={book} alt="" />Moodle</button>
      <span className="badge">אבטיפוס · נתוני דוגמה</span>
      <label>תפקיד{' '}<select value={role} onChange={event => {
        setRole(event.target.value)
        if (!isAuth) setPage(rolePages[event.target.value][0])
      }}>
        {Object.entries(roles).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
    </header>
    {!isAuth && <PageDock pages={rolePages[role].map(id => [id, screens[id]])} activePage={page === 'assignment' ? 'assignments' : page}
      onNavigate={id => id === 'course' ? openCourse('מבני נתונים') : setPage(id)} label="ניווט באבטיפוס" />}
    <div className="site-layout">
      <main key={page} ref={content} className={isAuth ? 'screen page-enter' : 'screen screen-body page-enter'} tabIndex={-1}>
        {renderPage()}
      </main>
    </div>
  </div>
}

createRoot(document.getElementById('root')).render(<Preview />)
