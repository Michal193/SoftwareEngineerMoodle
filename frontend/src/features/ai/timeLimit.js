// AB#281: a signal for fetch that stops when the screen closes (`signal`) or after `ms`,
// so a service that hangs shows an error instead of loading forever.
// A time limit rejects with TimeoutError, and closing the screen with AbortError.
export function withTimeLimit(signal, ms) {
  const controller = new AbortController()
  for (const source of [signal, AbortSignal.timeout(ms)]) {
    if (source?.aborted) controller.abort(source.reason)
    source?.addEventListener('abort', () => controller.abort(source.reason), { once: true })
  }
  return controller.signal
}
