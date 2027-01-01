// Isolated component tests: fetch is replaced here only; production has no mock mode.
import test, { before, after, afterEach } from 'node:test'
import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { build } from 'esbuild'
import { pathToFileURL, fileURLToPath } from 'node:url'
import React from 'react'
import TestRenderer, { act } from 'react-test-renderer'

let LoginForm, RegisterForm, ProfileForm, directory, renderer
const originalFetch = globalThis.fetch
const event = () => ({ preventDefault() {} })
const reply = (status, data) => ({ status, ok: status >= 200 && status < 300, json: async () => data })
const session = { access_token: 'test-only-token', token_type: 'bearer', expires_in: 3600,
  user: { id: 'test-id', username: 'test', role: 'student' } }
const profile = { full_name: 'Test User', national_id: 'test-only-id', academic_email: 'test@example.invalid', mobile: '0501234567' }
function deferred() {
  let resolve
  const promise = new Promise(done => { resolve = done })
  return { promise, resolve }
}

before(async () => {
  directory = await mkdtemp(new URL('../node_modules/.moodle-component-tests-', import.meta.url))
  const filename = `${directory}/components.mjs`
  await build({
    stdin: {
      contents: `export {default as LoginForm} from './src/features/auth/LoginForm.jsx';
        export {default as RegisterForm} from './src/features/auth/RegisterForm.jsx';
        export {default as ProfileForm} from './src/features/profile/ProfileForm.jsx';`,
      resolveDir: fileURLToPath(new URL('..', import.meta.url)),
    },
    outfile: filename, bundle: true, platform: 'node', format: 'esm', jsx: 'automatic',
    external: ['react', 'react/jsx-runtime'], define: { 'import.meta.env': '{}' },
  })
  ;({ LoginForm, RegisterForm, ProfileForm } = await import(pathToFileURL(filename)))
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
async function change(id, value) {
  await act(async () => renderer.root.findByProps({ id }).props.onChange({ target: { value } }))
}
async function loginInputs() { await change('username', 'test'); await change('password', 'test-password') }
async function registrationInputs(password = 'testing123') {
  await change('first-name', 'Test'); await change('last-name', 'User'); await change('national-id', '012345678'); await change('register-email', 'test@example.invalid'); await change('register-password', password)
}

test('login double submit sends exactly one request while pending', async () => {
  const wait = deferred()
  let calls = 0, successes = 0, first, second
  globalThis.fetch = () => { calls++; return wait.promise }
  await mount(LoginForm, { onLogin: () => successes++ })
  await loginInputs()
  const submit = renderer.root.findByType('form').props.onSubmit
  await act(async () => { first = submit(event()); second = submit(event()) })
  assert.equal(calls, 1)
  assert.equal(renderer.root.findByType('fieldset').props.disabled, true)
  await act(async () => { wait.resolve(reply(200, session)); await Promise.all([first, second]) })
  assert.equal(successes, 1)
})

test('leaving login cancels request and ignores a late success', async () => {
  const wait = deferred()
  let signal, successes = 0, submission
  globalThis.fetch = (url, options) => { signal = options.signal; return wait.promise }
  await mount(LoginForm, { onLogin: () => successes++ })
  await loginInputs()
  await act(async () => { submission = renderer.root.findByType('form').props.onSubmit(event()) })
  await act(async () => renderer.unmount())
  renderer = null
  assert.equal(signal.aborted, true)
  await act(async () => { wait.resolve(reply(200, session)); await submission })
  assert.equal(successes, 0)
})

test('login network failure clears password and displays safe error', async () => {
  globalThis.fetch = async () => { throw new Error('private diagnostic') }
  await mount(LoginForm, { onLogin: () => assert.fail('Must not succeed') })
  await loginInputs()
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.equal(renderer.root.findByProps({ id: 'password' }).props.value, '')
  assert.match(renderer.root.findByProps({ role: 'alert' }).children.join(''), /אינו זמין/)
  assert.equal(renderer.root.findByType('fieldset').props.disabled, false)
})

test('registration weak password is rejected before any network call', async () => {
  globalThis.fetch = () => assert.fail('Weak password reached provider')
  await mount(RegisterForm, { onRegistered: () => assert.fail('Must not succeed') })
  await registrationInputs('abcdefgh')
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.match(renderer.root.findByProps({ role: 'alert' }).children.join(''), /אותיות ומספרים/)
})

test('registration duplicate submit is prevented and acceptance callback called once', async () => {
  const wait = deferred()
  let calls = 0, first, second, successes = 0
  globalThis.fetch = () => { calls++; return wait.promise }
  await mount(RegisterForm, { onRegistered: () => successes++ })
  await registrationInputs()
  const submit = renderer.root.findByType('form').props.onSubmit
  await act(async () => { first = submit(event()); second = submit(event()) })
  assert.equal(calls, 1)
  await act(async () => { wait.resolve(reply(202, { status: 'accepted' })); await Promise.all([first, second]) })
  assert.equal(successes, 1)
})

test('leaving registration prevents late navigation to login', async () => {
  const wait = deferred()
  let submission, successes = 0, signal
  globalThis.fetch = (url, options) => { signal = options.signal; return wait.promise }
  await mount(RegisterForm, { onRegistered: () => successes++ })
  await registrationInputs()
  await act(async () => { submission = renderer.root.findByType('form').props.onSubmit(event()) })
  await act(async () => renderer.unmount()); renderer = null
  assert.equal(signal.aborted, true)
  await act(async () => { wait.resolve(reply(202, { status: 'accepted' })); await submission })
  assert.equal(successes, 0)
})

test('profile displays protected fields read-only and submits only mobile', async () => {
  let saved
  globalThis.fetch = async (url, options) => {
    if (options.method === 'PATCH') { saved = JSON.parse(options.body); return reply(200, { ...profile, mobile: saved.mobile }) }
    return reply(200, profile)
  }
  await mount(ProfileForm, { session, onSessionExpired: () => {} })
  for (const id of ['profile-name', 'profile-national-id', 'profile-email']) assert.equal(renderer.root.findByProps({ id }).props.readOnly, true)
  await change('profile-mobile', '0507654321')
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.deepEqual(saved, { mobile: '0507654321' })
  assert.match(renderer.root.findByProps({ role: 'status' }).children.join(''), /נשמר בהצלחה/)
})

test('profile save failure retains input and never displays success', async () => {
  globalThis.fetch = async (url, options) => reply(options.method === 'PATCH' ? 503 : 200, profile)
  await mount(ProfileForm, { session, onSessionExpired: () => {} })
  await change('profile-mobile', '0507654321')
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.equal(renderer.root.findByProps({ id: 'profile-mobile' }).props.value, '0507654321')
  assert.equal(renderer.root.findAllByProps({ role: 'status' }).length, 0)
  assert.equal(renderer.root.findAllByProps({ role: 'alert' }).length, 1)
})

test('profile duplicate saves are prevented within the same event batch', async () => {
  const wait = deferred()
  let count = 0, first, second
  globalThis.fetch = async (url, options) => {
    if (options.method !== 'PATCH') return reply(200, profile)
    count++
    return wait.promise
  }
  await mount(ProfileForm, { session, onSessionExpired: () => {} })
  const save = renderer.root.findByType('form').props.onSubmit
  await act(async () => { first = save(event()); second = save(event()) })
  await act(async () => { wait.resolve(reply(200, profile)); await Promise.all([first, second]) })
  assert.equal(count, 1)
})

test('expired session invokes logout instead of rendering a profile', async () => {
  let expired = 0
  globalThis.fetch = async () => reply(401, {})
  await mount(ProfileForm, { session, onSessionExpired: () => expired++ })
  assert.equal(expired, 1)
  assert.equal(renderer.root.findAllByType('form').length, 0)
})

const deactivated = () => reply(403, { detail: { code: 'ACCOUNT_INACTIVE' } })

test('AB#215: a deactivated account is signed out when the profile loads', async () => {
  let expired = 0
  globalThis.fetch = async () => deactivated()
  await mount(ProfileForm, { session, onSessionExpired: () => expired++ })
  assert.equal(expired, 1)
  assert.equal(renderer.root.findAllByType('form').length, 0)
})

test('AB#215: a deactivated account is signed out when the profile is saved', async () => {
  let expired = 0
  globalThis.fetch = async (url, options) => options.method === 'PATCH' ? deactivated() : reply(200, profile)
  await mount(ProfileForm, { session, onSessionExpired: () => expired++ })
  assert.equal(expired, 0)
  await change('profile-mobile', '0507654321')
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.equal(expired, 1)
})

test('AB#215: a deactivated account is signed out when 2FA is changed in the profile', async () => {
  let expired = 0
  globalThis.fetch = async url => url.includes('/2fa/') ? deactivated() : reply(200, { ...profile, is_2fa_enabled: true })
  await mount(ProfileForm, { session, onSessionExpired: () => expired++ })
  await act(async () => renderer.root.findByProps({ role: 'switch' }).props.onClick())
  assert.equal(expired, 1)
})

test('leaving profile during save aborts the request and ignores late completion', async () => {
  const wait = deferred()
  let submission, signal, expired = 0
  globalThis.fetch = async (url, options) => {
    if (options.method === 'PATCH') { signal = options.signal; return wait.promise }
    return reply(200, profile)
  }
  await mount(ProfileForm, { session, onSessionExpired: () => expired++ })
  await change('profile-mobile', '0507654321')
  await act(async () => { submission = renderer.root.findByType('form').props.onSubmit(event()) })
  await act(async () => renderer.unmount()); renderer = null
  assert.equal(signal.aborted, true)
  await act(async () => { wait.resolve(reply(401, {})); await submission })
  assert.equal(expired, 0)
})

test('registered email shows the conflict on the form and allows correcting the email', async () => {
  let success = 0
  globalThis.fetch = async () => reply(409, { detail: 'כתובת האימייל כבר רשומה במערכת. נסי להתחבר.' })
  await mount(RegisterForm, { onRegistered: () => success++ })
  await registrationInputs()
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  const alert = renderer.root.findByProps({ role: 'alert' })
  const email = renderer.root.findByProps({ id: 'register-email' })
  assert.equal(alert.children.join(''), 'כתובת האימייל כבר רשומה במערכת. נסי להתחבר.')
  assert.equal(email.props['aria-invalid'], true)
  assert.equal(email.props['aria-describedby'], alert.props.id)
  assert.equal(renderer.root.findByProps({ id: 'register-password' }).props.value, '')
  assert.equal(success, 0)
  await change('register-email', 'other@example.invalid')
  assert.equal(email.props['aria-invalid'], undefined)
  assert.equal(renderer.root.findAllByProps({ role: 'alert' }).length, 0)
  globalThis.fetch = async () => reply(202, { status: 'accepted' })
  await change('register-password', 'retry1234')
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.equal(success, 1)
})

test('registration network error permits retry and clears the password', async () => {
  let success = 0
  globalThis.fetch = async () => { throw new Error('private upstream failure') }
  await mount(RegisterForm, { onRegistered: () => success++ })
  await registrationInputs()
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.equal(renderer.root.findByProps({ id: 'register-password' }).props.value, '')
  assert.equal(renderer.root.findByType('fieldset').props.disabled, false)
  assert.match(renderer.root.findByProps({ role: 'alert' }).children.join(''), /אינו זמין/)
  globalThis.fetch = async () => reply(202, { status: 'accepted' })
  await change('register-password', 'retry1234')
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.equal(success, 1)
})

test('registration cannot submit with missing national id', async () => {
  globalThis.fetch = () => assert.fail('Missing ID reached server')
  await mount(RegisterForm, { onRegistered: () => assert.fail('Must not succeed') })
  await registrationInputs()
  await change('national-id', '')
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.equal(renderer.root.findAllByProps({ role: 'alert' }).length, 1)
})

test('profile initial load failure can be retried without leaving screen', async () => {
  let calls = 0
  globalThis.fetch = async () => ++calls === 1 ? reply(503, {}) : reply(200, profile)
  await mount(ProfileForm, { session, onSessionExpired: () => {} })
  assert.equal(renderer.root.findAllByType('form').length, 0)
  await act(async () => renderer.root.findByType('button').props.onClick())
  assert.equal(calls, 2)
  assert.equal(renderer.root.findByProps({ id: 'profile-mobile' }).props.value, profile.mobile)
  assert.equal(renderer.root.findAllByProps({ role: 'alert' }).length, 0)
})

test('editing mobile after saving clears previous success notice', async () => {
  globalThis.fetch = async () => reply(200, profile)
  await mount(ProfileForm, { session, onSessionExpired: () => {} })
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.match(renderer.root.findByProps({ role: 'status' }).children.join(''), /נשמר בהצלחה/)
  await change('profile-mobile', '0509999999')
  assert.equal(renderer.root.findAllByProps({ role: 'status' }).length, 0)
})

for (const [id, value, message] of [
  ['first-name', '   ', /שם פרטי ושם משפחה/],
  ['last-name', 'x'.repeat(101), /100 תווים/],
  ['national-id', '12345678', /9 ספרות/],
  ['national-id', '１２３４５６７８９', /9 ספרות/],
  ['register-email', 'adlerner', /אימייל תקינה/],
  ['register-email', 'test@ example.com', /אימייל תקינה/],
]) {
  test(`registration explains invalid ${id}: ${JSON.stringify(value)}`, async () => {
    globalThis.fetch = () => assert.fail('Invalid input reached server')
    await mount(RegisterForm, { onRegistered: () => assert.fail('Invalid registration succeeded') })
    await registrationInputs()
    await change(id, value)
    assert.equal(renderer.root.findByType('button').props.disabled, false)
    assert.equal(renderer.root.findByType('form').props.noValidate, true)
    await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
    assert.match(renderer.root.findByProps({ role: 'alert' }).children.join(''), message)
  })
}

test('2FA login does not hand an access token to the app until the code succeeds', async () => {
  const outcomes = [
    reply(200, { status: 'PENDING_2FA', challenge_id: 'fixture-challenge', retry_after_seconds: 0 }),
    reply(400, { detail: { code: 'OTP_INVALID' } }),
    reply(200, session),
  ]
  const requests = []
  globalThis.fetch = (url, options) => { requests.push({url, options}); return Promise.resolve(outcomes.shift()) }
  const successes = []
  await mount(LoginForm, { onLogin: value => successes.push(value) })
  await loginInputs()
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.equal(successes.length, 0)
  const otpInput = () => renderer.root.findByProps({autoComplete: 'one-time-code'})
  await act(async () => otpInput().props.onChange({target: {value: '123456'}}))
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.equal(successes.length, 0)
  await act(async () => renderer.root.findByType('form').props.onSubmit(event()))
  assert.deepEqual(successes, [session])
  assert.equal(JSON.parse(requests[1].options.body).code, '123456')
  assert.match(requests[1].url, /\/auth\/2fa\/login\/verify$/)
})

test('2FA profile switch changes only after server confirms enrollment', async () => {
  const outcomes = [
    reply(200, { ...profile, is_2fa_enabled: false }),
    reply(200, { status: 'PENDING_2FA', challenge_id: 'fixture-challenge', retry_after_seconds: 0 }),
    reply(200, { is_2fa_enabled: true }),
    reply(200, { is_2fa_enabled: false }),
  ]
  globalThis.fetch = () => Promise.resolve(outcomes.shift())
  await mount(ProfileForm, { session, onSessionExpired: () => assert.fail('session was valid') })
  const toggle = () => renderer.root.findByProps({role: 'switch'})
  assert.equal(toggle().props['aria-checked'], false)
  await act(async () => toggle().props.onClick())
  assert.equal(toggle().props['aria-checked'], false)
  await act(async () => renderer.root.findByProps({autoComplete: 'one-time-code'}).props.onChange({target: {value: '123456'}}))
  const otpForm = renderer.root.findAllByType('form')[1]
  await act(async () => otpForm.props.onSubmit(event()))
  assert.equal(toggle().props['aria-checked'], true)
  await act(async () => toggle().props.onClick())
  assert.equal(toggle().props['aria-checked'], false)
})
