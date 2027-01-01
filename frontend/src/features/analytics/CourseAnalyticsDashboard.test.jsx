import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import CourseAnalyticsDashboard from './CourseAnalyticsDashboard.jsx'

class ResizeObserverMock {
  constructor(callback) {
    this.callback = callback
  }

  observe(target) {
    Object.defineProperties(target, {
      clientWidth: { configurable: true, value: 640 },
      clientHeight: { configurable: true, value: 280 },
    })
    queueMicrotask(() => {
      this.callback([
        {
          target,
          contentRect: { width: 640, height: 280 },
        },
      ])
    })
  }

  unobserve() {}

  disconnect() {}
}

vi.mock('./EngagementMetricsWidget.jsx', () => ({
  default: ({ courseId }) => <div data-testid="engagement-widget">{courseId}</div>,
}))

describe('CourseAnalyticsDashboard', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
    vi.stubGlobal('ResizeObserver', ResizeObserverMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('renders the course KPI values and engagement widget', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        course_id: 'course-1',
        average_grade: 82.5,
        median_grade: 85,
        submission_rate: 75.25,
      }),
    })

    render(<CourseAnalyticsDashboard courseId="course-1" token="lecturer-token" />)

    expect(await screen.findByText('82.5')).toBeInTheDocument()
    expect(screen.getByText('85')).toBeInTheDocument()
    expect(screen.getByText('75.25%')).toBeInTheDocument()
    expect(await screen.findByRole('img', { name: /average grade: 82.5; median grade: 85/i }))
      .toBeInTheDocument()
    expect(screen.getByTestId('engagement-widget')).toHaveTextContent('course-1')
    expect(globalThis.fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/analytics/courses/course-1/analytics'),
      expect.objectContaining({
        headers: { Authorization: 'Bearer lecturer-token' },
        signal: expect.any(AbortSignal),
      }),
    )
  })

  it('loads analytics after selecting a course', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({
          course_id: 'CS202',
          average_grade: 70,
          median_grade: 72,
          submission_rate: 90,
        }),
      })

    render(<CourseAnalyticsDashboard token="lecturer-token" />)

    expect(screen.getByText(/בחרו מזהה קורס/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('מזהה קורס'), {
      target: { value: '  CS202  ' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'הצגת נתונים' }))

    expect(await screen.findByText('70')).toBeInTheDocument()
    expect(globalThis.fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/analytics/courses/CS202/analytics'),
      expect.any(Object),
    )
  })

  it('shows unavailable labels for null metrics', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => ({
        course_id: 'course-1',
        average_grade: null,
        median_grade: null,
        submission_rate: null,
      }),
    })

    render(<CourseAnalyticsDashboard courseId="course-1" />)

    expect(await screen.findAllByText('לא זמין')).toHaveLength(3)
    expect(await screen.findByText('No grade distribution data available yet.'))
      .toBeInTheDocument()
  })

  it('shows a loading state while the request is pending', async () => {
    let resolveRequest
    globalThis.fetch.mockReturnValueOnce(
      new Promise((resolve) => {
        resolveRequest = resolve
      }),
    )

    render(<CourseAnalyticsDashboard courseId="course-1" />)

    expect(screen.getByRole('status')).toHaveTextContent('טוען נתוני קורס')
    resolveRequest({
      ok: true,
      json: async () => ({
        course_id: 'course-1',
        average_grade: 80,
        median_grade: 81,
        submission_rate: 75,
      }),
    })
    await waitFor(() => expect(screen.getByText('80')).toBeInTheDocument())
  })

  it.each([
    [403, 'אין הרשאה לצפות בנתוני הניתוח של קורס זה.'],
    [503, 'לא ניתן לאמת הרשאות לקורס כרגע. נסו שוב מאוחר יותר.'],
  ])('shows a Hebrew message for HTTP %s', async (statusCode, expectedMessage) => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: false,
      status: statusCode,
      json: async () => ({ detail: 'Course authorization failed' }),
    })

    render(<CourseAnalyticsDashboard courseId="course-1" />)

    expect(await screen.findByRole('alert')).toHaveTextContent(expectedMessage)
  })
})
