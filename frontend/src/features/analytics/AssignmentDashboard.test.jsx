// Tests for AssignmentList & AssignmentDashboard (task 120). Run with: npm test (inside frontend/)
import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import AssignmentDashboard from './AssignmentDashboard.jsx'
import AssignmentList from './AssignmentList.jsx'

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

const sampleCourses = [{ id: 'CS301', title: 'אלגוריתמים' }, { id: 'CS101', title: 'רשתות מחשבים' }]
const courseNames = new Map(sampleCourses.map(course => [course.id, course.title]))

describe('AssignmentList dynamic sorting', () => {
  it('filters out completed tasks and sorts open tasks by due date ascending by default', () => {
    render(<AssignmentList tasks={sampleTasks} courseNames={courseNames} onComplete={vi.fn()} />)

    expect(screen.queryByText('Completed Quiz')).not.toBeInTheDocument()

    const strongTitles = Array.from(document.querySelectorAll('li strong')).map((el) => el.textContent)
    expect(strongTitles).toEqual(['Essay Draft', 'Lab 3: Sorting'])
  })

  it('sorts dynamically by course and toggles direction', () => {
    render(<AssignmentList tasks={sampleTasks} courseNames={courseNames} onComplete={vi.fn()} />)

    const sortSelect = screen.getByLabelText(/מיון לפי/)
    fireEvent.change(sortSelect, { target: { value: 'course_id' } })

    let ordered = Array.from(document.querySelectorAll('li strong')).map((el) => el.textContent)
    expect(ordered).toEqual(['Lab 3: Sorting', 'Essay Draft'])

    const directionBtn = screen.getByRole('button', { name: /מיון יורד/ })
    fireEvent.click(directionBtn)

    ordered = Array.from(document.querySelectorAll('li strong')).map((el) => el.textContent)
    expect(ordered).toEqual(['Essay Draft', 'Lab 3: Sorting'])
  })

  it('sorts dynamically by status', () => {
    render(<AssignmentList tasks={sampleTasks} courseNames={courseNames} onComplete={vi.fn()} />)

    const sortSelect = screen.getByLabelText(/מיון לפי/)
    fireEvent.change(sortSelect, { target: { value: 'status' } })

    const ordered = Array.from(document.querySelectorAll('li strong')).map((el) => el.textContent)
    expect(ordered).toEqual(['Essay Draft', 'Lab 3: Sorting'])
  })
})

describe('AssignmentDashboard API integration', () => {
  beforeEach(() => {
    vi.stubGlobal('fetch', vi.fn())
  })

  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('fetches open tasks with Bearer token and completes a task via PATCH', async () => {
    globalThis.fetch
      .mockResolvedValueOnce({ ok: true, json: async () => sampleCourses })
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
    expect(screen.getByText('אלגוריתמים', { selector: 'span' })).toBeInTheDocument()
    expect(screen.queryByText('CS301')).not.toBeInTheDocument()
    expect(globalThis.fetch).toHaveBeenCalledWith(expect.stringContaining('/api/courses/student/courses'), expect.objectContaining({ headers: { Authorization: 'Bearer test-jwt-token' } }))

    expect(globalThis.fetch).toHaveBeenNthCalledWith(
      2,
      expect.stringContaining('/api/analytics/tasks?open_only=true'),
      expect.objectContaining({
        headers: expect.objectContaining({
          Authorization: 'Bearer test-jwt-token',
        }),
      }),
    )

    const markDoneButtons = screen.getAllByRole('button', { name: /סימון כהושלם/ })
    fireEvent.click(markDoneButtons[0])

    await waitFor(() => {
      expect(globalThis.fetch).toHaveBeenNthCalledWith(
        3,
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

  it('creates a new task via POST and displays it in the list', async () => {
    const createdTask = {
      id: 99,
      title: 'Lab 4: Graphs',
      course_id: 'CS301',
      status: 'pending',
      due_date: '2026-12-25T10:00:00.000Z',
    }

    globalThis.fetch
      .mockResolvedValueOnce({ ok: true, json: async () => sampleCourses })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => [],
      })
      .mockResolvedValueOnce({
        ok: true,
        json: async () => createdTask,
      })

    render(<AssignmentDashboard token="test-jwt-token" />)

    await screen.findByText(/אין משימות פתוחות/)
    await screen.findByRole('option', { name: 'אלגוריתמים' })
    expect(screen.getByRole('button', { name: 'הוספת משימה' })).toBeDisabled()

    fireEvent.change(screen.getByLabelText(/כותרת/), {
      target: { value: 'Lab 4: Graphs' },
    })
    fireEvent.change(screen.getByLabelText(/קורס/), {
      target: { value: 'CS301' },
    })
    fireEvent.click(screen.getByRole('button', { name: /הוספת משימה/ }))

    await waitFor(() => {
      expect(globalThis.fetch).toHaveBeenNthCalledWith(
        3,
        expect.stringContaining('/api/analytics/tasks'),
        expect.objectContaining({
          method: 'POST',
          headers: expect.objectContaining({
            Authorization: 'Bearer test-jwt-token',
            'Content-Type': 'application/json',
          }),
          body: JSON.stringify({ title: 'Lab 4: Graphs', course_id: 'CS301', status: 'pending' }),
        }),
      )
    })

    expect(await screen.findByText('Lab 4: Graphs')).toBeInTheDocument()
    expect(screen.getByText('אלגוריתמים', { selector: 'span' })).toBeInTheDocument()
  })

  it('displays an error alert when fetching tasks fails', async () => {
    globalThis.fetch.mockResolvedValueOnce({ ok: true, json: async () => sampleCourses }).mockResolvedValueOnce({
      ok: false,
      status: 401,
      json: async () => ({ detail: 'Unauthorized' }),
    })

    render(<AssignmentDashboard token="bad-token" />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Unauthorized')
  })

  it.each([false, true])('keeps existing tasks visible but disables creation when course catalog fails or is empty (%s)', async (failed) => {
    globalThis.fetch.mockResolvedValueOnce({ ok: !failed, json: async () => [] })
      .mockResolvedValueOnce({ ok: true, json: async () => [sampleTasks[0]] })
    render(<AssignmentDashboard token="test-jwt-token" />)
    expect(await screen.findByText('Lab 3: Sorting')).toBeInTheDocument()
    expect(screen.getByText('קורס לא זמין')).toBeInTheDocument()
    expect(screen.queryByText('CS301')).not.toBeInTheDocument()
    expect(screen.getByRole('combobox', { name: 'קורס', exact: true })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'הוספת משימה' })).toBeDisabled()
    expect(screen.getByText(failed ? /לא ניתן לטעון את הקורסים/ : /אין קורסים רשומים/)).toBeInTheDocument()
  })
})