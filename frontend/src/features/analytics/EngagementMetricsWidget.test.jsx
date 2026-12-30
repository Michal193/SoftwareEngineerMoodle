import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import EngagementMetricsWidget from './EngagementMetricsWidget.jsx'
import { getCourseEngagement } from './engagementApi.js'

describe('EngagementMetricsWidget', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('fetches course metrics with auth and displays material engagement in Hebrew', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        course_id: 'course 1',
        materials: [
          {
            material_id: 'material-1',
            material_title: 'מצגת מבוא',
            unique_viewers: 8,
            total_views: 12,
            average_dwell_seconds: 125,
          },
        ],
      }),
    })

    render(<EngagementMetricsWidget courseId="course 1" token="lecturer-token" />)

    expect(await screen.findByText('מצגת מבוא')).toBeInTheDocument()
    expect(screen.getByText('8')).toBeInTheDocument()
    expect(screen.getByText('12')).toBeInTheDocument()
    expect(screen.getByText('2 דקות ו-5 שניות')).toBeInTheDocument()
    expect(globalThis.fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/analytics/courses/course%201/engagement'),
      expect.objectContaining({
        headers: { Authorization: 'Bearer lecturer-token' },
      }),
    )
  })

  it('shows a loading state while the request is pending', async () => {
    let resolveRequest
    globalThis.fetch.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveRequest = resolve
      }),
    )

    render(<EngagementMetricsWidget courseId="course-1" />)

    expect(screen.getByRole('status')).toHaveTextContent('טוען נתוני מעורבות')
    resolveRequest({
      ok: true,
      json: async () => ({ course_id: 'course-1', materials: [] }),
    })
    await waitFor(() => expect(screen.getByText(/אין עדיין נתוני צפייה/)).toBeInTheDocument())
  })

  it('shows an empty state when the course has no material activity', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ course_id: 'course-1', materials: [] }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ course_id: 'course-1', materials: [] }),
      })

    render(<EngagementMetricsWidget courseId="course-1" />)

    expect(await screen.findByText(/אין עדיין נתוני צפייה/)).toBeInTheDocument()
  })

  it('shows a Hebrew authorization message for forbidden access', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: false,
      status: 403,
      json: async () => ({ detail: 'Lecturer is not authorized for this course' }),
    })

    render(<EngagementMetricsWidget courseId="course-1" />)

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'אין הרשאה לצפות בנתוני המעורבות של קורס זה.',
    )
  })

  it('renders accessible date, material, student, and sort controls', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ course_id: 'course-1', materials: [] }),
    })

    render(<EngagementMetricsWidget courseId="course-1" token="lecturer-token" />)

    expect(await screen.findByText(/אין עדיין נתוני צפייה/)).toBeInTheDocument()
    expect(screen.getByLabelText('מתאריך')).toHaveAttribute('type', 'date')
    expect(screen.getByLabelText('עד תאריך')).toHaveAttribute('type', 'date')
    expect(screen.getByLabelText('סוג חומר')).toBeInTheDocument()
    expect(screen.getByLabelText('מזהה תלמיד')).toBeInTheDocument()
    expect(screen.getByLabelText('מיון לפי')).toBeInTheDocument()
    expect(screen.getByLabelText('כיוון מיון')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'החלת מסננים' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'ניקוי מסננים' })).toBeInTheDocument()
  })

  it('sends date, type, student, and sorting filters to the engagement API', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ course_id: 'course-1', materials: [] }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          course_id: 'course-1',
          materials: [
            {
              material_id: 'material-1',
              material_title: 'Lecture notes',
              material_type: 'application/pdf',
              last_activity_at: '2026-12-05T10:00:00Z',
              unique_viewers: 1,
              total_views: 2,
              average_dwell_seconds: 45,
            },
          ],
        }),
      })

    render(<EngagementMetricsWidget courseId="course-1" token="lecturer-token" />)
    await screen.findByText(/אין עדיין נתוני צפייה/)
    fireEvent.change(screen.getByLabelText('מתאריך'), {
      target: { value: '2026-12-01' },
    })
    fireEvent.change(screen.getByLabelText('עד תאריך'), {
      target: { value: '2026-12-07' },
    })
    fireEvent.change(screen.getByLabelText('סוג חומר'), {
      target: { value: ' application/pdf ' },
    })
    fireEvent.change(screen.getByLabelText('מזהה תלמיד'), {
      target: { value: ' student-1 ' },
    })
    fireEvent.change(screen.getByLabelText('מיון לפי'), {
      target: { value: 'total_views' },
    })
    fireEvent.change(screen.getByLabelText('כיוון מיון'), {
      target: { value: 'desc' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'החלת מסננים' }))

    expect(await screen.findByText('Lecture notes')).toBeInTheDocument()
    const requestUrl = new URL(globalThis.fetch.mock.calls[1][0])
    expect(requestUrl.searchParams.get('date_from')).toBe('2026-12-01T00:00:00.000Z')
    expect(requestUrl.searchParams.get('date_to')).toBe('2026-12-07T23:59:59.999Z')
    expect(requestUrl.searchParams.get('material_type')).toBe('application/pdf')
    expect(requestUrl.searchParams.get('student_id')).toBe('student-1')
    expect(requestUrl.searchParams.get('sort_by')).toBe('total_views')
    expect(requestUrl.searchParams.get('sort_order')).toBe('desc')
    expect(screen.getByText('application/pdf')).toBeInTheDocument()
  })

  it('clears filter values and reloads the unfiltered report', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ course_id: 'course-1', materials: [] }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ course_id: 'course-1', materials: [] }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ course_id: 'course-1', materials: [] }),
      })

    render(<EngagementMetricsWidget courseId="course-1" />)
    await screen.findByText(/אין עדיין נתוני צפייה/)
    fireEvent.change(screen.getByLabelText('סוג חומר'), {
      target: { value: 'application/pdf' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'החלת מסננים' }))
    await screen.findByText(/לא נמצאו נתונים התואמים למסננים/)

    fireEvent.click(screen.getByRole('button', { name: 'ניקוי מסננים' }))

    expect(await screen.findByText(/אין עדיין נתוני צפייה/)).toBeInTheDocument()
    expect(screen.getByLabelText('סוג חומר')).toHaveValue('')
    const resetUrl = new URL(globalThis.fetch.mock.calls[2][0])
    expect(resetUrl.searchParams.has('material_type')).toBe(false)
    expect(resetUrl.searchParams.get('sort_by')).toBe('material')
    expect(resetUrl.searchParams.get('sort_order')).toBe('asc')
  })

  it('shows a distinct empty state when active filters return no materials', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          course_id: 'course-1',
          materials: [
            {
              material_id: 'material-1',
              material_title: 'Existing material',
              unique_viewers: 1,
              total_views: 1,
              average_dwell_seconds: 20,
            },
          ],
        }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ course_id: 'course-1', materials: [] }),
      })

    render(<EngagementMetricsWidget courseId="course-1" />)
    await screen.findByText('Existing material')
    fireEvent.change(screen.getByLabelText('מזהה תלמיד'), {
      target: { value: 'student-with-no-activity' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'החלת מסננים' }))

    expect(await screen.findByText(/לא נמצאו נתונים התואמים למסננים/))
      .toBeInTheDocument()
    expect(screen.queryByText('Existing material')).not.toBeInTheDocument()
  })

  it('omits whitespace-only material and student filters and treats them as inactive', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ course_id: 'course-1', materials: [] }),
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ course_id: 'course-1', materials: [] }),
      })

    render(<EngagementMetricsWidget courseId="course-1" />)
    expect(await screen.findByText(/אין עדיין נתוני צפייה/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('סוג חומר'), {
      target: { value: '   ' },
    })
    fireEvent.change(screen.getByLabelText('מזהה תלמיד'), {
      target: { value: '  ' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'החלת מסננים' }))

    expect(await screen.findByText(/אין עדיין נתוני צפייה/)).toBeInTheDocument()
    expect(screen.queryByText(/לא נמצאו נתונים התואמים למסננים/)).not.toBeInTheDocument()
    const requestUrl = new URL(globalThis.fetch.mock.calls[1][0])
    expect(requestUrl.searchParams.has('material_type')).toBe(false)
    expect(requestUrl.searchParams.has('student_id')).toBe(false)
  })

  it('omits invalid date filter values instead of throwing a RangeError', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({ course_id: 'course-1', materials: [] }),
    })

    await expect(
      getCourseEngagement('course-1', {
        filters: {
          dateFrom: 'not-a-date',
          dateTo: '2026-99-42',
        },
      }),
    ).resolves.toEqual({ course_id: 'course-1', materials: [] })

    const requestUrl = new URL(globalThis.fetch.mock.calls[0][0])
    expect(requestUrl.searchParams.has('date_from')).toBe(false)
    expect(requestUrl.searchParams.has('date_to')).toBe(false)
  })

  it('shows a clear filter validation message for HTTP 422', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: false,
      status: 422,
      json: async () => ({ detail: 'Invalid date range' }),
    })

    render(<EngagementMetricsWidget courseId="course-1" />)

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'המסננים או טווח התאריכים אינם תקינים. בדקו את הערכים ונסו שוב.',
    )
  })
})
