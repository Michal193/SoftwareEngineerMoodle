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

const assignment = { id: 'assignment-1', title: 'מטלה ראשונה' }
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

function renderForm(props = {}) {
  return render(
    <SubmitAssignmentForm
      courseId="course-1"
      assignment={assignment}
      accessToken="student-token"
      {...props}
    />,
  )
}

describe('SubmitAssignmentForm', () => {
  beforeEach(() => {
    submitAssignment.mockReset()
    getMySubmissionReceipt.mockReset()
  })

  it('validates that a supported non-empty file is selected', async () => {
    renderForm()

    fireEvent.click(screen.getByRole('button', { name: 'שליחת המטלה' }))

    expect(await screen.findByText('יש לבחור קובץ להגשה.')).toBeInTheDocument()
    expect(submitAssignment).not.toHaveBeenCalled()
  })

  it('rejects unsupported file types before sending', async () => {
    renderForm()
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
    renderForm()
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
    renderForm()
    fireEvent.change(screen.getByLabelText('בחירת קובץ'), {
      target: { files: [oversizedFile] },
    })
    fireEvent.click(screen.getByRole('button', { name: 'שליחת המטלה' }))

    expect(await screen.findByText('הקובץ גדול מהמותר (5 MiB).')).toBeInTheDocument()
    expect(submitAssignment).not.toHaveBeenCalled()
  })

  it('submits a valid file and shows the receipt filename and timestamp', async () => {
    submitAssignment.mockResolvedValue(receipt)
    renderForm()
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
    [403, 'אין הרשאה להגיש מטלה בקורס זה.'],
    [404, 'המטלה או ההגשה לא נמצאה.'],
    [409, 'כבר הגשת את המטלה הזאת.'],
    [413, 'הקובץ גדול מהמותר (5 MiB).'],
    [503, 'שירות ההגשות אינו זמין כרגע. נסו שוב מאוחר יותר.'],
  ])('shows a clear message for HTTP %s', async (status, message) => {
    submitAssignment.mockRejectedValue(new SubmissionApiError(status, 'server error'))
    renderForm()
    fireEvent.change(screen.getByLabelText('בחירת קובץ'), {
      target: {
        files: [new File(['pdf data'], 'homework.pdf', { type: 'application/pdf' })],
      },
    })
    fireEvent.click(screen.getByRole('button', { name: 'שליחת המטלה' }))

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
  })

  it('fetches and displays the current student submission receipt', async () => {
    getMySubmissionReceipt.mockResolvedValue(receipt)
    renderForm()
    fireEvent.click(screen.getByRole('button', { name: 'בדיקת הגשה קיימת' }))

    await waitFor(() => expect(getMySubmissionReceipt).toHaveBeenCalledWith(
      'course-1',
      'assignment-1',
      'student-token',
    ))
    expect(await screen.findByText(/שם הקובץ: homework\.pdf/)).toBeInTheDocument()
  })
})
