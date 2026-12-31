import { SERVICES } from '../../api.js'
import { NOT_CONFIRMED, requestJson } from './serviceErrors.js'

export class SubmissionApiError extends Error {
  constructor(status, message) {
    super(message)
    this.name = 'SubmissionApiError'
    this.status = status
  }
}

const UPLOAD_TIMEOUT_MS = 120000 // up to 5MB, also on a slow connection

// AB#281: the message is always clear Hebrew. A submission counts as saved only when the
// server returned the receipt of this assignment.
async function requestReceipt(url, assignmentId, options, settings) {
  let receipt
  try {
    receipt = await requestJson(url, options, settings)
  } catch (error) {
    throw new SubmissionApiError(error.status, error.message)
  }
  const isReceipt = receipt?.assignment_id === assignmentId
    && ['submission_id', 'file_name', 'submitted_at'].every(field => typeof receipt[field] === 'string')
  if (!isReceipt) throw new SubmissionApiError(502, NOT_CONFIRMED)
  return receipt
}

export function submitAssignment(courseId, assignmentId, file, accessToken) {
  const formData = new FormData()
  formData.append('file', file)

  return requestReceipt(
    `${SERVICES.courses}/api/courses/${encodeURIComponent(courseId)}/assignments/${encodeURIComponent(assignmentId)}/submissions`,
    assignmentId,
    {
      method: 'POST',
      headers: { Authorization: `Bearer ${accessToken}` },
      body: formData,
    },
    { timeoutMs: UPLOAD_TIMEOUT_MS },
  )
}

export function getMySubmissionReceipt(courseId, assignmentId, accessToken) {
  return requestReceipt(
    `${SERVICES.courses}/api/courses/${encodeURIComponent(courseId)}/assignments/${encodeURIComponent(assignmentId)}/submissions/me`,
    assignmentId,
    {
      method: 'GET',
      headers: { Authorization: `Bearer ${accessToken}` },
    },
  )
}
