import { useEffect, useState } from 'react'
import { SERVICES } from '../../api.js'

export function useCourseLibrary(enabled, session, courseId, onSessionExpired) {
  const [catalog, setCatalog] = useState(null)
  const [selection, setSelection] = useState(null)
  const [retry, setRetry] = useState(0)
  const token = session?.access_token

  useEffect(() => {
    if (!enabled || !token) return
    const controller = new AbortController()
    load('/courses', token, controller, setCatalog, onSessionExpired)
    return () => controller.abort()
  }, [enabled, token, onSessionExpired, retry])

  useEffect(() => {
    if (!enabled || !token || !courseId) return
    const controller = new AbortController()
    load(`/courses/${encodeURIComponent(courseId)}/materials`, token, controller,
      result => setSelection({ courseId, result }), onSessionExpired)
    return () => controller.abort()
  }, [enabled, token, courseId, onSessionExpired, retry])

  const selected = selection?.courseId === courseId ? selection.result : null
  return {
    courses: catalog?.rows ?? [],
    materials: selected?.rows ?? [],
    loading: enabled && (!catalog || (!!courseId && !selected)),
    error: enabled && (catalog?.error || selected?.error),
    reload() {
      setCatalog(null)
      setSelection(null)
      setRetry(value => value + 1)
    },
  }
}

async function load(path, token, controller, complete, onSessionExpired) {
  try {
    const response = await fetch(`${SERVICES.courses}/api/courses/student${path}`, {
      headers: { Authorization: `Bearer ${token}` },
      signal: controller.signal,
    })
    if (controller.signal.aborted) return
    if (response.status === 401 && onSessionExpired) return onSessionExpired()
    if (!response.ok) throw new Error('Course library unavailable')
    const rows = await response.json()
    if (!Array.isArray(rows)) throw new Error('Invalid course library response')
    if (!controller.signal.aborted) complete({ rows })
  } catch {
    if (!controller.signal.aborted) complete({ error: true })
  }
}
