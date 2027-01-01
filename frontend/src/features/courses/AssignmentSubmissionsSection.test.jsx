import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import AssignmentSubmissionsSection from './AssignmentSubmissionsSection.jsx'
import { getAssignments } from './assignmentsApi.js'
import { getMyCourses } from './coursesApi.js'
import { fetchAssignmentSubmissions } from './submissionsApi.js'

vi.mock('./assignmentsApi.js', () => ({ getAssignments: vi.fn() }))
vi.mock('./coursesApi.js', () => ({ getMyCourses: vi.fn() }))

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
  getMyCourses.mockResolvedValue([
    { id: 'course-1', title: 'הנדסת תוכנה', role: 'lecturer' },
    { id: 'course-2', title: 'קורס שאני לומדת בו', role: 'student' },
  ])
  getAssignments.mockResolvedValue([{ id: 'assignment-1', title: 'תרגיל 1' }])
})

async function chooseAssignment() {
  render(<AssignmentSubmissionsSection accessToken="my-token" />)
  fireEvent.change(await screen.findByLabelText('קורס:'), { target: { value: 'course-1' } })
  fireEvent.change(await screen.findByLabelText('מטלה:'), { target: { value: 'assignment-1' } })
}

describe('AssignmentSubmissionsSection', () => {
  it('renders student, submission time, and a safe file link', async () => {
    fetchAssignmentSubmissions.mockResolvedValue([submission])
    await chooseAssignment()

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
      accessToken: 'my-token',
    })
  })

  it('shows the Hebrew empty state when there are no submissions', async () => {
    fetchAssignmentSubmissions.mockResolvedValue([])
    await chooseAssignment()

    fireEvent.click(screen.getByRole('button', { name: 'הצגת הגשות' }))

    expect(await screen.findByText('אין עדיין הגשות למטלה זו.')).toBeInTheDocument()
    expect(screen.queryByRole('table')).not.toBeInTheDocument()
  })

  it('shows an error when the request fails', async () => {
    fetchAssignmentSubmissions.mockRejectedValue(new Error('נדרשת התחברות כדי לצפות בהגשות.'))
    await chooseAssignment()

    fireEvent.click(screen.getByRole('button', { name: 'הצגת הגשות' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('נדרשת התחברות כדי לצפות בהגשות.')
    await waitFor(() => expect(screen.getByRole('button', { name: 'הצגת הגשות' })).toBeEnabled())
  })

  it('does not make an unsafe file URL clickable', async () => {
    fetchAssignmentSubmissions.mockResolvedValue([{ ...submission, file_url: 'javascript:alert(1)' }])
    await chooseAssignment()

    fireEvent.click(screen.getByRole('button', { name: 'הצגת הגשות' }))

    expect(await screen.findByText('קישור לקובץ אינו תקין')).toBeInTheDocument()
    expect(screen.queryByRole('link')).not.toBeInTheDocument()
  })

  it('lists only courses the user teaches, and the assignments of the chosen course', async () => {
    await chooseAssignment()

    expect(screen.getByRole('option', { name: 'הנדסת תוכנה' })).toBeInTheDocument()
    expect(screen.queryByRole('option', { name: 'קורס שאני לומדת בו' })).not.toBeInTheDocument()
    expect(getAssignments).toHaveBeenCalledWith('course-1', 'my-token')
  })

  it('says when the course has no assignments, and offers a retry when loading fails', async () => {
    getAssignments.mockRejectedValueOnce(new Error('השירות אינו זמין כרגע.')).mockResolvedValueOnce([])
    render(<AssignmentSubmissionsSection accessToken="my-token" />)
    fireEvent.change(await screen.findByLabelText('קורס:'), { target: { value: 'course-1' } })
    fireEvent.click(await screen.findByRole('button', { name: 'ניסיון חוזר' }))

    expect(await screen.findByText('עדיין לא פורסמו מטלות בקורס זה.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'הצגת הגשות' })).toBeDisabled()
  })

  it('opens the viewer on the chosen submission, and closes it when another assignment is chosen', async () => {
    fetchAssignmentSubmissions.mockResolvedValue([
      { ...submission, file_name: 'a.docx' },
      { ...submission, id: 'submission-2', student_name: 'מאיה כהן', file_name: 'b.docx' },
    ])
    await chooseAssignment()
    fireEvent.click(screen.getByRole('button', { name: 'הצגת הגשות' }))

    fireEvent.click(await screen.findByRole('button', { name: 'צפייה בהגשה של מאיה כהן' }))
    expect(await screen.findByText(/הגשה 2 מתוך 2/)).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'הורדת b.docx' })).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('מטלה:'), { target: { value: '' } })
    expect(screen.queryByText(/הגשה 2 מתוך 2/)).not.toBeInTheDocument()
  })
})
