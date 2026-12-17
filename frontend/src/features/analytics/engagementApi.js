import { SERVICES } from '../../api.js'

async function responseBody(response) {
  try {
    return await response.json()
  } catch {
    return null
  }
}

export async function getCourseEngagement(courseId, { token = '', signal } = {}) {
  const headers = token ? { Authorization: `Bearer ${token}` } : {}
  const response = await fetch(
    `${SERVICES.analytics}/api/analytics/courses/${encodeURIComponent(courseId)}/engagement`,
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
