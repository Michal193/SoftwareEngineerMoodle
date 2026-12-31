// Tests for AssignmentList & AssignmentDashboard (task 120, task 318, task 319). Run with: npm test (inside frontend/)
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import AssignmentDashboard from './AssignmentDashboard.jsx'
import AssignmentList from './AssignmentList.jsx'

const HEBREW_LOAD_ERROR = 'לא ניתן לטעון את המשימות כעת. נסו שוב מאוחר יותר.'
const HEBREW_CREATE_ERROR = 'לא ניתן ליצור את המשימה כעת. נסו שוב מאוחר יותר.'
const HEBREW_COMPLETE_ERROR = 'לא ניתן להשלים את המשימה כעת. נסו שוב מאוחר יותר.'
const HEBREW_SCOPE_ERROR = 'מזהה הקורס אינו תקין או חורג מהתחום המורשה.'

const sampleTasks = [
  {
    id: 1,
    title: 'Lab 3: Sorting',
    course_id: 'CS301',
    status: 'pending',
    due_date: '2026-12-20T12:00:00Z',
  },
  {
    id: 2,
    title: 'Essay Draft',
    course_id: 'CS101',
    status: 'in_progress',
    due_date: '2026-12-12T12:00:00Z',
  },
  {
    id: 3,
    title: 'Completed Quiz',
    course_id: 'CS201',
    status: 'completed',
    due_date: '2026-12-10T12:00:00Z',
  },
]

describe('AssignmentList dynamic sorting & error sanitization', () => {
  it('filters out completed tasks and sorts open tasks by due date ascending by default', () => {
    render(<AssignmentList tasks={sampleTasks} onComplete={vi.fn()} />)

    expect(screen.queryByText('Completed Quiz')).not.toBeInTheDocument()

    const strongTitles = Array.from(document.querySelectorAll('li strong')).map((el) => el.textContent)
    expect(strongTitles).toEqual(['Essay Draft', 'Lab 3: Sorting'])
  })

  it('sorts dynamically by course and toggles direction', () => {
    render(<AssignmentList tasks={sampleTasks} onComplete={vi.fn()} />)

    const sortSelect = screen.getByLabelText(/sort by/i)
    fireEvent.change(sortSelect, { target: { value: 'course_id' } })

    let ordered = Array.from(document.querySelectorAll('li strong')).map((el) => el.textContent)
    expect(ordered).toEqual(['Essay Draft', 'Lab 3: Sorting'])

    const directionBtn = screen.getByRole('button', { name: /sort descending/i })
    fireEvent.click(directionBtn)

    ordered = Array.from(document.querySelectorAll('li strong')).map((el) => el.textContent)
    expect(ordered).toEqual(['Lab 3: Sorting', 'Essay Draft'])
  })

  it('sorts dynamically by status', () => {
    render(<AssignmentList tasks={sampleTasks} onComplete={vi.fn()} />)

    const sortSelect = screen.getByLabelText(/sort by/i)
    fireEvent.change(sortSelect, { target: { value: 'status' } })

    const ordered = Array.from(document.querySelectorAll('li strong')).map((el) => el.textContent)
    expect(ordered).toEqual(['Essay Draft', 'Lab 3: Sorting'])
  })

  it('replaces non-Hebrew or object error props with the Hebrew fallback message', () => {
    const { rerender } = render(
      <AssignmentList tasks={[]} onComplete={vi.fn()} error="Internal Server Error" />,
    )

    let alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent(HEBREW_LOAD_ERROR)
    expect(alert.textContent).not.toMatch(/Internal Server Error/i)

    rerender(
      <AssignmentList
        tasks={[]}
        onComplete={vi.fn()}
        error={{ detail: 'Database stack trace' }}
      />,
    )

    alert = screen.getByRole('alert')
    expect(alert).toHaveTextContent(HEBREW_LOAD_ERROR)
    expect(alert.textContent).not.toMatch(/stack trace/i)
  })

  it('handles missing task.status safely without throwing', () => {
    render(
      <AssignmentList
        tasks={[{ id: 10, title: 'Untitled Status Task', course_id: 'CS301' }]}
        onComplete={vi.fn()}
      />,
    )

    expect(screen.getByText('Untitled Status Task')).toBeInTheDocument()
    expect(screen.getByText('pending')).toBeInTheDocument()
  })
})

