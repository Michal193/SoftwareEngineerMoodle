import { useState } from 'react'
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
      return 'אין הרשאה להגיש מטלה בקורס זה.'
    case 404:
      return 'המטלה או ההגשה לא נמצאה.'
    case 400:
      return 'הקובץ אינו תקין. בדקו את הסוג ואת התוכן שלו ונסו שוב.'
    case 409:
      return 'כבר הגשת את המטלה הזאת.'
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

export default function SubmitAssignmentForm({ courseId, assignment, accessToken }) {
  const [file, setFile] = useState(null)
  const [receipt, setReceipt] = useState(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')

  async function handleSubmit(event) {
    event.preventDefault()
    const validationError = validateFile(file)
    setError(validationError)
    setNotice('')
    if (validationError || loading) return
    if (!accessToken) {
      setError('נדרשת התחברות כדי להגיש את המטלה.')
      return
    }

    setLoading(true)
    try {
      const savedReceipt = await submitAssignment(
        courseId,
        assignment.id,
        file,
        accessToken,
      )
      setReceipt(savedReceipt)
    } catch (requestError) {
      setError(errorMessage(requestError))
    } finally {
      setLoading(false)
    }
  }

  async function handleCheckReceipt() {
    if (!accessToken) {
      setError('נדרשת התחברות כדי לבדוק הגשה קיימת.')
      return
    }

    setLoading(true)
    setError('')
    setNotice('')
    try {
      setReceipt(await getMySubmissionReceipt(courseId, assignment.id, accessToken))
    } catch (requestError) {
      if (requestError instanceof SubmissionApiError && requestError.status === 404) {
        setReceipt(null)
        setNotice('לא נמצאה הגשה קודמת למטלה זו.')
      } else {
        setError(errorMessage(requestError))
      }
    } finally {
      setLoading(false)
    }
  }

  return (
    <section aria-label={`הגשת מטלה ${assignment.title}`}>
      <h4>הגשת מטלה</h4>
      <form onSubmit={handleSubmit} noValidate>
        <label htmlFor={`submission-file-${assignment.id}`}>בחירת קובץ</label>
        <input
          id={`submission-file-${assignment.id}`}
          type="file"
          accept={ACCEPTED_TYPES}
          onChange={event => {
            setFile(event.target.files?.[0] || null)
            setError('')
          }}
        />
        <p>פורמטים מותרים: PDF, DOC/DOCX, PPT/PPTX, XLS/XLSX, TXT, CSV. עד 5 MiB.</p>
        <button type="submit" disabled={loading}>
          {loading ? 'שולחת…' : 'שליחת המטלה'}
        </button>
      </form>
      <button type="button" onClick={handleCheckReceipt} disabled={loading}>
        בדיקת הגשה קיימת
      </button>
      {loading && <p role="status">מעבדת את ההגשה…</p>}
      {error && <p role="alert">{error}</p>}
      {notice && <p role="status">{notice}</p>}
      {receipt && <SubmissionReceipt receipt={receipt} />}
    </section>
  )
}
