import {
  downloadAssignmentGuidelines,
  getAssignment,
  getAssignments,
  publishAssignment,
} from './assignmentsApi.js'

function jsonResponse(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }
}

describe('assignment API', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('fetches course assignments with the student session token', async () => {
    const fetch = vi.fn().mockResolvedValue(jsonResponse(200, []))
    vi.stubGlobal('fetch', fetch)

    await expect(getAssignments('course 1', 'student-token')).resolves.toEqual([])

    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/courses/course%201/assignments'),
      { headers: { Authorization: 'Bearer student-token' } },
    )
  })

  it('fetches assignment details and guideline download from their endpoints', async () => {
    const fetch = vi.fn()
      .mockResolvedValueOnce(jsonResponse(200, { id: 'assignment-1' }))
      .mockResolvedValueOnce(jsonResponse(200, {
        download_url: 'https://example.test/signed',
        file_name: 'guidelines.pdf',
        expires_in: 300,
      }))
    vi.stubGlobal('fetch', fetch)

    await expect(getAssignment('course-1', 'assignment-1', 'token'))
      .resolves.toEqual({ id: 'assignment-1' })
    await expect(downloadAssignmentGuidelines('course-1', 'assignment-1', 'token'))
      .resolves.toMatchObject({ file_name: 'guidelines.pdf', expires_in: 300 })

    expect(fetch.mock.calls.map(([url]) => url)).toEqual([
      expect.stringContaining('/api/courses/course-1/assignments/assignment-1'),
      expect.stringContaining(
        '/api/courses/course-1/assignments/assignment-1/guidelines/download',
      ),
    ])
    expect(fetch.mock.calls[1][1].headers.Authorization).toBe('Bearer token')
  })

  it.each([
    [403, 'אין הרשאה לצפות במטלות הקורס. יש לוודא הרשמה לקורס.'],
    [404, 'המטלה או קובץ ההנחיות לא נמצאו.'],
    [503, 'בדיקת ההרשאות או שירות הקורסים אינם זמינים כרגע.'],
  ])('maps HTTP %s to a clear authorization or availability message', async (status, message) => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(status, { detail: 'upstream' })))

    await expect(downloadAssignmentGuidelines('course-1', 'assignment-1', 'token'))
      .rejects.toThrow(message)
  })

  it('rejects a malformed signed download response', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse(200, {
      download_url: '',
      file_name: 'guidelines.pdf',
      expires_in: 300,
    })))

    await expect(downloadAssignmentGuidelines('course-1', 'assignment-1', 'token'))
      .rejects.toThrow('שירות הקורסים החזיר קישור הורדה לא תקין.')
  })

  it('uses a prefixed local ID for the temporary publish fallback', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
      jsonResponse(503, { detail: 'Lecturer authentication is not configured' }),
    ))

    const result = await publishAssignment(
      'course-1',
      { title: 'מטלה', instructions: 'הנחיות', due_date: '2026-12-20T12:00:00Z' },
    )

    expect(result.assignment.id).toMatch(/^local-/)
  })
})
