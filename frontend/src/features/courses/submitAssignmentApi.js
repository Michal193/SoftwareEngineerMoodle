import { SERVICES } from '../../api.js'

export class SubmissionApiError extends Error {
  constructor(status, message) {
    super(message)
    this.name = 'SubmissionApiError'
    this.status = status
  }
}

async function responseBody(response) {
  try {
    return await response.json()
  } catch {
    return null
  }
}

async function requestSubmission(url, options) {
  let response
  try {
    response = await fetch(url, options)
  } catch {
    throw new SubmissionApiError(0, 'לא ניתן להתחבר לשירות המטלות. נסו שוב.')
  }

  const body = await responseBody(response)
  if (!response.ok) {
    const message = typeof body?.detail === 'string'
      ? body.detail
      : `הבקשה נכשלה (שגיאה ${response.status}).`
    throw new SubmissionApiError(response.status, message)
  }
  if (!body || typeof body !== 'object' || Array.isArray(body)) {
    throw new SubmissionApiError(502, 'השרת החזיר אישור הגשה לא תקין.')
  }
  return body
}

export function submitAssignment(courseId, assignmentId, file, accessToken) {
  const formData = new FormData()
  formData.append('file', file)

  return requestSubmission(
    `${SERVICES.courses}/api/courses/${encodeURIComponent(courseId)}/assignments/${encodeURIComponent(assignmentId)}/submissions`,
    {
      method: 'POST',
      headers: { Authorization: `Bearer ${accessToken}` },
      body: formData,
    },
  )
}

export function getMySubmissionReceipt(courseId, assignmentId, accessToken) {
  return requestSubmission(
    `${SERVICES.courses}/api/courses/${encodeURIComponent(courseId)}/assignments/${encodeURIComponent(assignmentId)}/submissions/me`,
    {
      method: 'GET',
      headers: { Authorization: `Bearer ${accessToken}` },
    },
  )
}
