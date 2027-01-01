import { fireEvent, render, screen } from '@testing-library/react'
import { beforeEach, expect, it, vi } from 'vitest'
import AssignmentGuidelines from './AssignmentGuidelines.jsx'
import { downloadFile } from './fileDownload.js'
import { ServiceError } from './serviceErrors.js'

vi.mock('./fileDownload.js', () => ({ downloadFile: vi.fn() }))

const assignment = { id: 'a 1', course_id: 'course-1', guidelines_file_name: 'guidelines.pdf' }

beforeEach(() => vi.clearAllMocks())

it('downloads the guidelines file of this assignment', async () => {
  downloadFile.mockResolvedValue('guidelines.pdf')
  render(<AssignmentGuidelines assignment={assignment} accessToken="my-token" />)
  fireEvent.click(screen.getByRole('button', { name: 'הורדת הנחיות' }))

  expect(await screen.findByRole('button', { name: 'הורדת הנחיות' })).toBeEnabled()
  expect(downloadFile).toHaveBeenCalledWith(
    '/api/courses/course-1/assignments/a%201/guidelines/download', 'my-token',
  )
  expect(screen.queryByRole('alert')).toBeNull()
})

it('shows a clear message when the download fails', async () => {
  downloadFile.mockRejectedValue(new ServiceError('המידע המבוקש לא נמצא.', 404))
  render(<AssignmentGuidelines assignment={assignment} accessToken="my-token" />)
  fireEvent.click(screen.getByRole('button', { name: 'הורדת הנחיות' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('המידע המבוקש לא נמצא.')
})
