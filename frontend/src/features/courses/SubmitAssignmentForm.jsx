import { NO_PERMISSION } from '../../noPermission.js'
import { useEffect, useRef, useState } from 'react'
import {
  getMySubmissionReceipt,
  SubmissionApiError,
  submitAssignment,
} from './submitAssignmentApi.js'

const MAX_FILE_SIZE = 5 * 1024 * 1024
const ALLOWED_CONTENT_TYPES = {
  pdf: ['application/pdf'],
  doc: ['application/msword'],
  docx: ['application/vnd.openxmlformats-officedocument.wordprocessingml.document'],
  ppt: ['application/vnd.ms-powerpoint'],
  pptx: ['application/vnd.openxmlformats-officedocument.presentationml.presentation'],
  xls: ['application/vnd.ms-excel'],
  xlsx: ['application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'],
  txt: ['text/plain'],
  csv: ['text/csv', 'text/plain', 'application/vnd.ms-excel'],
}
const ACCEPTED_TYPES = Object.keys(ALLOWED_CONTENT_TYPES)
  .map(extension => `.${extension}`)
  .join(',')

function errorMessage(error) {
  if (!(error instanceof SubmissionApiError)) {
    return error?.message || 'אירעה שגיאה בהגשת המטלה. נסו שוב.'
  }
  switch (error.status) {
    case 401:
      return 'נדרשת התחברות מחדש כדי להגיש את המטלה.'
    case 403:
      return NO_PERMISSION
    case 404:
      return 'המטלה או ההגשה לא נמצאה.'
    case 400:
      return 'הקובץ אינו תקין. בדקו את הסוג ואת התוכן שלו ונסו שוב.'
    case 409:
      return 'כבר הגשת את המטלה הזאת.'
    case 410:
      return 'מועד ההגשה עבר, ולא ניתן להגיש את המטלה.'
    case 413:
      return 'הקובץ גדול מהמותר (5 MiB).'
    case 502:
      return 'לא התקבל אישור שההגשה נשמרה. בדקו אם יש הגשה קיימת לפני שמנסים שוב.'
    case 503:
      return 'שירות ההגשות אינו זמין כרגע. נסו שוב מאוחר יותר.'
    default:
      return error.message
  }
}

function validateFile(file) {
  if (!file) return 'יש לבחור קובץ להגשה.'
  if (file.size === 0) return 'לא ניתן להגיש קובץ ריק.'
  if (file.size > MAX_FILE_SIZE) return 'הקובץ גדול מהמותר (5 MiB).'

  const extension = file.name.includes('.')
    ? file.name.split('.').pop().toLowerCase()
    : ''
  const contentTypes = ALLOWED_CONTENT_TYPES[extension]
  if (!contentTypes) return 'סוג הקובץ אינו נתמך.'
  const contentType = (file.type || '').split(';', 1)[0].trim().toLowerCase()
  if (!contentTypes.includes(contentType)) {
    return 'סיומת הקובץ אינה תואמת לסוג התוכן שלו.'
  }
  return ''
}

function formatTimestamp(value) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString('he-IL')
}

function SubmissionReceipt({ receipt }) {
  return (
    <section aria-label="אישור הגשה" role="status">
      <h4>ההגשה נשמרה בהצלחה</h4>
      <p>שם הקובץ: {receipt.file_name}</p>
      <p>מועד ההגשה: {formatTimestamp(receipt.submitted_at)}</p>
    </section>
  )
}

// Only decides what to display. The server and the database check the due date again.
function isPastDue(assignment) {
  return new Date(assignment.due_date).getTime() < Date.now()
}

export default function SubmitAssignmentForm({ courseId, assignment, accessToken }) {
  const [file, setFile] = useState(null)
  const [receipt, setReceipt] = useState(null)
  const [pending, setPending] = useState('') // 'check' or 'submit' while waiting for the server
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const latestRequest = useRef(0) // an answer that arrives after the screen changed is ignored
  const pastDue = isPastDue(assignment)

  async function handleSubmit(event) {
    event.preventDefault()
    const validationError = validateFile(file)
    setError(validationError)
    setNotice('')
    if (validationError || pending) return
    if (!accessToken) {
      setError('נדרשת התחברות כדי להגיש את המטלה.')
      return
    }

    const requestId = ++latestRequest.current
    setPending('submit')
    try {
      const saved = await submitAssignment(courseId, assignment.id, file, accessToken)
      if (requestId === latestRequest.current) setReceipt(saved)
    } catch (requestError) {
      if (requestId === latestRequest.current) setError(errorMessage(requestError))
    } finally {
      if (requestId === latestRequest.current) setPending('')
    }
  }

  // Runs when the screen opens, so a receipt is shown again after a page refresh.
  async function checkReceipt({ announceMissing }) {
    const requestId = ++latestRequest.current
    setPending('check')
    setError('')
    setNotice('')
    try {
      const saved = await getMySubmissionReceipt(courseId, assignment.id, accessToken)
      if (requestId === latestRequest.current) setReceipt(saved)
    } catch (requestError) {
      if (requestId !== latestRequest.current) return
      if (requestError instanceof SubmissionApiError && requestError.status === 404) {
        if (announceMissing) setNotice('לא נמצאה הגשה קודמת למטלה זו.')
      } else {
        setError(`לא ניתן לבדוק אם כבר הוגשה מטלה. ${errorMessage(requestError)}`)
      }
    } finally {
      if (requestId === latestRequest.current) setPending('')
    }
  }

  useEffect(() => {
    setReceipt(null)
    if (accessToken) checkReceipt({ announceMissing: false })
    return () => { latestRequest.current += 1 }
  }, [courseId, assignment.id, accessToken])

  return (
    <section aria-label={`הגשת מטלה ${assignment.title}`}>
      <h4>הגשת מטלה</h4>
      {receipt && <SubmissionReceipt receipt={receipt} />}
      {!receipt && pastDue && <p>מועד ההגשה עבר, ולא ניתן להגיש את המטלה.</p>}
      {!receipt && !pastDue && (
        <form onSubmit={handleSubmit} noValidate>
          <label htmlFor={`submission-file-${assignment.id}`}>בחירת קובץ</label>
          <input
            id={`submission-file-${assignment.id}`}
            type="file"
            accept={ACCEPTED_TYPES}
            aria-describedby={`submission-help-${assignment.id}`}
            onChange={event => {
              setFile(event.target.files?.[0] || null)
              setError('')
            }}
          />
          <p id={`submission-help-${assignment.id}`}>פורמטים מותרים: PDF, DOC/DOCX, PPT/PPTX, XLS/XLSX, TXT, CSV. עד 5 MiB.</p>
          <button type="submit" disabled={Boolean(pending)}>
            {pending === 'submit' ? 'שולחת…' : 'שליחת המטלה'}
          </button>
        </form>
      )}
      {!receipt && (
        <button type="button" onClick={() => checkReceipt({ announceMissing: true })} disabled={Boolean(pending)}>
          בדיקת הגשה קיימת
        </button>
      )}
      {pending === 'submit' && <p role="status">מעבדת את ההגשה…</p>}
      {pending === 'check' && <p role="status">בודקת אם כבר יש הגשה…</p>}
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
    </section>
  )
}
