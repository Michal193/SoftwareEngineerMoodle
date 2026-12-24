import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { publishAssignment } from './assignmentsApi.js'
import CourseAssignmentsSection from './CourseAssignmentsSection.jsx'

vi.mock('./assignmentsApi.js', () => ({
  publishAssignment: vi.fn(),
}))

describe('CourseAssignmentsSection', () => {
  beforeEach(() => {
    publishAssignment.mockReset()
  })

  it('shows a Hebrew validation message for each missing required field', async () => {
    render(<CourseAssignmentsSection />)

    fireEvent.click(screen.getByRole('button', { name: 'פרסום מטלה' }))

    expect(await screen.findByText('יש להזין כותרת למטלה.')).toBeInTheDocument()
    expect(screen.getByText('יש להזין הנחיות למטלה.')).toBeInTheDocument()
    expect(screen.getByText('יש לבחור מועד הגשה.')).toBeInTheDocument()
    expect(publishAssignment).not.toHaveBeenCalled()
  })

  it('publishes an assignment and shows it in the student view', async () => {
    publishAssignment.mockResolvedValue({
      assignment: {
        id: 'assignment-1',
        course_id: 'course-1',
        title: 'מטלה ראשונה',
        instructions: 'לפתור את התרגילים',
        due_date: '2026-12-20T12:00:00.000Z',
        topic_id: 'topic-1',
      },
      notice: 'המטלה פורסמה בהצלחה.',
    })
    render(<CourseAssignmentsSection session={{ access_token: 'student-token' }} />)

    fireEvent.change(screen.getByLabelText('כותרת המטלה'), {
      target: { value: 'מטלה ראשונה' },
    })
    fireEvent.change(screen.getByLabelText('הנחיות'), {
      target: { value: 'לפתור את התרגילים' },
    })
    fireEvent.change(screen.getByLabelText('מועד הגשה'), {
      target: { value: '2026-12-20T14:00' },
    })
    fireEvent.change(screen.getByLabelText('מזהה נושא (אופציונלי)'), {
      target: { value: 'topic-1' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'פרסום מטלה' }))

    await waitFor(() => expect(publishAssignment).toHaveBeenCalledWith(
      'course-1',
      expect.objectContaining({
        title: 'מטלה ראשונה',
        instructions: 'לפתור את התרגילים',
        topic_id: 'topic-1',
      }),
    ))
    expect(await screen.findByText('המטלה פורסמה בהצלחה.')).toBeInTheDocument()

    fireEvent.change(screen.getByLabelText('תפקיד'), { target: { value: 'student' } })

    expect(screen.getByRole('heading', { name: 'מטלה ראשונה' })).toBeInTheDocument()
    expect(screen.getByText('לפתור את התרגילים')).toBeInTheDocument()
    expect(screen.getByText('מזהה נושא: topic-1')).toBeInTheDocument()
    expect(screen.getByText(/מועד הגשה:/)).toBeInTheDocument()
    expect(screen.getByLabelText('בחירת קובץ')).toBeInTheDocument()
  })

  it('shows an empty state for another selected course', async () => {
    publishAssignment.mockResolvedValue({
      assignment: {
        id: 'assignment-1',
        course_id: 'course-1',
        title: 'מטלה ראשונה',
        instructions: 'הנחיות',
        due_date: '2026-12-20T12:00:00.000Z',
        topic_id: null,
      },
      notice: '',
    })
    render(<CourseAssignmentsSection />)

    fireEvent.change(screen.getByLabelText('כותרת המטלה'), { target: { value: 'מטלה ראשונה' } })
    fireEvent.change(screen.getByLabelText('הנחיות'), { target: { value: 'הנחיות' } })
    fireEvent.change(screen.getByLabelText('מועד הגשה'), { target: { value: '2026-12-20T14:00' } })
    fireEvent.click(screen.getByRole('button', { name: 'פרסום מטלה' }))
    await screen.findByText('המטלה פורסמה בהצלחה.')

    fireEvent.change(screen.getByLabelText('תפקיד'), { target: { value: 'student' } })
    fireEvent.change(screen.getByLabelText('מזהה קורס'), { target: { value: 'course-2' } })

    expect(screen.getByText('עדיין לא פורסמו מטלות בקורס זה.')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'מטלה ראשונה' })).not.toBeInTheDocument()
  })
})
