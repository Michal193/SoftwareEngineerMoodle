// AB#281: the user gets a clear Hebrew message and never a technical one.
import { afterEach, expect, it, vi } from 'vitest'
import { messageFor, NOT_CONFIRMED, requestJson, UNAVAILABLE } from './serviceErrors.js'

afterEach(() => vi.unstubAllGlobals())

const answer = response => vi.stubGlobal('fetch', vi.fn().mockResolvedValue(response))

it.each([400, 401, 403, 404, 409, 413, 422, 429, 500, 502, 503, 504])(
  'hides the technical details of status %s', async status => {
    answer(Response.json({ detail: `Traceback: Supabase HTTP ${status}` }, { status }))
    const error = await requestJson('/x').catch(e => e)
    expect(error.status).toBe(status)
    expect(error.message).toMatch(/[א-ת]/)
    expect(error.message).not.toMatch(/[A-Za-z0-9{}]/)
  })

it.each([400, 401, 403, 404, 409, 413, 422, 429])(
  'hides a detail of status %s that mixes Hebrew with technical text', async status => {
    answer(Response.json(
      { detail: 'שגיאה: duplicate key, SELECT * FROM course_topics (HTTP 409)' }, { status }))
    const error = await requestJson('/x').catch(e => e)
    expect(error.message).toMatch(/[א-ת]/)
    expect(error.message).not.toMatch(/[A-Za-z0-9*()]/)
  })

it('keeps a known Hebrew explanation of the server, but not for a server failure', () => {
  expect(messageFor(400, 'כבר קיים נושא בשם זה בקורס')).toBe('כבר קיים נושא בשם זה בקורס')
  expect(messageFor(503, 'שגיאה פנימית')).toBe(UNAVAILABLE)
})

it.each([['network failure', new TypeError('Failed to fetch')],
  ['timeout', new DOMException('Timed out', 'TimeoutError')]])(
  'explains a %s, and does not claim to know whether a write was saved', async (_name, failure) => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(failure))
    await expect(requestJson('/x')).rejects.toThrow(UNAVAILABLE)
    await expect(requestJson('/x', { method: 'POST' })).rejects.toThrow(NOT_CONFIRMED)
  })

it('does not confirm a write when the connection is lost in the middle of the answer', async () => {
  answer({ ok: true, status: 201, json: () => Promise.reject(new TypeError('network error')) })
  await expect(requestJson('/x', { method: 'POST' })).rejects.toThrow(NOT_CONFIRMED)
})

it('returns the data of a successful answer', async () => {
  answer(Response.json({ id: '1' }))
  await expect(requestJson('/x')).resolves.toEqual({ id: '1' })
})

it('stops waiting after the time limit', async () => {
  vi.stubGlobal('fetch', vi.fn((_url, { signal }) => new Promise((_resolve, reject) =>
    signal.addEventListener('abort', () => reject(new DOMException('Timed out', 'TimeoutError'))))))
  await expect(requestJson('/x', {}, { timeoutMs: 10 })).rejects.toThrow(UNAVAILABLE)
})
