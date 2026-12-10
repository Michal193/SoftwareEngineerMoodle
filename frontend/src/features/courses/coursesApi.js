import { SERVICES } from '../../api.js'

async function request(path, options) {
  let response
  try {
    response = await fetch(`${SERVICES.courses}${path}`, options)
  } catch (error) {
    throw new Error(`לא ניתן להתחבר לשירות הקורסים: ${error.message}`)
  }

  const data = await response.json().catch(() => null)
  if (!response.ok) {
    const detail = data?.detail
    throw new Error(
      detail ? String(detail) : `בקשת השרת נכשלה (${response.status})`,
    )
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

export function getCourseTopics(courseId) {
  return requestArray(
    `/api/courses/${encodeURIComponent(courseId)}/topics`,
    'נושאים',
  )
}

export function getCourseMaterials(courseId) {
  return requestArray(
    `/api/courses/${encodeURIComponent(courseId)}/materials`,
    'חומרי לימוד',
  )
}

export function uploadMaterial(courseId, { title, topicId, file }) {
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
    },
  ).then((material) => {
    if (
      !material ||
      typeof material !== 'object' ||
      Array.isArray(material) ||
      typeof material.id !== 'string' ||
      typeof material.title !== 'string'
    ) {
      throw new Error('שירות הקורסים החזיר תשובת העלאה לא תקינה')
    }
    return material
  })
}
