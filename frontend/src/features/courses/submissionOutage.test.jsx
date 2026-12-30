// AB#281: submitting an assignment while something fails. Only a confirmed answer shows a receipt.
import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import SubmitAssignmentForm from './SubmitAssignmentForm.jsx'

const SAVED = 'ההגשה נשמרה בהצלחה'
const receipt = {
  submission_id: 's1', course_id: 'c1', assignment_id: 'a1', file_name: 'homework.pdf',
  file_size_bytes: 4, content_type: 'application/pdf', submitted_at: '2026-12-20T12:00:00Z', status: 'submitted',
}

afterEach(() => vi.unstubAllGlobals())

// backend-ai is always down here. `submit` answers the submission, and there is no earlier one.
async function submitFile(submit) {
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    if (url.includes('/api/ai/')) throw new TypeError('Failed to fetch')
    return options.method === 'POST' ? submit() : Response.json({ detail: 'Not found' }, { status: 404 })
  }))
  const view = render(<SubmitAssignmentForm courseId="c1" accessToken="token"
    assignment={{ id: 'a1', title: 'מטלה', due_date: '2099-01-01T00:00:00Z' }} />)
  const send = await screen.findByRole('button', { name: 'שליחת המטלה' })
  await vi.waitFor(() => expect(send).toBeEnabled())
  const file = new File(['data'], 'homework.pdf', { type: 'application/pdf' })
  fireEvent.change(screen.getByLabelText('בחירת קובץ'), { target: { files: [file] } })
  fireEvent.click(send)
  return view
}

it('submits and shows the receipt while backend-ai is down', async () => {
  await submitFile(() => Response.json(receipt, { status: 201 }))
  expect(await screen.findByText(SAVED)).toBeVisible()
  expect(screen.getByText(/homework.pdf/)).toBeVisible()
})

it.each([
  ['the connection is lost', () => { throw new TypeError('Failed to fetch') }, 'לא התקבל אישור'],
  ['the time limit passes', () => { throw new DOMException('Timed out', 'TimeoutError') }, 'לא התקבל אישור'],
  ['the answer is cut off', () => new Response('{', { status: 201 }), 'לא התקבל אישור'],
  ['the answer has no receipt', () => Response.json({}, { status: 201 }), 'לא התקבל אישור'],
  ['the receipt is of another assignment',
    () => Response.json({ ...receipt, assignment_id: 'a2' }, { status: 201 }), 'לא התקבל אישור'],
  ['the server crashes', () => new Response('Internal Server Error', { status: 500 }), 'אינו זמין כרגע'],
  ['the server sends technical text',
    () => Response.json({ detail: 'Traceback: bad field' }, { status: 422 }), 'לא ניתן לבצע את הפעולה'],
])('does not claim that the work was saved when %s', async (_name, submit, message) => {
  const { container } = await submitFile(submit)
  expect(await screen.findByRole('alert')).toHaveTextContent(message)
  expect(screen.queryByText(SAVED)).toBeNull()
  expect(container.querySelector('[role=alert]').textContent).not.toMatch(/[A-Za-z0-9{}]/)
  expect(screen.getByLabelText('בחירת קובץ').files[0].name).toBe('homework.pdf') // the file is still chosen
  expect(screen.getByRole('button', { name: 'שליחת המטלה' })).toBeEnabled()
})
