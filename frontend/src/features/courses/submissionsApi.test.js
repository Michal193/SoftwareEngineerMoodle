import { afterEach, describe, expect, it, vi } from 'vitest'
import { fetchAssignmentSubmissions } from './submissionsApi.js'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('fetchAssignmentSubmissions', () => {
  it('encodes identifiers and sends a bearer token when provided', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => [],
    })
    vi.stubGlobal('fetch', fetchMock)

    await expect(fetchAssignmentSubmissions({
      courseId: 'course/1',
      assignmentId: 'assignment 2',
      accessToken: 'token-value',
    })).resolves.toEqual([])

    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringContaining('/api/courses/course%2F1/assignments/assignment%202/submissions'),
      expect.objectContaining({
        method: 'GET',
        headers: {
          Accept: 'application/json',
          Authorization: 'Bearer token-value',
        },
      }),
    )
  })

  it('omits Authorization when no access token is provided', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => [],
    })
    vi.stubGlobal('fetch', fetchMock)

    await fetchAssignmentSubmissions({ courseId: 'course-1', assignmentId: 'assignment-1' })

    expect(fetchMock.mock.calls[0][1].headers).toEqual({ Accept: 'application/json' })
  })

  it.each([
    [401, 'נדרשת התחברות'],
    [403, 'אין לך הרשאה'],
    [422, 'פרטי הקורס או המטלה אינם תקינים'],
    [502, 'אירעה שגיאה בקבלת נתוני ההגשות'],
    [503, 'שירות ההרשאות או ההגשות אינו זמין'],
  ])('maps HTTP %s to a Hebrew error', async (status, message) => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status,
      json: async () => ({ detail: 'invalid input' }),
    }))

    await expect(fetchAssignmentSubmissions({
      courseId: 'course-1',
      assignmentId: 'assignment-1',
    })).rejects.toThrow(message)
  })

  it('includes backend validation details for HTTP 422', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 422,
      json: async () => ({ detail: [{ msg: 'field required' }] }),
    }))

    await expect(fetchAssignmentSubmissions({
      courseId: '',
      assignmentId: 'assignment-1',
    })).rejects.toThrow('field required')
  })

  it('rejects malformed success payloads', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: async () => [{ id: 'submission-1' }],
    }))

    await expect(fetchAssignmentSubmissions({
      courseId: 'course-1',
      assignmentId: 'assignment-1',
    })).rejects.toThrow('התקבלה תשובה לא תקינה')
  })
})
