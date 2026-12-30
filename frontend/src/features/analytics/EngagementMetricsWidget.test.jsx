import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import EngagementMetricsWidget from './EngagementMetricsWidget.jsx'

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
    globalThis.fetch.mockResolvedValueOnce({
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
})