describe('AssignmentDashboard API integration & scope checks', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('fetches open tasks with Bearer token and completes a task via PATCH', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [sampleTasks[0], sampleTasks[1]],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => ({ ...sampleTasks[1], status: 'completed' }),
      })

    render(<AssignmentDashboard token="test-jwt-token" />)

    expect(await screen.findByText('Essay Draft')).toBeInTheDocument()
    expect(screen.getByText('Lab 3: Sorting')).toBeInTheDocument()

    expect(globalThis.fetch).toHaveBeenNthCalledWith(
      1,
      expect.stringContaining('/api/analytics/tasks?open_only=true'),
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: 'Bearer test-jwt-token',
        }),
      }),
    )

    const markDoneButtons = screen.getAllByRole('button', { name: /mark done/i })
    fireEvent.click(markDoneButtons[0])

    await waitFor(() => {
      expect(globalThis.fetch).toHaveBeenNthCalledWith(
        2,
        expect.stringContaining('/api/analytics/tasks/2/complete'),
        expect.objectContaining({
          method: 'PATCH',
          headers: expect.objectContaining({
            Authorization: 'Bearer test-jwt-token',
          }),
        }),
      )
    })

    await waitFor(() => {
      expect(screen.queryByText('Essay Draft')).not.toBeInTheDocument()
    })
  })

  it('enforces scoped course_id on fetch and filters out out-of-scope tasks', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => [sampleTasks[0], sampleTasks[1]],
    })

    render(<AssignmentDashboard token="test-jwt-token" courseId=" CS301 " />)

    expect(await screen.findByText('Lab 3: Sorting')).toBeInTheDocument()
    expect(screen.queryByText('Essay Draft')).not.toBeInTheDocument()

    expect(globalThis.fetch).toHaveBeenCalledWith(
      expect.stringContaining('/api/analytics/tasks?open_only=true&course_id=CS301'),
      expect.any(Object),
    )

    const courseInput = screen.getByLabelText(/course/i)
    expect(courseInput).toHaveAttribute('readonly')
  })

  it('rejects malformed courseId without calling fetch', async () => {
    render(<AssignmentDashboard token="test-jwt-token" courseId="CS301; DROP TABLE" />)

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(HEBREW_SCOPE_ERROR)
    expect(globalThis.fetch).not.toHaveBeenCalled()
  })

  it('blocks creating a task for a course outside the active scope', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: true,
      json: async () => [],
    })

    render(<AssignmentDashboard token="test-jwt-token" courseId="CS301" />)
    await screen.findByText(/no open assignments/i)

    const courseInput = screen.getByLabelText(/course/i)
    courseInput.removeAttribute('readonly')
    fireEvent.change(courseInput, { target: { value: 'CS101' } })
    fireEvent.change(screen.getByLabelText(/title/i), {
      target: { value: 'Out of Scope Lab' },
    })
    fireEvent.click(screen.getByRole('button', { name: /add task/i }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(HEBREW_SCOPE_ERROR)
    expect(globalThis.fetch).toHaveBeenCalledTimes(1)
  })

  it('creates a new task via POST and displays it in the list', async () => {
    const createdTask = {
      id: 99,
      title: 'Lab 4: Graphs',
      course_id: 'CS301',
      status: 'pending',
      due_date: '2026-12-25T10:00:00.000Z',
    }

    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => createdTask,
      })

    render(<AssignmentDashboard token="test-jwt-token" />)

    await screen.findByText(/no open assignments/i)

    fireEvent.change(screen.getByLabelText(/title/i), {
      target: { value: 'Lab 4: Graphs' },
    })
    fireEvent.change(screen.getByLabelText(/course/i), {
      target: { value: 'CS301' },
    })
    fireEvent.click(screen.getByRole('button', { name: /add task/i }))

    await waitFor(() => {
      expect(globalThis.fetch).toHaveBeenNthCalledWith(
        2,
        expect.stringContaining('/api/analytics/tasks'),
        expect.objectContaining({
          method: 'POST',
          headers: expect.objectContaining({
            Authorization: 'Bearer test-jwt-token',
            'Content-Type': 'application/json',
          }),
          body: expect.stringContaining('"title":"Lab 4: Graphs"'),
        }),
      )
    })

    expect(await screen.findByText('Lab 4: Graphs')).toBeInTheDocument()
  })

  it('displays an error alert when fetching tasks fails', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: false,
      status: 401,
      json: async () => ({ detail: 'Unauthorized' }),
    })

    render(<AssignmentDashboard token="bad-token" />)

    expect(await screen.findByRole('alert')).toHaveTextContent(HEBREW_LOAD_ERROR)
  })

  it('shows only Hebrew error when server returns detail', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: false,
      status: 500,
      json: async () => ({ detail: 'Supabase request failed' }),
    })

    render(<AssignmentDashboard token="test-jwt-token" />)

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(HEBREW_LOAD_ERROR)
    expect(alert.textContent).not.toMatch(/Supabase|Failed/i)
  })

  it('shows only Hebrew error on network failure', async () => {
    globalThis.fetch.mockRejectedValueOnce(new TypeError('Failed to fetch'))

    render(<AssignmentDashboard token="test-jwt-token" />)

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(HEBREW_LOAD_ERROR)
    expect(alert.textContent).not.toMatch(/Failed to fetch/i)
  })

  it('shows only Hebrew error on non-JSON response', async () => {
    globalThis.fetch.mockResolvedValueOnce({
      ok: false,
      status: 502,
      json: async () => {
        throw new SyntaxError('Unexpected token < in JSON')
      },
    })

    render(<AssignmentDashboard token="test-jwt-token" />)

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(HEBREW_LOAD_ERROR)
    expect(alert.textContent).not.toMatch(/Unexpected token|JSON/i)
  })

  it('shows only Hebrew error when creating a task fails', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: false,
        status: 500,
        json: async () => ({ detail: 'Postgres constraint violation' }),
      })

    render(<AssignmentDashboard token="test-jwt-token" />)
    await screen.findByText(/no open assignments/i)

    fireEvent.change(screen.getByLabelText(/title/i), {
      target: { value: 'Lab 5: DP' },
    })
    fireEvent.change(screen.getByLabelText(/course/i), {
      target: { value: 'CS301' },
    })
    fireEvent.click(screen.getByRole('button', { name: /add task/i }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(HEBREW_CREATE_ERROR)
    expect(alert.textContent).not.toMatch(/Postgres|constraint/i)
  })

  it('shows only Hebrew error when completing a task fails', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [sampleTasks[0]],
      })
      .mockResolvedValueOnce({
        ok: false,
        status: 500,
        json: async () => ({ detail: 'PATCH failed' }),
      })

    render(<AssignmentDashboard token="test-jwt-token" />)
    await screen.findByText('Lab 3: Sorting')

    fireEvent.click(screen.getByRole('button', { name: /mark done/i }))

    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent(HEBREW_COMPLETE_ERROR)
    expect(alert.textContent).not.toMatch(/PATCH/i)
  })
})