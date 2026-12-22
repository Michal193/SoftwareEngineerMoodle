import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import NotificationSettingsPage from './NotificationSettingsPage.jsx'

const SESSION_A = { access_token: 'tok-a', user: { id: 'user-a-uuid' } }
const SESSION_B = { access_token: 'tok-b', user: { id: 'user-b-uuid' } }

describe('NotificationSettingsPage', () => {
  beforeEach(() => {
    window.localStorage.clear()
  })

  it('renders all 5 notification types for an authenticated session', async () => {
    render(<NotificationSettingsPage session={SESSION_A} />)

    expect(await screen.findByText('ציונים ומשוב')).toBeInTheDocument()
    expect(screen.getByText('תזכורות למטלות')).toBeInTheDocument()
    expect(screen.getByText('עדכוני קורסים')).toBeInTheDocument()
    expect(screen.getByText('הגשות מטלות')).toBeInTheDocument()
    expect(screen.getByText('התראות מערכת ואבטחה')).toBeInTheDocument()
  })

  it('shows auth-required message and does not persist when session is missing', () => {
    render(<NotificationSettingsPage session={null} />)

    expect(screen.getByRole('alert')).toHaveTextContent(
      'יש להתחבר למערכת כדי לצפות ולעדכן את העדפות ההתראות האישיות.',
    )
    expect(screen.queryByRole('button', { name: 'שמירת העדפות' })).not.toBeInTheDocument()
    expect(window.localStorage.length).toBe(0)
  })

  it('manages channel toggles and frequency transitions accurately', async () => {
    render(<NotificationSettingsPage session={SESSION_A} />)
    await screen.findByText('ציונים ומשוב')

    const emailSwitch = screen.getByRole('switch', { name: 'התראה במייל עבור ציונים ומשוב' })
    const inAppSwitch = screen.getByRole('switch', { name: 'התראה באתר עבור ציונים ומשוב' })
    const freqSelect = screen.getByLabelText('תדירות עבור ציונים ומשוב')

    // When frequency is 'none' and one channel is toggled OFF while the other remains ON,
    // frequency must stay 'none' (must NOT jump back to 'immediate').
    fireEvent.change(freqSelect, { target: { value: 'none' } })
    expect(freqSelect.value).toBe('none')

    fireEvent.click(emailSwitch)
    expect(emailSwitch).toHaveAttribute('aria-checked', 'false')
    expect(inAppSwitch).toHaveAttribute('aria-checked', 'true')
    expect(freqSelect.value).toBe('none')
    expect(freqSelect).not.toBeDisabled()

    // Toggling remaining channel OFF sets frequency to 'none' and disables the select
    fireEvent.click(inAppSwitch)
    expect(inAppSwitch).toHaveAttribute('aria-checked', 'false')
    expect(freqSelect.value).toBe('none')
    expect(freqSelect).toBeDisabled()

    // Toggling a channel back ON from 'none' restores 'immediate'
    fireEvent.click(inAppSwitch)
    expect(inAppSwitch).toHaveAttribute('aria-checked', 'true')
    expect(freqSelect.value).toBe('immediate')
    expect(freqSelect).not.toBeDisabled()
  })

  it('saves preferences under session.user.id, reloads per user, and resets defaults', async () => {
    window.localStorage.setItem(
      'moodle_notification_preferences_user-b-uuid',
      JSON.stringify([
        {
          notification_type: 'grades',
          email_enabled: false,
          in_app_enabled: true,
          frequency: 'daily',
        },
      ]),
    )

    const { rerender } = render(<NotificationSettingsPage session={SESSION_A} />)
    await screen.findByText('ציונים ומשוב')

    const freqSelect = screen.getByLabelText('תדירות עבור ציונים ומשוב')
    fireEvent.change(freqSelect, { target: { value: 'weekly' } })
    fireEvent.click(screen.getByRole('button', { name: 'שמירת העדפות' }))

    expect(
      await screen.findByText(/העדפות ההתראות נשמרו מקומית/),
    ).toBeInTheDocument()

    const storedA = JSON.parse(
      window.localStorage.getItem('moodle_notification_preferences_user-a-uuid'),
    )
    expect(storedA.find(p => p.notification_type === 'grades').frequency).toBe('weekly')

    // Reset defaults updates UI state back to immediate
    fireEvent.click(screen.getByRole('button', { name: 'איפוס לברירת מחדל' }))
    await waitFor(() => expect(freqSelect.value).toBe('immediate'))

    // Switching users reloads user B's preferences instead of freezing user A's ID
    rerender(<NotificationSettingsPage session={SESSION_B} />)
    await waitFor(() =>
      expect(screen.getByLabelText('תדירות עבור ציונים ומשוב').value).toBe('daily'),
    )
  })
})
