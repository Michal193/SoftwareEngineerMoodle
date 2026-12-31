import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { useState } from 'react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import SubmissionViewer from './SubmissionViewer.jsx'

const submissions = [1, 2, 3, 4, 5].map(number => ({
  id: `s${number}`,
  student_name: `סטודנטית ${number}`,
  file_name: `work${number}.txt`,
  file_url: `https://storage.example.test/s${number}`,
}))
const bytes = text => new TextEncoder().encode(text).buffer
const requested = () => fetch.mock.calls.map(([url]) => String(url))

function Viewer({ items = submissions, start = 0, onClose = () => {} }) {
  const [index, setIndex] = useState(start)
  return (
    <SubmissionViewer
      submissions={items} index={index} onIndexChange={setIndex} accessToken="my-token" onClose={onClose}
    />
  )
}
const next = () => fireEvent.click(screen.getByRole('button', { name: 'ההגשה הבאה' }))
const previous = () => fireEvent.click(screen.getByRole('button', { name: 'ההגשה הקודמת' }))

beforeEach(() => {
  vi.stubGlobal('fetch', vi.fn(async url => ({
    ok: true, arrayBuffer: async () => bytes(`content of ${String(url).split('/').pop()}`),
  })))
  URL.createObjectURL = vi.fn(() => 'blob:file')
  URL.revokeObjectURL = vi.fn()
})
afterEach(() => vi.unstubAllGlobals())

describe('SubmissionViewer', () => {
  it('loads the next two files in advance, so moving on shows the file without waiting', async () => {
    render(<Viewer />)
    expect(await screen.findByText('content of s1')).toBeInTheDocument()
    await waitFor(() => expect(requested()).toEqual(submissions.slice(0, 3).map(item => item.file_url)))

    fetch.mockImplementation(() => new Promise(() => {})) // from here the network never answers
    next()
    expect(await screen.findByText('content of s2')).toBeInTheDocument()
    expect(screen.getByText(/הגשה 2 מתוך 5/)).toBeInTheDocument()
    next()
    expect(await screen.findByText('content of s3')).toBeInTheDocument()
    previous()
    expect(await screen.findByText('content of s2')).toBeInTheDocument()
    expect(requested().filter(url => url.endsWith('/s2'))).toHaveLength(1)
  })

  it('never shows the file of a submission that was already left', async () => {
    const answers = {}
    fetch.mockImplementation(url => new Promise(resolve => { answers[url.split('/').pop()] = resolve }))
    render(<Viewer />)
    next()
    await waitFor(() => expect(answers.s2).toBeDefined())
    await act(async () => answers.s1({ ok: true, arrayBuffer: async () => bytes('content of s1') }))

    expect(screen.queryByText('content of s1')).not.toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('טוען את הקובץ')
    await act(async () => answers.s2({ ok: true, arrayBuffer: async () => bytes('content of s2') }))
    expect(await screen.findByText('content of s2')).toBeInTheDocument()
  })

  it('stops at the first and last submission, and can be closed', async () => {
    const onClose = vi.fn()
    render(<Viewer items={submissions.slice(0, 2)} onClose={onClose} />)
    await screen.findByText('content of s1')
    expect(screen.getByRole('button', { name: 'ההגשה הקודמת' })).toBeDisabled()
    next()
    await screen.findByText('content of s2')
    expect(screen.getByRole('button', { name: 'ההגשה הבאה' })).toBeDisabled()
    fireEvent.click(screen.getByRole('button', { name: 'סגירת התצוגה' }))
    expect(onClose).toHaveBeenCalled()
  })

  it('shows a PDF always as a PDF, and frees its memory at the end', async () => {
    const { unmount } = render(<Viewer items={[{ ...submissions[0], file_name: 'work.PDF' }]} />)
    expect(await screen.findByTitle('הקובץ של סטודנטית 1')).toHaveAttribute('src', 'blob:file')
    expect(URL.createObjectURL.mock.calls[0][0].type).toBe('application/pdf')
    unmount()
    await waitFor(() => expect(URL.revokeObjectURL).toHaveBeenCalledWith('blob:file'))
  })

  it('asks for a new link when the old one expired, with the token only to our own server', async () => {
    fetch.mockImplementation(async url => {
      if (url.includes('/api/courses/submissions/s1/download')) {
        return { ok: true, json: async () => ({ download_url: 'https://storage.example.test/fresh', file_name: 'work1.txt' }) }
      }
      if (url.endsWith('/fresh')) return { ok: true, arrayBuffer: async () => bytes('fresh content') }
      return { ok: false, status: 400 }
    })
    render(<Viewer items={submissions.slice(0, 1)} />)

    expect(await screen.findByText('fresh content')).toBeInTheDocument()
    for (const [url, options] of fetch.mock.calls) {
      const sentToken = options?.headers?.Authorization === 'Bearer my-token'
      expect(sentToken).toBe(!url.startsWith('https://storage.example.test/'))
    }
  })

  it('shows a clear error when the file cannot be loaded, and tries again on request', async () => {
    fetch.mockRejectedValue(new Error('network'))
    render(<Viewer items={submissions.slice(0, 1)} />)
    expect(await screen.findByRole('alert')).toHaveTextContent('השירות אינו זמין כרגע')

    fetch.mockResolvedValue({ ok: true, arrayBuffer: async () => bytes('works now') })
    fireEvent.click(screen.getByRole('button', { name: 'ניסיון חוזר' }))
    expect(await screen.findByText('works now')).toBeInTheDocument()
  })

  it('reads Hebrew text that was saved in the old Windows encoding', async () => {
    fetch.mockResolvedValue({ ok: true, arrayBuffer: async () => new Uint8Array([0xf9, 0xec, 0xe5, 0xed]).buffer })
    render(<Viewer items={submissions.slice(0, 1)} />)
    expect(await screen.findByText('שלום')).toBeInTheDocument()
  })

  it('offers a download for other file types, and says when there is no file', async () => {
    fetch.mockResolvedValue({ ok: false, status: 502, json: async () => ({}) })
    render(<Viewer items={[{ ...submissions[0], file_name: 'work.docx' }, { ...submissions[1], file_name: null }]} />)
    fireEvent.click(await screen.findByRole('button', { name: 'הורדת work.docx' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('השירות אינו זמין כרגע')
    next()
    expect(await screen.findByText('אין קובץ מצורף להגשה זו.')).toBeInTheDocument()
  })
})
