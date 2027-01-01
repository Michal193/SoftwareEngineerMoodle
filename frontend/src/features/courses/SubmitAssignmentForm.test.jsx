import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import SubmitAssignmentForm from './SubmitAssignmentForm.jsx'
import {
  getMySubmissionReceipt,
  SubmissionApiError,
  submitAssignment,
} from './submitAssignmentApi.js'

vi.mock('./submitAssignmentApi.js', () => {
  class SubmissionApiError extends Error {
    constructor(status, message) {
      super(message)
      this.status = status
    }
  }
  return {
    getMySubmissionReceipt: vi.fn(),
    SubmissionApiError,
    submitAssignment: vi.fn(),
  }
})

const assignment = { id: 'assignment-1', title: 'מטלה ראשונה', due_date: '2999-01-01T00:00:00Z' }
const receipt = {
  submission_id: 'submission-1',
  course_id: 'course-1',
  assignment_id: 'assignment-1',
  file_name: 'homework.pdf',
  file_size_bytes: 8,
  content_type: 'application/pdf',
  submitted_at: '2026-12-20T12:00:00Z',
  status: 'submitted',
}

// Opens the form and waits until the check for an earlier submission is over.
async function renderForm(props = {}) {
  render(
    <SubmitAssignmentForm
      courseId="course-1"
      assignment={assignment}
      accessToken="student-token"
      {...props}
    />,
  )
  await waitFor(() => expect(screen.queryByText('בודקת אם כבר יש הגשה…')).toBeNull())
}

