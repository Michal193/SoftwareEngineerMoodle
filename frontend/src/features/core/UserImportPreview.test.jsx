import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import UserImportPreview from './UserImportPreview.jsx'
import { previewImport, runImport } from './adminApi.js'

vi.mock('./adminApi.js', () => ({
  previewImport: vi.fn(), runImport: vi.fn(),
  SessionEndedError: class extends Error {},
}))

it('shows uncertainty and unattempted rows without calling them rejected', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(true)
  previewImport.mockResolvedValue({
    summary: { total: 3, valid: 3, error: 0, duplicate: 0 }, rows: [],
  })
  runImport.mockResolvedValue({
    complete: false,
    summary: { imported: 1, skipped: 0, rejected: 0, unknown: 1, not_attempted: 1, total: 3 },
    rows: [
      { row_number: 3, national_id: '000000026', outcome: 'unknown', reason: 'צריך לבדוק' },
      { row_number: 4, national_id: '000000034', outcome: 'not_attempted', reason: 'לא נוסה' },
    ], csv: 'report',
  })
  render(<UserImportPreview session={{}} />)
  fireEvent.change(screen.getByLabelText('קובץ משתמשים'), {
    target: { files: [new File(['csv'], 'users.csv', { type: 'text/csv' })] },
  })
  fireEvent.click(screen.getByRole('button', { name: 'תצוגה מקדימה' }))
  await screen.findByRole('button', { name: 'אישור וייבוא 3 שורות תקינות' })
  fireEvent.click(screen.getByRole('button', { name: 'אישור וייבוא 3 שורות תקינות' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('הייבוא נעצר')
  expect(screen.getByRole('status')).toHaveTextContent('נדרשת בדיקה: 1; לא בוצעו: 1')
  expect(screen.getByText('נדרשת בדיקה – תוצאה לא ידועה')).toBeInTheDocument()
  expect(screen.getByText('לא בוצע')).toBeInTheDocument()
  await waitFor(() => expect(runImport).toHaveBeenCalledTimes(1))
  vi.restoreAllMocks()
})
