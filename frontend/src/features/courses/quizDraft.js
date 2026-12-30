// The quiz while the lecturer writes it, and its checks. Every item has a key that never changes,
// so removing a question or an option does not mix up the other fields.
export const MIN_OPTIONS = 2

let lastKey = 0
const newKey = () => `new-${++lastKey}`

export const newOption = () => ({ key: newKey(), text: '' })
export const newQuestion = () => ({
  key: newKey(), text: '', options: [newOption(), newOption()], correct: null, // the key of the correct option
})
export const newDraft = () => ({ title: '', questions: [newQuestion()] })

const filledOptions = question => question.options.filter(option => option.text.trim())

function questionErrors(question) {
  const options = filledOptions(question)
  return [
    !question.text.trim() && 'יש להזין נוסח לשאלה.',
    options.length < MIN_OPTIONS && 'יש למלא לפחות שתי אפשרויות תשובה.',
    !options.some(option => option.key === question.correct) && 'יש לסמן תשובה נכונה אחת מבין האפשרויות שמולאו.',
  ].filter(Boolean)
}

// Returns null when the quiz can be saved, or { title, questions: { [key]: [messages] } }.
export function draftErrors(draft) {
  const title = draft.title.trim() ? '' : 'יש להזין כותרת לבוחן.'
  const questions = Object.fromEntries(
    draft.questions.map(question => [question.key, questionErrors(question)])
      .filter(([, messages]) => messages.length),
  )
  return title || Object.keys(questions).length ? { title, questions } : null
}

// What is sent to the server. Options that were left empty are not part of the quiz.
export function toQuiz(draft) {
  return {
    title: draft.title.trim(),
    questions: draft.questions.map(question => ({
      question_text: question.text.trim(),
      options: filledOptions(question).map(option => ({
        option_text: option.text.trim(),
        is_correct: option.key === question.correct,
      })),
    })),
  }
}
