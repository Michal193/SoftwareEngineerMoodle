// Calls the feedback review API of backend-ai (task 157). See docs/ai-feedback-api.md.
import { SERVICES } from '../../api.js'
import { NO_PERMISSION } from '../../noPermission.js'
import { withTimeLimit } from './timeLimit.js'

const ERRORS = {
  401: 'יש להתחבר מחדש למערכת.',
  403: NO_PERMISSION,
  404: 'המשוב לא נמצא. רעננו את הרשימה.',
  409: 'המשוב כבר אושר ולא ניתן לשנות אותו. רעננו את הרשימה.',
}
const GENERIC_ERROR = 'הפעולה לא זמינה כרגע. אפשר לנסות שוב מאוחר יותר.'
// AB#281: longer than the server's own limits, so only a service that hangs is stopped.
const TIMEOUT_MS = 30000

async function call(path, accessToken, { method = 'GET', body, signal } = {}) {
  let response
  let data
  try {
    response = await fetch(`${SERVICES.ai}/api/ai/feedback${path}`, {
      method,
      signal: withTimeLimit(signal, TIMEOUT_MS),
      headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${accessToken}` },
      body: body && JSON.stringify(body),
    })
    if (response.ok) data = await response.json()
  } catch (e) {
    if (e.name === 'AbortError') throw e
    throw new Error(GENERIC_ERROR)
  }
  if (!response.ok) {
    // The status lets a screen react to an expired session (task 159).
    throw Object.assign(new Error(ERRORS[response.status] || GENERIC_ERROR), { status: response.status })
  }
  return data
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