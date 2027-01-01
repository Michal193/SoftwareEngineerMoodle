// Calls POST /api/ai/submissions/{id}/prepare of backend-ai (tasks 141-142).
import { SERVICES } from '../../api.js'
import { NO_PERMISSION } from '../../noPermission.js'

const ERRORS = {
  401: 'יש להתחבר מחדש למערכת.',
  403: NO_PERMISSION,
  404: 'ההגשה או הקובץ שלה לא נמצאו.',
  413: 'הקובץ גדול מדי לבדיקה.',
  415: 'סוג הקובץ אינו נתמך. אפשר לבדוק קובצי txt, docx או pdf.',
  422: 'הקובץ ריק או שלא ניתן לקרוא אותו.',
}
export const GENERIC_ERROR = 'הפעולה לא זמינה כרגע. אפשר לנסות שוב מאוחר יותר. ההגשה לא שונתה.'

export async function prepareSubmission(submissionId, accessToken, signal) {
  let response
  try {
    response = await fetch(
      `${SERVICES.ai}/api/ai/submissions/${encodeURIComponent(submissionId)}/prepare`,
      { method: 'POST', signal, headers: { Authorization: `Bearer ${accessToken}` } },
    )
  } catch (e) {
    if (e.name === 'AbortError') throw e
    throw new Error(GENERIC_ERROR)
  }
  if (!response.ok) {
    const error = new Error(ERRORS[response.status] || GENERIC_ERROR)
    error.status = response.status
    throw error
  }
  const data = await response.json().catch(() => null)
  if (data?.status !== 'ready' || typeof data.fileName !== 'string') throw new Error(GENERIC_ERROR)
  return data
}
