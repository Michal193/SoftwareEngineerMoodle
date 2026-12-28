// AB#287: targeted design integration checks, run in the existing node test suite.
import test, { before, after, afterEach } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { fileURLToPath, pathToFileURL } from 'node:url'
import { build } from 'esbuild'
import React from 'react'
import TestRenderer, { act } from 'react-test-renderer'

let components, directory, renderer
const originalFetch = globalThis.fetch
const session = role => ({ access_token: 'fixture-token', user: { role, id: 'fixture' } })
const reply = (status, data) => ({ status, ok: status >= 200 && status < 300, json: async () => data })

before(async () => {
  directory = await mkdtemp(new URL('../node_modules/.moodle-design-tests-', import.meta.url))
  const filename = directory + '/design.mjs'
  await build({
    stdin: {
      contents: `
        export { default as PageDock } from './src/components/PageDock.jsx'
        export { default as StatusMessage } from './src/components/StatusMessage.jsx'
        export { ROLE_DASHBOARDS } from './src/features/core/RoleDashboard.jsx'
        export { SCREEN_ROLES } from './src/features/core/ProtectedRoute.jsx'
        export { default as CourseAssignmentsSection } from './src/features/courses/CourseAssignmentsSection.jsx'
        export { default as CoursesWorkspace } from './src/features/courses/CoursesWorkspace.jsx'
        export { default as AssignmentList } from './src/features/analytics/AssignmentList.jsx'
        export { default as GradeDashboard } from './src/features/analytics/GradeDashboard.jsx'
        export { publishAssignment } from './src/features/courses/assignmentsApi.js'
      `,
      resolveDir: fileURLToPath(new URL('..', import.meta.url)),
    },
    outfile: filename, bundle: true, platform: 'node', format: 'esm',
    jsx: 'automatic', external: ['react', 'react/jsx-runtime'],
    define: { 'import.meta.env': '{}' },
  })
  components = await import(pathToFileURL(filename))
})
afterEach(async () => {
  if (renderer) await act(async () => renderer.unmount())
  renderer = null
  globalThis.fetch = originalFetch
})
after(async () => { if (directory) await rm(directory, { recursive: true, force: true }) })
async function mount(Component, props) {
  await act(async () => { renderer = TestRenderer.create(React.createElement(Component, props)) })
}
function textOf(node) {
  return node.children.map(child => typeof child === 'string' ? child : textOf(child)).join('')
}
function buttons() { return renderer.root.findAllByType('button') }

for (const role of ['student', 'lecturer', 'teaching_assistant', 'admin']) {
  test('role dock uses only its permitted routes: ' + role, async () => {
    const { PageDock, ROLE_DASHBOARDS, SCREEN_ROLES } = components
    const pages = [['login', 'עמוד הבית'], ...ROLE_DASHBOARDS[role].items]
    const selected = []
    await mount(PageDock, { pages, activePage: 'login', onNavigate: id => selected.push(id) })
    assert.equal(renderer.root.findByType('nav').props['aria-label'], 'ניווט ראשי')
    assert.equal(buttons().length, pages.length)
    assert.equal(buttons().filter(b => b.props['aria-current'] === 'page').length, 1)
    for (const [id] of pages) assert.ok(!SCREEN_ROLES[id] || SCREEN_ROLES[id].includes(role), id)
    await act(async () => buttons()[1].props.onClick())
    assert.deepEqual(selected, [pages[1][0]])
  })

  test('course assignment publishing checks account and course staff roles: ' + role, async () => {
    globalThis.fetch = async url => reply(200, url.endsWith('/mine') ? [{ id: 'course-1', title: 'קורס', role }] : [])
    await mount(components.CourseAssignmentsSection, { session: session(role) })
    assert.equal(renderer.root.findAllByProps({ id: 'course-role' }).length, 0)
    assert.equal(buttons().some(b => textOf(b) === 'פרסום מטלה'), ['lecturer', 'teaching_assistant'].includes(role))
  })

  test('course editing checks account and course staff roles: ' + role, async () => {
    globalThis.fetch = async url => reply(200, url.endsWith('/mine') ? [{ id: 'course-1', title: 'קורס', role }] : [])
    await mount(components.CoursesWorkspace, { session: session(role) })
    assert.equal(buttons().some(b => textOf(b) === 'מצב מרצה'), false)
    assert.equal(buttons().some(b => textOf(b) === 'צור נושא'), ['lecturer', 'teaching_assistant'].includes(role))
  })
}

