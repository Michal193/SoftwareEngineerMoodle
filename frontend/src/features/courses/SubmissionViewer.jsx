import { useEffect, useRef, useState } from 'react'
import { downloadFile } from './fileDownload.js'
import { createFileCache, loadSubmissionFile } from './submissionFiles.js'

const FILES_AHEAD = 2

// US 116: shows one submission inside the page and moves to the next or previous one.
// The next files are loaded in advance, so moving forward does not wait for the network.
export default function SubmissionViewer({ submissions, index, onIndexChange, accessToken, onClose }) {
  const [shown, setShown] = useState(null) // { id, file } or { id, error }
  const [attempt, setAttempt] = useState(0)
  const [downloadError, setDownloadError] = useState('')
  const token = useRef(accessToken)
  token.current = accessToken // the login is renewed while grading; the loaded files stay valid
  const section = useRef(null)
  const cache = useRef(null)
  cache.current ??= createFileCache(submission => loadSubmissionFile(submission, token.current))

  const submission = submissions[index]

  useEffect(() => {
    let active = true
    setDownloadError('')
    cache.current.keepOnly(submissions.slice(Math.max(index - 1, 0), index + FILES_AHEAD + 1))
    cache.current.get(submission)
      .then(file => active && setShown({ id: submission.id, file }))
      .catch(error => active && setShown({ id: submission.id, error: error.message }))
      .then(() => {
        // Only now, so that loading in advance does not slow down the displayed file.
        if (!active) return
        for (const next of submissions.slice(index + 1, index + FILES_AHEAD + 1)) {
          cache.current.get(next).catch(() => {}) // tried again when the user gets there
        }
      })
    return () => { active = false }
  }, [index, attempt, submissions])

  // The table above may be long, so the page moves to the file that was opened.
  useEffect(() => { section.current.scrollIntoView?.({ block: 'start' }) }, [index])

  useEffect(() => () => cache.current.keepOnly([]), [])

  const current = shown?.id === submission.id ? shown : null

  function retry() {
    setShown(null)
    setAttempt(attempt + 1)
  }

  async function download() {
    setDownloadError('')
    try {
      await downloadFile(`/api/courses/submissions/${encodeURIComponent(submission.id)}/download`, accessToken)
    } catch (error) {
      setDownloadError(error.message)
    }
  }

  return (
    <section ref={section} dir="rtl" aria-label="תצוגת הגשה" style={{ minHeight: '90vh' }}>
      <p aria-live="polite">
        <strong>{submission.student_name}</strong> (הגשה {index + 1} מתוך {submissions.length})
      </p>
      <button type="button" disabled={index === 0} onClick={() => onIndexChange(index - 1)}>
        ההגשה הקודמת
      </button>{' '}
      <button type="button" disabled={index === submissions.length - 1} onClick={() => onIndexChange(index + 1)}>
        ההגשה הבאה
      </button>{' '}
      <button type="button" onClick={onClose}>סגירת התצוגה</button>

      {!current && <p role="status">טוען את הקובץ…</p>}
      {current?.error && (
        <>
          <p role="alert">{current.error}</p>
          <button type="button" onClick={retry}>ניסיון חוזר</button>
        </>
      )}
      {current?.file?.kind === 'pdf' && (
        <iframe
          title={`הקובץ של ${submission.student_name}`}
          src={current.file.url}
          style={{ display: 'block', width: '100%', height: '75vh', marginTop: '1rem' }}
        />
      )}
      {current?.file?.kind === 'text' && (
        <pre dir="auto" style={{ whiteSpace: 'pre-wrap', maxHeight: '75vh', overflow: 'auto' }}>
          {current.file.text}
        </pre>
      )}
      {current?.file?.kind === 'other' && (
        <>
          <p>אי אפשר להציג קובץ מסוג זה בתוך הדף.</p>
          <button type="button" onClick={download}>הורדת {submission.file_name}</button>
          {downloadError && <p role="alert">{downloadError}</p>}
        </>
      )}
      {current?.file?.kind === 'none' && <p>אין קובץ מצורף להגשה זו.</p>}
    </section>
  )
}
