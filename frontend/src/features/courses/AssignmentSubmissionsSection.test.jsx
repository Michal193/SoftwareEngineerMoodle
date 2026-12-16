import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import AssignmentSubmissionsSection from './AssignmentSubmissionsSection.jsx'
import { fetchAssignmentSubmissions } from './submissionsApi.js'

vi.mock('./submissionsApi.js', () => ({
  fetchAssignmentSubmissions: vi.fn(),
}))

const submission = {
  id: 'submission-1',
  assignment_id: 'assignment-1',
  course_id: 'course-1',
  student_id: 'student-1',
  student_name: 'נועה לוי',
  file_name: 'תרגיל.pdf',
  submitted_at: '2025-03-10T09:30:00Z',
  file_url: 'https://storage.example.test/submissions/homework.pdf',
}

beforeEach(() => {
  vi.clearAllMocks()
})

describe('AssignmentSubmissionsSection', () => {
  it('renders student, submission time, and a safe file link', async () => {
    fetchAssignmentSubmissions.mockResolvedValue([submission])
    render(<AssignmentSubmissionsSection courseId="course-1" assignmentId="assignment-1" />)

    fireEvent.click(screen.getByRole('button', { name: 'הצגת הגשות' }))

    expect(await screen.findByText('נועה לוי')).toBeInTheDocument()
    expect(screen.getByText(new Date(submission.submitted_at).toLocaleString('he-IL'))).toBeInTheDocument()
    const link = screen.getByRole('link', { name: 'תרגיל.pdf' })
    expect(link).toHaveAttribute('href', submission.file_url)
    expect(link).toHaveAttribute('target', '_blank')
    expect(link).toHaveAttribute('rel', 'noopener noreferrer')
    expect(fetchAssignmentSubmissions).toHaveBeenCalledWith({
      courseId: 'course-1',
      assignmentId: 'assignment-1',
      accessToken: undefined,
    })
  })

  it('shows the Hebrew empty state when there are no submissions', async () => {
    fetchAssignmentSubmissions.mockResolvedValue([])
    render(<AssignmentSubmissionsSection courseId="course-1" assignmentId="assignment-1" />)

    fireEvent.click(screen.getByRole('button', { name: 'הצגת הגשות' }))

    expect(await screen.findByText('אין עדיין הגשות למטלה זו.')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('shows an error when the request fails', async () => {
    fetchAssignmentSubmissions.mockRejectedValue(new Error('נדרשת התחברות כדי לצפות בהגשות.'))
    render(<AssignmentSubmissionsSection courseId="course-1" assignmentId="assignment-1" />)

    fireEvent.click(screen.getByRole('button', { name: 'הצגת הגשות' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('נדרשת התחברות כדי לצפות בהגשות.')
    await waitFor(() => expect(screen.getByRole('button', { name: 'הצגת הגשות' })).toBeEnabled())
  })

  it('does not make an unsafe file URL clickable', async () => {
    fetchAssignmentSubmissions.mockResolvedValue([{ ...submission, file_url: 'javascript:alert(1)' }])
    render(<AssignmentSubmissionsSection courseId="course-1" assignmentId="assignment-1" />)

    fireEvent.click(screen.getByRole('button', { name: 'הצגת הגשות' }))

    expect(await screen.findByText('קישור לקובץ אינו תקין')).toBeInTheDocument()
    expect(screen.queryByRole('link')).not.toBeInTheDocument()
  })
})
