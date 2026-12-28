// Calls the feedback review API of backend-ai (task 157). See docs/ai-feedback-api.md.
import { SERVICES } from '../../api.js'

const ERRORS = {
  401: 'יש להתחבר מחדש למערכת.',
  403: 'רק מרצה או מתרגל יכולים לבצע את הפעולה.',
  404: 'המשוב לא נמצא. רעננו את הרשימה.',
  409: 'המשוב כבר אושר ולא ניתן לשנות אותו. רעננו את הרשימה.',
}
const GENERIC_ERROR = 'הפעולה נכשלה. נסו שוב מאוחר יותר.'

async function call(path, accessToken, { method = 'GET', body, signal } = {}) {
  let response
  try {
    response = await fetch(`${SERVICES.ai}/api/ai/feedback${path}`, {
      method,
      signal,
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${accessToken}` },
      body: body && JSON.stringify(body),
    })
  } catch (e) {
    if (e.name === 'AbortError') throw e
    throw new Error(GENERIC_ERROR)
  }
  if (!response.ok) {
    // The status lets a screen react to an expired session (task 159).
    throw Object.assign(new Error(ERRORS[response.status] || GENERIC_ERROR), { status: response.status })
  }
  return response.json()
}

export const listFeedback = (status, accessToken, signal) =>
  call(`?status=${encodeURIComponent(status)}`, accessToken, { signal })

export const saveFeedback = (id, changes, accessToken) =>
  call(`/${id}`, accessToken, { method: 'PATCH', body: changes })

export const approveFeedback = (id, accessToken) =>
  call(`/${id}/approve`, accessToken, { method: 'POST' })

export const rejectFeedback = (id, accessToken) =>
  call(`/${id}/reject`, accessToken, { method: 'POST' })

// Task 163: fetch lecturer + AI feedback bundle with attachments.
export const getFeedbackBundle = (assignmentId, studentId, accessToken, { submissionId, signal } = {}) => {
  const query = submissionId ? `?submission_id=${encodeURIComponent(submissionId)}` : ''
  return call(
    `/assignments/${encodeURIComponent(assignmentId)}/students/${encodeURIComponent(studentId)}/bundle${query}`,
    accessToken,
    { signal },
  )
}