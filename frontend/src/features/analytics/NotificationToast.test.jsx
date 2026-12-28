import { act, fireEvent, render, screen } from '@testing-library/react'
import NotificationToast from './NotificationToast.jsx'

function sampleToast(overrides = {}) {
  return {
    id: 42,
    notification_type: 'grades',
    title: 'פורסם ציון חדש: מטלה 1',
    message: 'הציון שלך הוא 95.',
    link_url: '/courses/cs101/assignments/hw1/grades',
    created_at: '2026-12-15T10:00:00Z',
    ...overrides,
  }
}

describe('NotificationToast', () => {
  beforeEach(() => {
    vi.useFakeTimers()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('renders badge, title, message, and type-aware CTA for safe relative link_url', () => {
    const { rerender } = render(
      <NotificationToast toasts={[sampleToast()]} onDismiss={vi.fn()} onSelectToast={vi.fn()} />,
    )

    expect(screen.getByText('ציון חדש')).toBeInTheDocument()
    expect(screen.getByText('פורסם ציון חדש: מטלה 1')).toBeInTheDocument()
    expect(screen.getByText('הציון שלך הוא 95.')).toBeInTheDocument()
    expect(screen.getByText('מעבר לציונים ומשוב ←')).toBeInTheDocument()

    rerender(
      <NotificationToast
        toasts={[
          sampleToast({
            id: 43,
            notification_type: 'course_updates',
            link_url: '/courses/cs101',
          }),
        ]}
        onDismiss={vi.fn()}
        onSelectToast={vi.fn()}
      />,
    )
    expect(screen.getByText('צפייה בפרטים ←')).toBeInTheDocument()
  })

  it.each([
    'https://evil.com/steal',
    '//evil.com/steal',
    'javascript:alert(1)',
    '/bad\\path',
    '/bad\npath',
  ])('does not make toast clickable or show CTA for unsafe link_url: %s', unsafeUrl => {
    const onSelect = vi.fn()
    render(
      <NotificationToast
        toasts={[sampleToast({ link_url: unsafeUrl })]}
        onDismiss={vi.fn()}
        onSelectToast={onSelect}
      />,
    )

    const card = screen.getByRole('status')
    expect(card).not.toHaveClass('toast-clickable')
    expect(card).not.toHaveAttribute('tabindex')
    expect(screen.queryByText('מעבר לציונים ומשוב ←')).not.toBeInTheDocument()

    fireEvent.click(card)
    expect(onSelect).not.toHaveBeenCalled()
  })

  it('calls onDismiss(id, { manual: true }) when close button is clicked', () => {
    const onDismiss = vi.fn()
    render(
      <NotificationToast toasts={[sampleToast()]} onDismiss={onDismiss} onSelectToast={vi.fn()} />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'סגירת התראה' }))
    act(() => {
      vi.advanceTimersByTime(250)
    })

    expect(onDismiss).toHaveBeenCalledWith(42, { manual: true })
  })

  it('auto-dismisses after durationMs and pauses dismissal while hovered or focused', () => {
    const onDismiss = vi.fn()
    render(
      <NotificationToast
        toasts={[sampleToast()]}
        durationMs={1000}
        onDismiss={onDismiss}
        onSelectToast={vi.fn()}
      />,
    )

    const card = screen.getByRole('status')

    act(() => {
      vi.advanceTimersByTime(500)
    })
    fireEvent.mouseEnter(card)
    act(() => {
      vi.advanceTimersByTime(2000)
    })
    expect(onDismiss).not.toHaveBeenCalled()

    fireEvent.mouseLeave(card)
    act(() => {
      vi.advanceTimersByTime(450)
    })
    expect(onDismiss).not.toHaveBeenCalled()

    act(() => {
      vi.advanceTimersByTime(350)
    })
    expect(onDismiss).toHaveBeenCalledWith(42, { manual: false })
  })

  it('does not navigate when the keyboard activates the close button', () => {
    const onSelect = vi.fn()
    render(<NotificationToast toasts={[sampleToast()]} onDismiss={vi.fn()} onSelectToast={onSelect} />)
    fireEvent.keyDown(screen.getByRole('button', { name: 'סגירת התראה' }), { key: 'Enter' })
    expect(onSelect).not.toHaveBeenCalled()
  })

  it('invokes onSelectToast when clicking or pressing Enter on a clickable toast', () => {
    const onSelect = vi.fn()
    const toastA = sampleToast({ id: 1 })
    const toastB = sampleToast({ id: 2 })

    const { rerender } = render(
      <NotificationToast toasts={[toastA]} onDismiss={vi.fn()} onSelectToast={onSelect} />,
    )

    fireEvent.click(screen.getByRole('status'))
    expect(onSelect).toHaveBeenCalledWith(toastA)

    rerender(
      <NotificationToast toasts={[toastB]} onDismiss={vi.fn()} onSelectToast={onSelect} />,
    )
    fireEvent.keyDown(screen.getByRole('status'), { key: 'Enter' })
    expect(onSelect).toHaveBeenCalledWith(toastB)
  })
})