describe('SubmitAssignmentForm', () => {
  beforeEach(() => {
    submitAssignment.mockReset()
    getMySubmissionReceipt.mockReset()
    getMySubmissionReceipt.mockRejectedValue(new SubmissionApiError(404, 'Submission not found'))
  })

  it('validates that a supported non-empty file is selected', async () => {
    await renderForm()

    fireEvent.click(screen.getByRole('button', { name: 'שליחת המטלה' }))

    expect(await screen.findByText('יש לבחור קובץ להגשה.')).toBeInTheDocument()
    expect(submitAssignment).not.toHaveBeenCalled()
  })

  it('rejects unsupported file types before sending', async () => {
    await renderForm()
    fireEvent.change(screen.getByLabelText('בחירת קובץ'), {
      target: {
        files: [new File(['data'], 'homework.exe', { type: 'application/octet-stream' })],
      },
    })
    fireEvent.click(screen.getByRole('button', { name: 'שליחת המטלה' }))

    expect(await screen.findByText('סוג הקובץ אינו נתמך.')).toBeInTheDocument()
    expect(submitAssignment).not.toHaveBeenCalled()
  })

  it('rejects extensions that do not match the selected file MIME type', async () => {
    await renderForm()
    fireEvent.change(screen.getByLabelText('בחירת קובץ'), {
      target: {
        files: [new File(['data'], 'homework.pdf', { type: 'text/plain' })],
      },
    })
    fireEvent.click(screen.getByRole('button', { name: 'שליחת המטלה' }))

    expect(await screen.findByText('סיומת הקובץ אינה תואמת לסוג התוכן שלו.')).toBeInTheDocument()
    expect(submitAssignment).not.toHaveBeenCalled()
  })

  it('rejects files larger than 5 MiB before sending', async () => {
    const oversizedFile = new File(
      [new Uint8Array(5 * 1024 * 1024 + 1)],
      'homework.pdf',
      { type: 'application/pdf' },
    )
    await renderForm()
    fireEvent.change(screen.getByLabelText('בחירת קובץ'), {
      target: { files: [oversizedFile] },
    })
    fireEvent.click(screen.getByRole('button', { name: 'שליחת המטלה' }))

    expect(await screen.findByText('הקובץ גדול מהמותר (5 MiB).')).toBeInTheDocument()
    expect(submitAssignment).not.toHaveBeenCalled()
  })

  it('submits a valid file and shows the receipt filename and timestamp', async () => {
    submitAssignment.mockResolvedValue(receipt)
    await renderForm()
    const file = new File(['pdf data'], 'homework.pdf', { type: 'application/pdf' })
    fireEvent.change(screen.getByLabelText('בחירת קובץ'), {
      target: { files: [file] },
    })
    fireEvent.click(screen.getByRole('button', { name: 'שליחת המטלה' }))

    await waitFor(() => expect(submitAssignment).toHaveBeenCalledWith(
      'course-1',
      'assignment-1',
      file,
      'student-token',
    ))
    expect(await screen.findByText(/שם הקובץ: homework\.pdf/)).toBeInTheDocument()
    expect(screen.getByText(/מועד ההגשה:/)).toBeInTheDocument()
  })

  it.each([
    [401, 'נדרשת התחברות מחדש כדי להגיש את המטלה.'],
    [403, 'אין לך הרשאה לבצע את הפעולה הזאת.'],
    [404, 'המטלה או ההגשה לא נמצאה.'],
    [409, 'כבר הגשת את המטלה הזאת.'],
    [410, 'מועד ההגשה עבר, ולא ניתן להגיש את המטלה.'],
    [413, 'הקובץ גדול מהמותר (5 MiB).'],
    [503, 'שירות ההגשות אינו זמין כרגע. נסו שוב מאוחר יותר.'],
  ])('shows a clear message for HTTP %s', async (status, message) => {
    submitAssignment.mockRejectedValue(new SubmissionApiError(status, 'server error'))
    await renderForm()
    fireEvent.change(screen.getByLabelText('בחירת קובץ'), {
      target: {
        files: [new File(['pdf data'], 'homework.pdf', { type: 'application/pdf' })],
      },
    })
    fireEvent.click(screen.getByRole('button', { name: 'שליחת המטלה' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
  })

  it('shows the saved receipt when the page opens again, without the form', async () => {
    getMySubmissionReceipt.mockResolvedValue(receipt)
    await renderForm()

    expect(getMySubmissionReceipt).toHaveBeenCalledWith('course-1', 'assignment-1', 'student-token')
    expect(await screen.findByText(/שם הקובץ: homework\.pdf/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'שליחת המטלה' })).toBeNull()
  })

  it('says nothing about a missing submission until the student asks', async () => {
    await renderForm()
    expect(screen.queryByText('לא נמצאה הגשה קודמת למטלה זו.')).toBeNull()
    expect(screen.queryByRole('alert')).toBeNull()

    fireEvent.click(screen.getByRole('button', { name: 'בדיקת הגשה קיימת' }))
    expect(await screen.findByText('לא נמצאה הגשה קודמת למטלה זו.')).toBeInTheDocument()
  })

  it('reports a failed check and can try again', async () => {
    getMySubmissionReceipt.mockRejectedValueOnce(new SubmissionApiError(503, 'x'))
    await renderForm()
    expect(await screen.findByRole('alert')).toHaveTextContent('לא ניתן לבדוק אם כבר הוגשה מטלה.')

    getMySubmissionReceipt.mockResolvedValue(receipt)
    fireEvent.click(screen.getByRole('button', { name: 'בדיקת הגשה קיימת' }))
    expect(await screen.findByText(/שם הקובץ: homework\.pdf/)).toBeInTheDocument()
  })

  it('does not offer to submit after the due date, but still shows an earlier submission', async () => {
    const closed = { ...assignment, due_date: '2020-01-01T00:00:00Z' }
    await renderForm({ assignment: closed })
    expect(screen.getByText('מועד ההגשה עבר, ולא ניתן להגיש את המטלה.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'שליחת המטלה' })).toBeNull()

    getMySubmissionReceipt.mockResolvedValue(receipt)
    fireEvent.click(screen.getByRole('button', { name: 'בדיקת הגשה קיימת' }))
    expect(await screen.findByText(/שם הקובץ: homework\.pdf/)).toBeInTheDocument()
  })
})
