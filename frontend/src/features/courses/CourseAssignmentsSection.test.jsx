import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import {
  downloadAssignmentGuidelines,
  getAssignment,
  getAssignments,
  publishAssignment,
} from './assignmentsApi.js'
import CourseAssignmentsSection from './CourseAssignmentsSection.jsx'

vi.mock('./assignmentsApi.js', () => ({
  downloadAssignmentGuidelines: vi.fn(),
  getAssignment: vi.fn(),
  getAssignments: vi.fn(),
  publishAssignment: vi.fn(),
}))

describe('CourseAssignmentsSection', () => {
  beforeEach(() => {
    publishAssignment.mockReset()
    getAssignments.mockReset().mockResolvedValue([])
    getAssignment.mockReset()
    downloadAssignmentGuidelines.mockReset()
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
    render(<CourseAssignmentsSection />)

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

    await waitFor(() => expect(screen.queryByText('טוען מטלות…')).not.toBeInTheDocument())
    expect(screen.getByRole('heading', { name: 'מטלה ראשונה' })).toBeInTheDocument()
    expect(screen.getByText('לפתור את התרגילים')).toBeInTheDocument()
    expect(screen.getByText('מזהה נושא: topic-1')).toBeInTheDocument()
    expect(screen.getByText(/מועד הגשה:/)).toBeInTheDocument()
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

    expect(await screen.findByText('עדיין לא פורסמו מטלות בקורס זה.')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'מטלה ראשונה' })).not.toBeInTheDocument()
  })

  it('fetches and displays assignments for the selected student course', async () => {
    getAssignments.mockResolvedValue([{
      id: 'assignment-2',
      course_id: 'course-1',
      title: 'מטלה מהשרת',
      instructions: 'הנחיות מהשרת',
      due_date: '2026-12-20T12:00:00Z',
      topic_id: null,
      guidelines_file_name: null,
    }])
    render(<CourseAssignmentsSection session={{ access_token: 'student-token' }} />)
    fireEvent.change(screen.getByLabelText('תפקיד'), { target: { value: 'student' } })

    expect(await screen.findByRole('heading', { name: 'מטלה מהשרת' })).toBeInTheDocument()
    expect(screen.getByText('הנחיות מהשרת')).toBeInTheDocument()
    expect(getAssignments).toHaveBeenCalledWith('course-1', 'student-token')
  })

  it('shows a clear error when assignment loading is forbidden', async () => {
    getAssignments.mockRejectedValue(
      new Error('אין הרשאה לצפות במטלות הקורס. יש לוודא הרשמה לקורס.'),
    )
    render(<CourseAssignmentsSection />)
    fireEvent.change(screen.getByLabelText('תפקיד'), { target: { value: 'student' } })

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'אין הרשאה לצפות במטלות הקורס. יש לוודא הרשמה לקורס.',
    )
    await waitFor(() => expect(screen.queryByText('טוען מטלות…')).not.toBeInTheDocument())
    expect(screen.queryByText('עדיין לא פורסמו מטלות בקורס זה.')).not.toBeInTheDocument()
  })

  it('shows assignment details and downloads guidelines using the signed URL', async () => {
    const assignment = {
      id: 'assignment-3',
      course_id: 'course-1',
      title: 'מטלה עם קובץ',
      instructions: 'קראו את הקובץ',
      due_date: '2026-12-20T12:00:00Z',
      topic_id: 'topic-1',
      guidelines_file_name: 'guidelines.pdf',
    }
    getAssignments.mockResolvedValue([assignment])
    getAssignment.mockResolvedValue(assignment)
    downloadAssignmentGuidelines.mockResolvedValue({
      download_url: 'https://example.test/signed',
      file_name: 'guidelines.pdf',
      expires_in: 300,
    })
    const open = vi.spyOn(window, 'open').mockImplementation(() => null)

    render(<CourseAssignmentsSection />)
    fireEvent.change(screen.getByLabelText('תפקיד'), { target: { value: 'student' } })
    fireEvent.click(await screen.findByRole('button', { name: 'פרטי המטלה' }))

    expect(await screen.findByText('מזהה נושא: topic-1')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'הורדת הנחיות' }))

    await waitFor(() => expect(downloadAssignmentGuidelines).toHaveBeenCalledWith(
      'course-1',
      'assignment-3',
      undefined,
    ))
    await waitFor(() => expect(open).toHaveBeenCalledWith(
      'https://example.test/signed',
      '_blank',
      'noopener,noreferrer',
    ))
    expect(screen.getByRole('link', { name: 'פתיחת קישור ההורדה' }))
      .toHaveAttribute('href', 'https://example.test/signed')
    open.mockRestore()
  })

  it('shows local fallback assignment details without requesting server details', async () => {
    publishAssignment.mockResolvedValue({
      assignment: {
        id: 'local-assignment-1',
        course_id: 'course-1',
        title: 'מטלה מקומית',
        instructions: 'הנחיות מקומיות',
        due_date: '2026-12-20T12:00:00Z',
        topic_id: null,
      },
      notice: 'נשמרה מקומית',
    })
    render(<CourseAssignmentsSection />)
    fireEvent.change(screen.getByLabelText('כותרת המטלה'), { target: { value: 'מטלה מקומית' } })
    fireEvent.change(screen.getByLabelText('הנחיות'), { target: { value: 'הנחיות מקומיות' } })
    fireEvent.change(screen.getByLabelText('מועד הגשה'), { target: { value: '2026-12-20T14:00' } })
    fireEvent.click(screen.getByRole('button', { name: 'פרסום מטלה' }))
    await screen.findByText('נשמרה מקומית')
    fireEvent.change(screen.getByLabelText('תפקיד'), { target: { value: 'student' } })

    fireEvent.click(await screen.findByRole('button', { name: 'פרטי המטלה' }))

    const details = screen.getByRole('region', { name: 'פרטי מטלה נבחרת' })
    expect(await within(details).findByRole('heading', { name: 'מטלה מקומית' }))
      .toBeInTheDocument()
    expect(within(details).getByText('הנחיות מקומיות')).toBeInTheDocument()
    expect(getAssignment).not.toHaveBeenCalled()
  })

  it('ignores stale detail responses after selecting another assignment', async () => {
    let resolveFirst
    let resolveSecond
    const first = {
      id: 'assignment-first',
      course_id: 'course-1',
      title: 'מטלה ראשונה',
      instructions: 'פרטים ראשונים',
      due_date: '2026-12-20T12:00:00Z',
    }
    const second = {
      id: 'assignment-second',
      course_id: 'course-1',
      title: 'מטלה שנייה',
      instructions: 'פרטים שניים',
      due_date: '2026-12-21T12:00:00Z',
    }
    getAssignments.mockResolvedValue([first, second])
    getAssignment
      .mockImplementationOnce(() => new Promise(resolve => { resolveFirst = resolve }))
      .mockImplementationOnce(() => new Promise(resolve => { resolveSecond = resolve }))
    render(<CourseAssignmentsSection />)
    fireEvent.change(screen.getByLabelText('תפקיד'), { target: { value: 'student' } })
    const detailButtons = await screen.findAllByRole('button', { name: 'פרטי המטלה' })

    fireEvent.click(detailButtons[0])
    fireEvent.click(detailButtons[1])
    resolveSecond(second)

    const details = screen.getByRole('region', { name: 'פרטי מטלה נבחרת' })
    expect(await within(details).findByText('פרטים שניים')).toBeInTheDocument()
    resolveFirst(first)
    await waitFor(() => expect(within(details).getByText('פרטים שניים')).toBeInTheDocument())
    expect(within(details).queryByText('פרטים ראשונים')).not.toBeInTheDocument()
  })

  it.each([
    'אין הרשאה לצפות במטלות הקורס. יש לוודא הרשמה לקורס.',
    'המטלה או קובץ ההנחיות לא נמצאו.',
    'בדיקת ההרשאות או שירות הקורסים אינם זמינים כרגע.',
  ])('shows a clear guidelines download error: %s', async message => {
    const assignment = {
      id: 'assignment-4',
      course_id: 'course-1',
      title: 'מטלה',
      instructions: 'הנחיות',
      due_date: '2026-12-20T12:00:00Z',
      guidelines_file_name: 'guidelines.pdf',
    }
    getAssignments.mockResolvedValue([assignment])
    getAssignment.mockResolvedValue(assignment)
    downloadAssignmentGuidelines.mockRejectedValue(new Error(message))
    render(<CourseAssignmentsSection />)
    fireEvent.change(screen.getByLabelText('תפקיד'), { target: { value: 'student' } })
    fireEvent.click(await screen.findByRole('button', { name: 'פרטי המטלה' }))
    fireEvent.click(await screen.findByRole('button', { name: 'הורדת הנחיות' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
  })
})
