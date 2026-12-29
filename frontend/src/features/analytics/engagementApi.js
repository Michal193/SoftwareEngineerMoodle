import { SERVICES } from '../../api.js'

async function responseBody(response) {
  try {
    return await response.json()
  } catch {
    return null
  }
}

function dateBound(value, endOfDay = false) {
  if (!value) return ''
  const time = endOfDay ? '23:59:59.999' : '00:00:00.000'
  return new Date(`${value}T${time}Z`).toISOString()
}

export async function getCourseEngagement(
  courseId,
  { token = '', signal, filters = {} } = {},
) {
  const headers = token ? { Authorization: `Bearer ${token}` } : {}
  const query = new URLSearchParams()
  if (filters.dateFrom) query.set('date_from', dateBound(filters.dateFrom))
  if (filters.dateTo) query.set('date_to', dateBound(filters.dateTo, true))
  if (filters.materialType) query.set('material_type', filters.materialType.trim())
  if (filters.studentId) query.set('student_id', filters.studentId.trim())
  query.set('sort_by', filters.sortBy || 'material')
  query.set('sort_order', filters.sortOrder || 'asc')

  const response = await fetch(
    `${SERVICES.analytics}/api/analytics/courses/${encodeURIComponent(courseId)}/engagement?${query}`,
    { headers, signal },
  )
  const body = await responseBody(response)

  if (!response.ok) {
    const error = new Error(
      typeof body?.detail === 'string' ? body.detail : 'Failed to load course engagement.',
    )
    error.status = response.status
    throw error
  }

  if (!body || typeof body !== 'object' || Array.isArray(body) || !Array.isArray(body.materials)) {
    throw new Error('The server returned an invalid course engagement response.')
  }

  return body
}
