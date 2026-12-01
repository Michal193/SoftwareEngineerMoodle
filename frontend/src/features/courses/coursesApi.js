import { SERVICES } from '../../api'

async function request(path, options) {
  const response = await fetch(`${SERVICES.courses}${path}`, options)
  const data = await response.json().catch(() => null)

  if (!response.ok) {
    const detail = data?.detail
    throw new Error(detail ? String(detail) : `בקשת השרת נכשלה (${response.status})`)
  }

  return data
}

export function getTopics(courseId) {
  return request(`/api/courses/${encodeURIComponent(courseId)}/topics`)
}

export function getMaterials(courseId) {
  return request(`/api/courses/${encodeURIComponent(courseId)}/materials`)
}

export function createTopic(courseId, title) {
  return request(`/api/courses/${encodeURIComponent(courseId)}/topics`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  })
}

export function assignMaterialTopic(materialId, topicId) {
  return request(`/api/courses/materials/${encodeURIComponent(materialId)}/topic`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ topic_id: topicId }),
  })
}
