import { act, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import AISummary from './AISummary.jsx'

const saveLabel = 'שמירת סיכום'
const savedMessage = 'הסיכום נשמר בהצלחה.'
const summaryText = 'תקציר של החומר'

let fetchMock

beforeEach(() => {
  fetchMock = vi.fn()
  vi.stubGlobal('fetch', fetchMock)
})

afterEach(() => vi.unstubAllGlobals())

function select(label, value) {
  fireEvent.change(screen.getByRole('combobox', { name: label }), { target: { value } })
}

async function generateSummary(text = summaryText, course = '1', material = '101', level = 'short') {
  fetchMock.mockResolvedValueOnce(Response.json({ summary: text }))
  select(/בחירת קורס/, course)
  select(/בחירת חומר לימודי/, material)
  select(/רמת פירוט/, level)
  fireEvent.click(screen.getByRole('button', { name: 'יצירת סיכום' }))
  await screen.findByText(text)
}

function saveButton() {
  return screen.getByRole('button', { name: saveLabel })
}

describe('summary saving', () => {
  it('sends the displayed result with its original references and confirms a completed save', async () => {
    render(<AISummary session={{ access_token: 'test-session-token' }} />)
    expect(screen.queryByRole('button', { name: saveLabel })).not.toBeInTheDocument()
    await generateSummary()

    select(/בחירת קורס/, '2')
    select(/בחירת חומר לימודי/, '201')
    select(/רמת פירוט/, 'detailed')
    expect(screen.getByText(summaryText)).toBeVisible()
    expect(screen.getByRole('heading', { name: 'סיכום קצר' })).toBeVisible()

    let completeSave
    fetchMock.mockReturnValueOnce(new Promise(resolve => { completeSave = resolve }))
    fireEvent.click(saveButton())
    expect(saveButton()).toBeDisabled()
    expect(screen.getByRole('status')).toHaveTextContent('הסיכום נשמר כעת...')
    expect(screen.queryByText(savedMessage)).not.toBeInTheDocument()
    fireEvent.click(saveButton())
    expect(fetchMock).toHaveBeenCalledTimes(2)

    const [url, options] = fetchMock.mock.calls[1]
    expect(url).toMatch(/\/api\/ai\/summaries$/)
    expect(options.method).toBe('POST')
    expect(options.headers.Authorization).toBe('Bearer test-session-token')
    expect(JSON.parse(options.body)).toEqual({
      summary: summaryText,
      detail_level: 'short',
      course_id: '1',
      material_id: '101'
    })

    await act(async () => completeSave(Response.json({ id: 'saved-id' }, { status: 201 })))
    expect(screen.getByRole('status')).toHaveTextContent(savedMessage)
    expect(saveButton()).toBeDisabled()
  })

  it.each(['unauthorized', 'unavailable', 'network failure', 'unconfirmed creation'])(
    'preserves the summary and permits retry after %s',
    async failure => {
      render(<AISummary session={{ access_token: 'test-session-token' }} />)
      await generateSummary()
      if (failure === 'network failure') {
        fetchMock.mockRejectedValueOnce(new Error('Offline'))
      } else {
        const status = { unauthorized: 401, unavailable: 503, 'unconfirmed creation': 201 }[failure]
        fetchMock.mockResolvedValueOnce(Response.json({}, { status }))
      }
      fireEvent.click(saveButton())
      expect(await screen.findByRole('alert')).toHaveTextContent('לא ניתן לשמור את הסיכום')
      expect(screen.getByText(summaryText)).toBeVisible()
      expect(screen.queryByText(savedMessage)).not.toBeInTheDocument()
      expect(saveButton()).toBeEnabled()
      fetchMock.mockResolvedValueOnce(Response.json({ id: 'saved-id' }, { status: 201 }))
      fireEvent.click(saveButton())
      expect(await screen.findByText(savedMessage)).toBeVisible()
    }
  )

  it('requires the team session and sends no save request when signed out', async () => {
    render(<AISummary />)
    await generateSummary()
    fireEvent.click(saveButton())
    expect(screen.getByRole('alert')).toHaveTextContent('יש להתחבר כדי לשמור את הסיכום')
    expect(fetchMock).toHaveBeenCalledTimes(1)
    expect(screen.queryByText(savedMessage)).not.toBeInTheDocument()
  })

  it('does not attach a late save confirmation to a different result', async () => {
    render(<AISummary session={{ access_token: 'test-session-token' }} />)
    await generateSummary()
    let completeSave
    fetchMock.mockReturnValueOnce(new Promise(resolve => { completeSave = resolve }))
    fireEvent.click(saveButton())
    const newResult = 'תקציר חדש'
    await generateSummary(newResult, '2', '201', 'detailed')
    expect(saveButton()).toBeDisabled()
    await act(async () => completeSave(Response.json({ id: 'saved-id' }, { status: 201 })))
    expect(screen.queryByText(savedMessage)).not.toBeInTheDocument()
    expect(screen.getByText(newResult)).toBeVisible()
    expect(saveButton()).toBeEnabled()
  })
})
