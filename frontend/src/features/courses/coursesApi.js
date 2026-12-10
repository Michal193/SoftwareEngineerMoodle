import { SERVICES } from '../../api'

async function request(path, options) {
  const url = `${SERVICES.courses}${path}`
  let response
  try {
    response = await fetch(url, options)
  } catch (error) {
    throw new Error(`לא ניתן להתחבר לשירות הקורסים: ${error.message}`)
  }

  const data = await response.json().catch(() => null)

  if (!response.ok) {
    const detail = data?.detail
    throw new Error(detail ? String(detail) : `בקשת השרת נכשלה (${response.status})`)
  }

  return data
}

async function requestArray(path, resourceName) {
  const data = await request(path)
  if (!Array.isArray(data)) {
    throw new Error(`שירות הקורסים החזיר תשובה לא תקינה עבור ${resourceName}`)
  }
  return data
}

export function getTopics(courseId) {
  return requestArray(
    `/api/courses/${encodeURIComponent(courseId)}/topics`,
    'נושאים',
  )
}

export function getMaterials(courseId) {
  return requestArray(
    `/api/courses/${encodeURIComponent(courseId)}/materials`,
    'חומרי לימוד',
  )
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
