import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import CourseAnalyticsDashboard from './CourseAnalyticsDashboard.jsx'
import EngagementMetricsWidget from './EngagementMetricsWidget.jsx'

const originalLocalStorageDescriptor = Object.getOwnPropertyDescriptor(window, 'localStorage')

function response(status, body) {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  }
}

function setLocalStorageGetter(getter) {
  Object.defineProperty(window, 'localStorage', {
    configurable: true,
    get: getter,
  })
}

function restoreLocalStorage() {
  if (originalLocalStorageDescriptor) {
    Object.defineProperty(window, 'localStorage', originalLocalStorageDescriptor)
  } else {
    delete window.localStorage
  }
}

describe('analytics reports integration edge cases', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    restoreLocalStorage()
    vi.unstubAllGlobals()
  })

  it('renders zero values, large metrics, and material-id fallback across both reports', async () => {
    globalThis.fetch
      .mockResolvedValueOnce(response(200, {
        course_id: 'course-1',
        average_grade: 0,
        median_grade: 1234567.89,
        submission_rate: 0,
      }))
      .mockResolvedValueOnce(response(200, {
        course_id: 'course-1',
        materials: [
          {
            material_id: 'material-without-title',
            unique_viewers: 0,
            total_views: 0,
          },
          {
            material_id: 'material-large',
            material_title: 'Large report',
            unique_viewers: 1234567,
            total_views: 987654321,
            average_dwell_seconds: 3600000,
          },
        ],
      }))

    render(<CourseAnalyticsDashboard courseId="course-1" token="lecturer-token" />)

    expect(await screen.findByText('Large report')).toBeInTheDocument()
    expect(screen.getByRole('article', { name: 'ממוצע ציונים' })).toHaveTextContent('0')
    expect(screen.getByRole('article', { name: 'אחוז הגשת מטלות' })).toHaveTextContent('0%')
    expect(screen.getByText('material-without-title')).toBeInTheDocument()
    expect(screen.getByText('987654321')).toBeInTheDocument()
    expect(screen.getByText('1234567')).toBeInTheDocument()
    expect(screen.getByText('60000 דקות')).toBeInTheDocument()
  })

  it('renders empty engagement data and unavailable optional course metrics', async () => {
    globalThis.fetch
      .mockResolvedValueOnce(response(200, {
        course_id: 'course-1',
        average_grade: null,
        median_grade: null,
        submission_rate: null,
      }))
      .mockResolvedValueOnce(response(200, { course_id: 'course-1', materials: [] }))

    render(<CourseAnalyticsDashboard courseId="course-1" token="lecturer-token" />)

    expect(await screen.findByText(/אין עדיין נתוני צפייה/)).toBeInTheDocument()
    expect(screen.getAllByText('לא זמין')).toHaveLength(3)
  })

  it('shows a dashboard 401 message and allows a retry after an initial 503', async () => {
    globalThis.fetch
      .mockResolvedValueOnce(response(401, { detail: 'Authentication required' }))
      .mockResolvedValueOnce(response(503, { detail: 'Authorization unavailable' }))
      .mockResolvedValueOnce(response(200, {
        course_id: 'course-1',
        average_grade: 80,
        median_grade: 81,
        submission_rate: 100,
      }))
      .mockResolvedValueOnce(response(200, { course_id: 'course-1', materials: [] }))

    const { unmount } = render(<CourseAnalyticsDashboard courseId="course-1" token="lecturer-token" />)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'אין הרשאה לצפות בנתוני הניתוח של קורס זה.',
    )
    unmount()

    render(<CourseAnalyticsDashboard courseId="course-1" token="lecturer-token" />)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'לא ניתן לאמת הרשאות לקורס כרגע. נסו שוב מאוחר יותר.',
    )

    fireEvent.click(screen.getByRole('button', { name: 'הצגת נתונים' }))
    expect(await screen.findByText('80')).toBeInTheDocument()
    await waitFor(() => {
      expect(globalThis.fetch).toHaveBeenCalledTimes(4)
    })
  })

  it.each([
    ['missing', () => undefined],
    ['inaccessible', () => {
      throw new Error('Storage access denied')
    }],
    ['unreadable', () => ({
      getItem() {
        throw new Error('Storage read denied')
      },
    })],
  ])('loads the dashboard without crashing when localStorage is %s', async (_label, getter) => {
    setLocalStorageGetter(getter)
    globalThis.fetch
      .mockResolvedValueOnce(response(200, {
        course_id: 'course-1',
        average_grade: 70,
        median_grade: 70,
        submission_rate: 0,
      }))
      .mockResolvedValueOnce(response(200, { course_id: 'course-1', materials: [] }))

    render(<CourseAnalyticsDashboard courseId="course-1" />)

    expect(await screen.findByText(/אין עדיין נתוני צפייה/)).toBeInTheDocument()
    expect(globalThis.fetch).toHaveBeenNthCalledWith(
      1,
      expect.stringContaining('/api/analytics/courses/course-1/analytics'),
      expect.objectContaining({ headers: {} }),
    )
  })

  it.each([
    ['missing', () => undefined],
    ['inaccessible', () => {
      throw new Error('Storage access denied')
    }],
    ['unreadable', () => ({
      getItem() {
        throw new Error('Storage read denied')
      },
    })],
  ])('loads engagement without crashing when localStorage is %s', async (_label, getter) => {
    setLocalStorageGetter(getter)
    globalThis.fetch.mockResolvedValueOnce(response(200, {
      course_id: 'course-1',
      materials: [],
    }))

    render(<EngagementMetricsWidget courseId="course-1" />)

    expect(await screen.findByText(/אין עדיין נתוני צפייה/)).toBeInTheDocument()
    expect(globalThis.fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/analytics/courses/course-1/engagement'),
      expect.objectContaining({ headers: {} }),
    )
  })

  it.each([
    [401, 'אין הרשאה לצפות בנתוני המעורבות של קורס זה.'],
    [503, 'לא ניתן לאמת הרשאות לקורס כרגע. נסו שוב מאוחר יותר.'],
  ])('shows the engagement report error for HTTP %s', async (status, message) => {
    globalThis.fetch.mockResolvedValueOnce(response(status, { detail: 'Request failed' }))

    render(<EngagementMetricsWidget courseId="course-1" token="lecturer-token" />)

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
  })
})
