import { getMySubmissionReceipt, submitAssignment, SubmissionApiError } from './submitAssignmentApi.js'

const receipt = {
  submission_id: 'submission-1',
  course_id: 'course-1',
  assignment_id: 'assignment-1',
  file_name: 'homework.pdf',
  file_size_bytes: 8,
  content_type: 'application/pdf',
  submitted_at: '2026-12-20T12:00:00Z',
  status: 'submitted',
}

describe('submissionsApi', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('submits multipart form data with a bearer token', async () => {
    fetch.mockResolvedValue({
      ok: true,
      json: async () => receipt,
    })
    const file = new File(['pdf data'], 'homework.pdf', { type: 'application/pdf' })

    await expect(submitAssignment('course 1', 'assignment-1', file, 'student-token'))
      .resolves.toEqual(receipt)

    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/courses/course%201/assignments/assignment-1/submissions'),
      expect.objectContaining({
        method: 'POST',
        headers: { Authorization: 'Bearer student-token' },
        body: expect.any(FormData),
      }),
    )
    expect(fetch.mock.calls[0][1].body.get('file')).toBe(file)
    expect(fetch.mock.calls[0][1].headers).not.toHaveProperty('Content-Type')
  })

  it('fetches the current student receipt with the bearer token', async () => {
    fetch.mockResolvedValue({
      ok: true,
      json: async () => receipt,
    })

    await expect(getMySubmissionReceipt('course-1', 'assignment-1', 'student-token'))
      .resolves.toEqual(receipt)

    expect(fetch).toHaveBeenCalledWith(
      expect.stringContaining('/submissions/me'),
      expect.objectContaining({
        method: 'GET',
        headers: { Authorization: 'Bearer student-token' },
      }),
    )
  })

  it('keeps the HTTP status, but not the technical text, when the server rejects a request', async () => {
    fetch.mockResolvedValue({
      ok: false,
      status: 413,
      json: async () => ({ detail: 'Too large' }),
    })

    await expect(getMySubmissionReceipt('course-1', 'assignment-1', 'student-token'))
      .rejects.toMatchObject({
        name: 'SubmissionApiError',
        status: 413,
        message: 'הקובץ גדול מדי.',
      })
    expect(SubmissionApiError).toBeDefined()
  })
})
