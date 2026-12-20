import { useEffect, useMemo, useState } from 'react'
import { SERVICES } from '../../api.js'

export function useCourseLibrary(enabled, session, courseId, onSessionExpired) {
  const [catalog, setCatalog] = useState(null)
  const [selection, setSelection] = useState(null)
  const [retry, setRetry] = useState(0)
  // A return to the same course still starts a new verification.
  const catalogRequest = useMemo(
    () => enabled && session?.access_token ? { token: session.access_token, onSessionExpired, retry } : null,
    [enabled, session, onSessionExpired, retry]
  )
  const materialsRequest = useMemo(
    () => catalogRequest && courseId ? { catalogRequest, courseId } : null,
    [catalogRequest, courseId]
  )

  useEffect(() => {
    if (!catalogRequest) return
    const controller = new AbortController()
    load('/courses', catalogRequest.token, controller,
      result => setCatalog({ request: catalogRequest, result }), catalogRequest.onSessionExpired)
    return () => controller.abort()
  }, [catalogRequest])

  useEffect(() => {
    if (!materialsRequest) return
    const controller = new AbortController()
    const { catalogRequest, courseId } = materialsRequest
    load(`/courses/${encodeURIComponent(courseId)}/materials`, catalogRequest.token, controller,
      result => setSelection({ request: materialsRequest, result }), catalogRequest.onSessionExpired)
    return () => controller.abort()
  }, [materialsRequest])

  const currentCatalog = catalog?.request === catalogRequest ? catalog.result : null
  const selected = selection?.request === materialsRequest ? selection.result : null
  return {
    courses: currentCatalog?.rows ?? [],
    materials: selected?.rows ?? [],
    loading: enabled && (!currentCatalog || (!!courseId && !selected)),
    error: enabled && (currentCatalog?.error || selected?.error),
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
      cache: 'no-store',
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
