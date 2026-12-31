import { fireEvent, render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import CourseMaterialsList from './CourseMaterialsList.jsx'

const topic = { id: 'topic-1', course_id: 'course-1', title: 'שבוע 1: מבוא' }
const FILE_URL = 'https://storage.example.test/signed?token=abc'

function material(id, title, topicId) {
  return {
    id, course_id: 'course-1', topic_id: topicId, title, file_name: `${id}.pdf`, file_url: '',
    created_at: '2026-12-01T14:30:00Z',
  }
}

function mockApi({ materials = [], download, file, courses } = {}) {
  vi.stubGlobal('fetch', vi.fn(async url => {
    if (url === FILE_URL) return file ? file() : new Response('file content')
    if (url.endsWith('/mine')) {
      return Response.json(courses ?? [
        { id: 'course-1', title: 'הנדסת תוכנה', role: 'student' },
        { id: 'course-2', title: 'קורס שאני מתרגלת', role: 'teaching_assistant' },
      ])
    }
    if (url.endsWith('/topics')) return Response.json([topic])
    if (url.endsWith('/materials')) return Response.json(materials)
    return download ? download() : Response.json({ download_url: FILE_URL, file_name: 'lecture.pdf', expires_in: 300 })
  }))
}

const openAndDownload = async () => {
  render(<CourseMaterialsList accessToken="my-token" />)
  fireEvent.click(await screen.findByRole('button', { name: /^הורדה/ }))
}

beforeEach(() => {
  vi.stubGlobal('URL', Object.assign(URL, { createObjectURL: vi.fn(() => 'blob:x'), revokeObjectURL: vi.fn() }))
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
})
afterEach(() => {
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe('CourseMaterialsList', () => {
  it('shows materials by topic, and materials without a topic in their own group', async () => {
    mockApi({ materials: [material('m1', 'קובץ משויך', topic.id), material('m2', 'קובץ ללא נושא', null)] })
    render(<CourseMaterialsList accessToken="my-token" />)

    const byTopic = await screen.findByRole('heading', { name: topic.title })
    const withoutTopic = screen.getByRole('heading', { name: 'חומרי לימוד ללא נושא' })
    expect(within(byTopic.parentElement).getByText('קובץ משויך')).toBeVisible()
    expect(within(withoutTopic.parentElement).getByText('קובץ ללא נושא')).toBeVisible()
  })

  it('offers only courses in which the user is a student', async () => {
    mockApi({ materials: [material('m1', 'קובץ', topic.id)] })
    render(<CourseMaterialsList accessToken="my-token" />)

    expect(await screen.findByRole('option', { name: 'הנדסת תוכנה' })).toBeInTheDocument()
    expect(screen.queryByRole('option', { name: 'קורס שאני מתרגלת' })).toBeNull()
  })

  it('downloads the file, and sends the login token only to the courses service', async () => {
    mockApi({ materials: [material('m1', 'קובץ', topic.id)] })
    await openAndDownload()

    expect(await screen.findByText('הקובץ lecture.pdf הורד.')).toBeVisible()
    expect(HTMLAnchorElement.prototype.click).toHaveBeenCalledOnce()
    for (const [url, options] of fetch.mock.calls) {
      expect(options.headers?.Authorization).toBe(url === FILE_URL ? undefined : 'Bearer my-token')
    }
  })

  it.each([
    ['no permission', { download: () => Response.json({ detail: 'x' }, { status: 403 }) }, 'אין לך הרשאה לבצע את הפעולה הזאת.'],
    ['expired link', { file: () => new Response('', { status: 400 }) }, 'הורדת הקובץ נכשלה. נסו שוב.'],
  ])('shows a clear message and saves nothing: %s', async (_name, answers, message) => {
    mockApi({ materials: [material('m1', 'קובץ', topic.id)], ...answers })
    await openAndDownload()

    expect(await screen.findByRole('alert')).toHaveTextContent(message)
    expect(HTMLAnchorElement.prototype.click).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: /^הורדה/ })).toBeEnabled()
  })

  it('says when there are no courses', async () => {
    mockApi({ courses: [] })
    render(<CourseMaterialsList accessToken="my-token" />)
    expect(await screen.findByText('עדיין אין קורסים שמשויכים אלייך.')).toBeVisible()
  })
})
