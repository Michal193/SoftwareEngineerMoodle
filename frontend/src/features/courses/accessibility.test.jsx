// AB#110: the student's course screens can be used with a screen reader:
// one main heading, no skipped heading levels, and a name for every control.
import { render, screen, within } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import CourseAssignmentsSection from './CourseAssignmentsSection.jsx'
import CourseMaterialsList from './course-materials/CourseMaterialsList.jsx'
import CoursesWorkspace from './CoursesWorkspace.jsx'

const DAY = 24 * 60 * 60 * 1000
let role

function answer(url) {
  if (url.endsWith('/mine')) return [{ id: 'SE1', title: 'הנדסת תוכנה', role }]
  if (url.endsWith('/topics')) return [{ id: 't1', title: 'מבוא' }]
  if (url.endsWith('/materials')) {
    return [
      { id: 'm1', title: 'הרצאה 1', file_name: 'a.pdf', topic_id: 't1', created_at: '2026-12-01', file_url: 'https://files.test/a' },
      { id: 'm2', title: 'תרגול 1', file_name: 'b.pdf', topic_id: null, created_at: '2026-12-01', file_url: null },
    ]
  }
  if (url.endsWith('/assignments')) {
    return [{
      id: 'a1', course_id: 'SE1', title: 'מטלה 1', instructions: 'קראו', guidelines_file_name: 'g.pdf',
      due_date: new Date(Date.now() + DAY).toISOString(),
    }]
  }
  return null // no submission yet
}

beforeEach(() => {
  role = 'student'
  vi.stubGlobal('fetch', vi.fn(async url => {
    const body = answer(String(url))
    return new Response(JSON.stringify(body ?? { detail: 'not found' }), {
      status: body ? 200 : 404, headers: { 'Content-Type': 'application/json' },
    })
  }))
})
afterEach(() => vi.unstubAllGlobals())

function expectAccessible(container) {
  const levels = [...container.querySelectorAll('h1, h2, h3, h4, h5, h6')].map(item => Number(item.tagName[1]))
  expect(levels[0]).toBe(1)
  expect(levels.filter(level => level === 1)).toHaveLength(1)
  levels.slice(1).forEach((level, index) => expect(level - levels[index]).toBeLessThanOrEqual(1))

  for (const type of ['button', 'link', 'combobox', 'textbox']) {
    for (const control of within(container).queryAllByRole(type)) expect(control).toHaveAccessibleName()
  }
}

it('topics and materials, as a student', async () => {
  const { container } = render(<CoursesWorkspace session={{ access_token: 't', user: { role: 'student' } }} />)
  expect(await screen.findByRole('link', { name: /הרצאה 1.*נפתח בלשונית חדשה/ })).toBeInTheDocument()
  expectAccessible(container)
})

it('topics and materials, as a lecturer', async () => {
  role = 'lecturer'
  const { container } = render(<CoursesWorkspace session={{ access_token: 't', user: { role: 'lecturer' } }} />)
  expect(await screen.findByRole('textbox', { name: 'שם הנושא' })).toBeInTheDocument()
  expect(screen.getByRole('combobox', { name: 'נושא עבור תרגול 1' })).toBeInTheDocument()
  expectAccessible(container)
})

it('every download button says which file it downloads', async () => {
  const { container } = render(<CourseMaterialsList accessToken="t" />)
  expect(await screen.findByRole('button', { name: 'הורדה של הרצאה 1' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'הורדה של תרגול 1' })).toBeInTheDocument()
  expectAccessible(container)
})

it('assignments: the file field is read together with the allowed formats', async () => {
  const { container } = render(<CourseAssignmentsSection session={{ access_token: 't', user: { role: 'student' } }} />)
  expect(await screen.findByLabelText('בחירת קובץ')).toHaveAccessibleDescription(/פורמטים מותרים/)
  expectAccessible(container)
})
