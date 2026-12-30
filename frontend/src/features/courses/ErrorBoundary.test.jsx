import { fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'
import ErrorBoundary from './ErrorBoundary.jsx'

let broken
const Screen = () => {
  if (broken) throw new Error('Cannot read properties of undefined')
  return <p>תוכן המסך</p>
}

beforeEach(() => {
  broken = true
  vi.spyOn(console, 'error').mockImplementation(() => {})
})
afterEach(() => vi.restoreAllMocks())

it('replaces a crashed screen with a Hebrew message and recovers on retry', () => {
  const { container } = render(<ErrorBoundary><Screen /></ErrorBoundary>)
  expect(screen.getByRole('alert')).toHaveTextContent('אירעה תקלה בהצגת המסך')
  expect(container).not.toHaveTextContent('Cannot read')
  broken = false
  fireEvent.click(screen.getByRole('button', { name: 'ניסיון חוזר' }))
  expect(screen.getByText('תוכן המסך')).toBeVisible()
})

it('shows the message of the feature that crashed', () => {
  render(<ErrorBoundary fallback={<p>הודעה מיוחדת</p>}><Screen /></ErrorBoundary>)
  expect(screen.getByText('הודעה מיוחדת')).toBeVisible()
})
