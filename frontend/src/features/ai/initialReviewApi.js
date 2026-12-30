// Calls POST /api/ai/submissions/{id}/analyze of backend-ai (task 286).
import { SERVICES } from '../../api.js'

const ERRORS = {
  401: 'יש להתחבר מחדש למערכת.',
  403: 'אין לך הרשאה לבדוק את ההגשה הזאת.',
  404: 'ההגשה או הקובץ שלה לא נמצאו.',
  409: 'כבר קיימת טיוטת משוב להגשה הזאת. אפשר לראות אותה במסך "אישור משוב AI".',
  413: 'הקובץ גדול מדי לבדיקה.',
  415: 'סוג הקובץ אינו נתמך. אפשר לבדוק קובצי txt, docx או pdf.',
  422: 'הקובץ ריק או שלא ניתן לקרוא אותו.',
}
export const GENERIC_ERROR = 'הפעולה לא זמינה כרגע. אפשר לנסות שוב מאוחר יותר. ההגשה לא שונתה.'

export async function analyzeSubmission({ submissionId, courseId, assignmentId, accessToken, signal }) {
  let response
  try {
    response = await fetch(
      `${SERVICES.ai}/api/ai/submissions/${encodeURIComponent(submissionId)}/analyze`,
      {
        method: 'POST',
        signal,
        headers: { Authorization: `Bearer ${accessToken}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({ course_id: courseId, assignment_id: assignmentId }),
      },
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
  if (data?.status !== 'pending' || typeof data.feedbackText !== 'string') throw new Error(GENERIC_ERROR)
  return data
}
