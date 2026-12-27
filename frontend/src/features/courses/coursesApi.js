import { SERVICES } from '../../api.js'
import { NOT_CONFIRMED, requestJson, ServiceError, UNAVAILABLE } from './serviceErrors.js'

// Known English answers of backend-courses to a bad file, translated for the lecturer.
const UPLOAD_ERRORS = {
  'This file type is not allowed': 'סוג הקובץ אינו נתמך.',
  'The file extension does not match its content type': 'סיומת הקובץ אינה תואמת לתוכן שלו.',
  'The file exceeds the 25 MiB limit': 'הקובץ גדול מהמותר (25MB).',
  'The uploaded file is empty': 'הקובץ ריק.',
  'The selected topic was not found in this course': 'הנושא שנבחר לא נמצא בקורס.',
}
const UPLOAD_TIMEOUT_MS = 120000 // up to 25MB, also on a slow connection

const request = (path, options, settings) =>
  requestJson(`${SERVICES.courses}${path}`, options, settings)

// The signed-in user's token. The server decides what she may see or change.
export const auth = accessToken => (accessToken ? { Authorization: `Bearer ${accessToken}` } : {})

export async function requestArray(path, accessToken) {
  const data = await request(path, { headers: auth(accessToken) })
  if (!Array.isArray(data)) {
    throw new ServiceError(UNAVAILABLE)
  }
  return data
}

// The user's courses: [{ id, title, role }], where role is her role in that course.
export function getMyCourses(accessToken) {
  return requestArray('/api/courses/mine', accessToken)
}

export function getTopics(courseId, accessToken) {
  return requestArray(`/api/courses/${encodeURIComponent(courseId)}/topics`, accessToken)
}

export function getMaterials(courseId, accessToken) {
  return requestArray(`/api/courses/${encodeURIComponent(courseId)}/materials`, accessToken)
}

export const getCourseTopics = getTopics
export const getCourseMaterials = getMaterials

export function uploadMaterial(courseId, { title, topicId, file, accessToken }) {
  const formData = new FormData()
  formData.append('title', title)
  if (topicId) {
    formData.append('topic_id', topicId)
  }
  formData.append('file', file)

  return request(
    `/api/courses/${encodeURIComponent(courseId)}/materials`,
    {
      method: 'POST',
      body: formData,
      headers: auth(accessToken),
    },
    { timeoutMs: UPLOAD_TIMEOUT_MS },
  ).catch(error => {
    if (UPLOAD_ERRORS[error.detail]) error.message = UPLOAD_ERRORS[error.detail]
    throw error
  }).then((material) => {
    if (
      !material ||
      typeof material !== 'object' ||
      Array.isArray(material) ||
      typeof material.id !== 'string' ||
      typeof material.title !== 'string'
    ) {
      throw new ServiceError(NOT_CONFIRMED)
    }
    return material
  })
}

export function createTopic(courseId, title, accessToken) {
  return request(`/api/courses/${encodeURIComponent(courseId)}/topics`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...auth(accessToken) },
    body: JSON.stringify({ title }),
  }).then(topic => {
    // Saved only if the server returned the new topic.
    if (typeof topic?.id !== 'string' || typeof topic.title !== 'string') {
      throw new ServiceError(NOT_CONFIRMED)
    }
    return topic
  })
}

export function assignMaterialTopic(materialId, topicId, accessToken) {
  return request(`/api/courses/materials/${encodeURIComponent(materialId)}/topic`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', ...auth(accessToken) },
    body: JSON.stringify({ topic_id: topicId }),
  }).then(material => {
    // Saved only if the server returned this material with the chosen topic.
    if (material?.id !== materialId || material.topic_id !== topicId) {
      throw new ServiceError(NOT_CONFIRMED)
    }
    return material
  })
}
