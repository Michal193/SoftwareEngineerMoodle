import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import AtRiskAlertsPanel from './AtRiskAlertsPanel.jsx'

const ALERTS = [
  {
    student_id: 'student-low',
    student_name: 'Leah Green',
    course_id: 'course-a',
    course_label: 'Biology 101',
    risk_level: 'low',
    reasons: [{ code: 'LOW_ENGAGEMENT', description: 'Low engagement score' }],
    updated_at: '2026-04-01T10:00:00Z',
  },
  {
    student_id: 'student-high',
    student_name: 'Avi Cohen',
    course_id: 'course-b',
    course_label: 'Computer Science',
    risk_level: 'high',
    reasons: [
      { code: 'LOW_GRADE_AVERAGE', description: 'Average grade is below threshold' },
      'Several consecutive missed assignments',
    ],
    updated_at: '2026-04-01T08:00:00Z',
  },
  {
    student_id: 'student-medium',
    student_name: 'Noa Levi',
    course_id: 'course-a',
    course_label: 'Biology 101',
    risk_level: 'medium',
    reasons: [{ code: 'EXCESSIVE_ABSENCES', description: 'Attendance needs follow-up' }],
    updated_at: '2026-04-01T09:00:00Z',
  },
]

function renderedStudentIds() {
  return screen.getAllByRole('article').map((card) =>
    card.getAttribute('aria-label').replace('Risk alert for ', ''),
  )
}

describe('AtRiskAlertsPanel', () => {
  it('renders student, course, reasons, timestamp, and severity badges', () => {
    render(<AtRiskAlertsPanel alerts={ALERTS} />)

    expect(screen.getByRole('heading', { name: 'Students needing intervention' })).toBeInTheDocument()
    expect(screen.getByLabelText('High risk')).toBeInTheDocument()
    expect(screen.getByLabelText('Medium risk')).toBeInTheDocument()
    expect(screen.getByLabelText('Low risk')).toBeInTheDocument()
    expect(screen.getByText('Avi Cohen')).toBeInTheDocument()
    expect(screen.getByText('student-high')).toBeInTheDocument()
    expect(screen.getByText('Computer Science')).toBeInTheDocument()
    expect(screen.getByText('Average grade is below threshold')).toBeInTheDocument()
    expect(screen.getByText('Several consecutive missed assignments')).toBeInTheDocument()
    expect(screen.getAllByText(/^Updated/)[0]).toHaveAttribute(
      'datetime',
      '2026-04-01T08:00:00.000Z',
    )
  })

  it('sorts alerts by severity first by default', () => {
    render(<AtRiskAlertsPanel alerts={ALERTS} />)

    expect(renderedStudentIds()).toEqual([
      'student-high',
      'student-medium',
      'student-low',
    ])
  })

  it('filters cards by severity', () => {
    render(<AtRiskAlertsPanel alerts={ALERTS} />)

    fireEvent.change(screen.getByLabelText('Filter by risk level'), {
      target: { value: 'medium' },
    })

    expect(renderedStudentIds()).toEqual(['student-medium'])
    expect(screen.getByText('1 alert')).toBeInTheDocument()
  })

  it('sorts by most recently updated and puts missing timestamps last', () => {
    const alerts = [
      { ...ALERTS[0], updated_at: '2026-04-01T08:00:00Z' },
      { ...ALERTS[1], updated_at: null },
      { ...ALERTS[2], updated_at: '2026-04-01T10:00:00Z' },
    ]
    render(<AtRiskAlertsPanel alerts={alerts} />)

    fireEvent.change(screen.getByLabelText('Sort alerts'), {
      target: { value: 'updated' },
    })

    expect(renderedStudentIds()).toEqual([
      'student-medium',
      'student-low',
      'student-high',
    ])
  })

  it('shows a loading state without rendering stale alert cards', () => {
    render(<AtRiskAlertsPanel alerts={ALERTS} loading />)

    expect(screen.getByRole('status')).toHaveTextContent('Loading risk alerts')
    expect(screen.queryByRole('article')).not.toBeInTheDocument()
  })

  it.each([
    [401, 'Your session has expired'],
    [403, 'אין לך הרשאה לבצע את הפעולה הזאת.'],
    [503, 'temporarily unavailable'],
  ])('shows a clear message for HTTP %s and offers retry', (status, message) => {
    const onRetry = vi.fn()
    render(<AtRiskAlertsPanel alerts={ALERTS} error={{ status }} onRetry={onRetry} />)

    expect(screen.getByRole('alert')).toHaveTextContent(message)
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })

  it('shows the no-alert empty state', () => {
    render(<AtRiskAlertsPanel alerts={[]} />)

    expect(screen.getByRole('status')).toHaveTextContent(
      'No students currently flagged at risk',
    )
  })

  it('shows a separate empty state when filters match no alerts', () => {
    render(<AtRiskAlertsPanel alerts={[ALERTS[0]]} />)

    fireEvent.change(screen.getByLabelText('Filter by risk level'), {
      target: { value: 'high' },
    })

    expect(screen.getByRole('status')).toHaveTextContent(
      'No alerts match this severity filter',
    )
  })

  it('passes the selected alert to the optional selection callback', () => {
    const onSelectAlert = vi.fn()
    render(<AtRiskAlertsPanel alerts={ALERTS} onSelectAlert={onSelectAlert} />)

    fireEvent.click(screen.getAllByRole('button', { name: 'Review alert' })[0])

    expect(onSelectAlert).toHaveBeenCalledWith(ALERTS[1])
  })

  it('displays the available risk details without a timestamp or reason list', () => {
    render(
      <AtRiskAlertsPanel
        alerts={[
          {
            student_id: 'student-unknown-time',
            risk_level: 'medium',
            course_name: 'Course name fallback',
          },
        ]}
      />,
    )

    expect(screen.getByText('Course name fallback')).toBeInTheDocument()
    expect(screen.getByText('No reason details provided.')).toBeInTheDocument()
    expect(screen.queryByRole('time')).not.toBeInTheDocument()
    expect(screen.getByText('Student ID:')).toBeInTheDocument()
    expect(screen.getByText('student-unknown-time')).toBeInTheDocument()
  })
})