test('status messages announce error and empty data, and retry remains operable', async () => {
  let retried = 0
  await mount(components.StatusMessage, { tone: 'error', children: 'שגיאה', onRetry: () => retried++ })
  assert.equal(textOf(renderer.root.findByProps({ role: 'alert' })), 'שגיאה')
  await act(async () => buttons()[0].props.onClick())
  assert.equal(retried, 1)
  await act(async () => renderer.update(React.createElement(components.StatusMessage, { tone: 'empty' }, 'אין נתונים')))
  assert.equal(textOf(renderer.root.findByProps({ role: 'status' })), 'אין נתונים')
})

test('assignment publication sends the token and never reports a temporary local success on 503', async () => {
  const payload = { title: 'מטלה', instructions: 'הנחיות', due_date: '2027-01-01T00:00:00Z' }
  globalThis.fetch = async (url, opts) => {
    assert.match(url, /\/api\/courses\/course-1\/assignments$/)
    assert.equal(opts.headers.Authorization, 'Bearer fixture-token')
    assert.equal(opts.method, 'POST')
    assert.equal(JSON.parse(opts.body).title, payload.title)
    return reply(503, { detail: 'Authentication provider unavailable' })
  }
  await assert.rejects(components.publishAssignment('course-1', payload, 'fixture-token'), /השירות אינו זמין כרגע/)
})

test('open tasks show Hebrew status and action labels, and exclude completed tasks', async () => {
  await mount(components.AssignmentList, { tasks: [
    { id: 1, title: 'מטלה פתוחה', course_id: 'CS1', status: 'pending' },
    { id: 2, title: 'מטלה גמורה', course_id: 'CS1', status: 'completed' },
  ], onComplete() {} })
  const allText = textOf(renderer.root.findByType('ul'))
  assert.match(allText, /מצב: ממתינה/)
  assert.match(allText, /סימון כהושלם/)
  assert.doesNotMatch(allText, /מטלה גמורה/)
})

test('open tasks are grouped by deadline color with independent rows and sorted within each row', async () => {
  const now = Date.now()
  const date = hours => new Date(now + hours * 60 * 60 * 1000).toISOString()
  await mount(components.AssignmentList, { tasks: [
    { id: 1, title: 'Later', course_id: 'CS1', status: 'pending', due_date: date(96) },
    { id: 2, title: 'Soon', course_id: 'CS1', status: 'pending', due_date: date(24) },
    { id: 3, title: 'Overdue recent', course_id: 'CS1', status: 'pending', due_date: date(-3) },
    { id: 4, title: 'Overdue earlier', course_id: 'CS1', status: 'pending', due_date: date(-72) },
    { id: 5, title: 'No date', course_id: 'CS1', status: 'pending' },
    { id: 6, title: 'Completed', course_id: 'CS1', status: 'completed', due_date: date(-1) },
  ], onComplete() {} })
  const groups = () => renderer.root.findAllByType('ul')
  const titles = group => group.findAllByType('strong').map(textOf)
  assert.deepEqual(groups().map(g => g.props['data-deadline-group']), ['overdue', 'approaching', 'normal'])
  assert.deepEqual(groups().map(titles), [['Overdue earlier', 'Overdue recent'], ['Soon'], ['Later', 'No date']])
  for (const group of groups()) {
    assert.ok(group.findAllByType('article').every(card => card.props['data-deadline'] === group.props['data-deadline-group']))
  }
  await act(async () => renderer.root.findByProps({ 'aria-label': 'מיון יורד' }).props.onClick())
  assert.deepEqual(groups().map(titles), [['Overdue recent', 'Overdue earlier'], ['Soon'], ['No date', 'Later']])
})

test('grade view exposes its chart scores as readable text; not a fabricated academic standing', async () => {
  await mount(components.GradeDashboard, { overallAverage: 91, gradedCount: 1, courseGrades: [
    { id: 'CS1', name: 'אלגוריתמים', average: 91 },
  ] })
  const chart = renderer.root.findByProps({ 'aria-label': 'תרשים ממוצעי ציונים לפי קורס' })
  assert.equal(chart.props.role, 'group')
  assert.match(textOf(chart), /91%/)
  assert.doesNotMatch(textOf(renderer.root.findByType('section')), /Dean's List/)
})
