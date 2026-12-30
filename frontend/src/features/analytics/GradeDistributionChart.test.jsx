import { render, screen } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import GradeDistributionChart from './GradeDistributionChart.jsx'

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

describe('GradeDistributionChart', () => {
  beforeEach(() => {
    vi.stubGlobal('ResizeObserver', ResizeObserverMock)
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('charts grade statistics returned by the course analytics API', async () => {
    render(
      <GradeDistributionChart
        analytics={{
          course_id: 'course-1',
          average_grade: 82.5,
          median_grade: 85,
          submission_rate: 75,
          graded_count: 4,
          assignments_count: 2,
          submitted_count: null,
          enrolled_count: null,
        }}
      />,
    )

    expect(screen.getByRole('img', { name: /average grade: 82.5; median grade: 85/i }))
      .toBeInTheDocument()
    expect(screen.getByText(/Average grade: 82.5; Median grade: 85/)).toBeInTheDocument()
    expect(await screen.findByText('Statistic')).toBeInTheDocument()
    expect(await screen.findByText('Grade')).toBeInTheDocument()
  })

  it('shows an empty state when the API has no grade statistics', () => {
    render(
      <GradeDistributionChart
        analytics={{
          course_id: 'course-1',
          average_grade: null,
          median_grade: null,
          submission_rate: null,
          graded_count: 0,
          assignments_count: 0,
          submitted_count: null,
          enrolled_count: null,
        }}
      />,
    )

    expect(screen.getByText('No grade distribution data available yet.')).toBeInTheDocument()
    expect(screen.queryByRole('img')).not.toBeInTheDocument()
  })

  it('renders only the available finite grade statistic', async () => {
    render(<GradeDistributionChart analytics={{ average_grade: 90, median_grade: null }} />)

    expect(screen.getByRole('img', { name: /average grade: 90/i })).toBeInTheDocument()
    expect(await screen.findByText('Statistic')).toBeInTheDocument()
    expect(screen.queryByText(/Median grade/)).not.toBeInTheDocument()
  })
})
