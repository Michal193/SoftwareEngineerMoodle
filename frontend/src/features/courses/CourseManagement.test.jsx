import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import CourseManagement from './CourseManagement.jsx'

const session = { access_token: 'admin-token', user: { id: 'admin-1', role: 'admin' } }
const dana = { id: 'l1', name: 'דנה לוי', email: 'dana@example.test' }
const ruth = { id: 'l2', name: 'רות כהן', email: 'ruth@example.test' }
const intro = { id: 'c1', title: 'מבוא', lecturers: [{ id: 'l3', name: 'יעל דיין', active: false }] }
const json = (body, status = 200) => new Response(JSON.stringify(body), { status })

let server
beforeEach(() => {
  server = { lecturers: [dana, ruth], courses: [intro], save: () => json({ id: 'c9' }, 201), saves: [] }
  vi.stubGlobal('fetch', vi.fn(async (url, options) => {
    expect(options.headers.Authorization).toBe('Bearer admin-token')
    if (options.method !== 'GET') {
      server.saves.push({ url, method: options.method, body: JSON.parse(options.body) })
      return server.save()
    }
    return json(url.endsWith('/lecturers') ? server.lecturers : server.courses)
  }))
})
afterEach(() => vi.unstubAllGlobals())

const saveButton = () => screen.getByRole('button', { name: 'שמירה' })
const choose = id => fireEvent.change(screen.getByLabelText('מרצה'), { target: { value: id } })
const type = title => fireEvent.change(screen.getByLabelText('שם הקורס'), { target: { value: title } })
async function open(props = {}) {
  render(<CourseManagement session={session} {...props} />)
  await screen.findByLabelText('מרצה')
}

it('offers only active lecturers and creates a course', async () => {
  await open()
  const options = within(screen.getByLabelText('מרצה')).getAllByRole('option').map(o => o.textContent)
  expect(options).toEqual(['בחירת מרצה', 'דנה לוי – dana@example.test', 'רות כהן – ruth@example.test'])
  expect(saveButton()).toBeDisabled()
  type('  אלגוריתמים '); choose('l1')
  const form = saveButton().closest('form')
  fireEvent.submit(form); fireEvent.submit(form) // a double click sends one request
  expect(await screen.findByRole('status')).toHaveTextContent('הקורס נוצר')
  expect(server.saves).toEqual([{ url: expect.stringMatching(/\/admin\/courses$/), method: 'POST',
    body: { title: 'אלגוריתמים', lecturer_id: 'l1' } }])
})

it('blocks saving a course with an inactive lecturer until an active one is chosen', async () => {
  await open()
  expect(screen.getByRole('table')).toHaveTextContent('יעל דיין (לא פעיל)')
  fireEvent.click(screen.getByRole('button', { name: 'עריכת מבוא' }))
  expect(screen.getByRole('alert')).toHaveTextContent('המרצה שנבחר אינו פעיל ולא ניתן לשבץ אותו לקורס')
  expect(saveButton()).toBeDisabled()
  choose('l2')
  expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  expect(saveButton()).toBeEnabled()
  fireEvent.click(saveButton())
  expect(await screen.findByRole('status')).toHaveTextContent('הקורס עודכן')
  expect(server.saves[0]).toMatchObject({ method: 'PUT', body: { title: 'מבוא', lecturer_id: 'l2' } })
})

it('refreshes the list when the lecturer became inactive while the form was open', async () => {
  await open()
  type('אלגוריתמים'); choose('l1')
  server.save = () => { server.lecturers = [ruth]; return json({ detail: { code: 'LECTURER_INACTIVE', message: 'x' } }, 409) }
  fireEvent.click(saveButton())
  expect(await screen.findByText('דנה לוי (לא פעיל)')).toBeInTheDocument()
  expect(screen.getAllByRole('alert')).toHaveLength(1)
  expect(screen.getByLabelText('שם הקורס')).toHaveValue('אלגוריתמים')
  await waitFor(() => expect(screen.getByLabelText('שם הקורס')).toBeEnabled())
  expect(saveButton()).toBeDisabled()
})

it('does not edit a course that has several lecturers', async () => {
  server.courses = [{ ...intro, lecturers: [{ ...dana, active: true }, { ...ruth, active: true }] }]
  await open()
  expect(screen.getByRole('button', { name: 'עריכת מבוא' })).toBeDisabled()
})

it('keeps the form after a server failure and does not claim success', async () => {
  server.save = () => { throw new Error('private') }
  await open()
  type('אלגוריתמים'); choose('l1')
  fireEvent.click(saveButton())
  expect(await screen.findByRole('alert')).toHaveTextContent('לא התקבל אישור שהקורס נשמר')
  expect(screen.queryByRole('status')).not.toBeInTheDocument()
  expect(screen.getByLabelText('שם הקורס')).toHaveValue('אלגוריתמים')
})

it('ends an expired session', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => json({}, 401)))
  const onSessionExpired = vi.fn()
  render(<CourseManagement session={session} onSessionExpired={onSessionExpired} />)
  await waitFor(() => expect(onSessionExpired).toHaveBeenCalled())
})
