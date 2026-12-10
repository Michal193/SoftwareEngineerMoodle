// Tests for PracticeResults (task 192). Run with: npm test (inside frontend/)
import { render, screen } from '@testing-library/react'
import PracticeResults from './PracticeResults.jsx'

const wrong = (overrides = {}) => ({
  questionId: 1,
  questionText: 'מהי בירת ישראל?',
  studentAnswer: 'תל אביב',
  correctAnswer: 'ירושלים',
  explanation: 'ירושלים היא בירת ישראל.',
  ...overrides,
})

describe('states', () => {
  it('shows the loading state', () => {
    render(<PracticeResults isLoading />)
    expect(screen.getByRole('status')).toHaveTextContent('טוען תוצאות')
  })

  it('shows an error message when the request failed', () => {
    render(<PracticeResults error="boom" />)
    expect(screen.getByRole('alert')).toHaveTextContent('אירעה שגיאה בטעינת התוצאות')
  })

  it('renders nothing before there are results', () => {
    const { container } = render(<PracticeResults results={null} />)
    expect(container).toBeEmptyDOMElement()
  })

  it('shows the success message when every answer is correct', () => {
    render(<PracticeResults results={{ wrongAnswers: [] }} />)
    expect(screen.getByRole('status')).toHaveTextContent('כל הכבוד')
  })
})

describe('wrong answers', () => {
  it('shows the question, the student answer, the correct answer and the explanation', () => {
    render(<PracticeResults results={{ wrongAnswers: [wrong()] }} />)

    expect(screen.getByText('מהי בירת ישראל?')).toBeInTheDocument()
    expect(screen.getByText(/התשובה שלך: תל אביב/)).toBeInTheDocument()
    expect(screen.getByText(/התשובה הנכונה: ירושלים/)).toBeInTheDocument()
    expect(screen.getByText(/ירושלים היא בירת ישראל\./)).toBeInTheDocument()
  })

  it('accepts numeric answers', () => {
    render(
      <PracticeResults
        results={{ wrongAnswers: [wrong({ questionText: '2+2?', studentAnswer: 5, correctAnswer: 4 })] }}
      />,
    )
    expect(screen.getByText(/התשובה שלך: 5/)).toBeInTheDocument()
    expect(screen.getByText(/התשובה הנכונה: 4/)).toBeInTheDocument()
  })

  it('shows a placeholder when the student left the question blank', () => {
    render(<PracticeResults results={{ wrongAnswers: [wrong({ studentAnswer: '' })] }} />)
    expect(screen.getByText(/התשובה שלך: לא נענתה/)).toBeInTheDocument()
  })

  it.each([
    ['empty', ''],
    ['blank', '   '],
    ['null', null],
    ['missing', undefined],
    ['a number', 123],
    ['an object', {}],
  ])('shows the fallback text when the explanation is %s', (_name, explanation) => {
    render(<PracticeResults results={{ wrongAnswers: [wrong({ explanation })] }} />)
    expect(screen.getByText(/לא ניתן היה להפיק הסבר/)).toBeInTheDocument()
  })
})

describe('validation of wrongAnswers', () => {
  it.each([
    ['an empty object', {}],
    ['wrongAnswers = null', { wrongAnswers: null }],
    ['wrongAnswers = undefined', { wrongAnswers: undefined }],
    ['wrongAnswers = a string', { wrongAnswers: 'abc' }],
    ['wrongAnswers = a number', { wrongAnswers: 5 }],
    ['wrongAnswers = an object', { wrongAnswers: {} }],
    ['results = a string', 'text'],
    ['results = a number', 42],
    ['results = an array', []],
  ])('shows an error instead of crashing when results is %s', (_name, results) => {
    expect(() => render(<PracticeResults results={results} />)).not.toThrow()
    expect(screen.getByRole('alert')).toHaveTextContent('אינן תקינות')
  })

  it('shows an error, not the success message, when every item is malformed', () => {
    render(<PracticeResults results={{ wrongAnswers: [null, 'x', {}, { questionText: 'only a question' }] }} />)

    expect(screen.getByRole('alert')).toHaveTextContent('אינן תקינות')
    expect(screen.queryByText(/כל הכבוד/)).not.toBeInTheDocument()
  })

  it('shows the valid items and skips the malformed ones', () => {
    render(
      <PracticeResults
        results={{ wrongAnswers: [wrong(), null, wrong({ questionId: 2, questionText: 'שאלה שנייה' })] }}
      />,
    )

    expect(screen.getByText('מהי בירת ישראל?')).toBeInTheDocument()
    expect(screen.getByText('שאלה שנייה')).toBeInTheDocument()
    expect(screen.queryByRole('alert')).not.toBeInTheDocument()
  })
})
