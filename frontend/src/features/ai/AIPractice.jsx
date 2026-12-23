import {useEffect, useRef, useState} from 'react'
import {SERVICES} from '../../api.js'
import PracticeResults from './PracticeResults.jsx'
import {useCourseLibrary} from './useCourseLibrary.js'

const labels = {
    practice: 'תרגול לפי נושא',
    exam: 'סימולציית מבחן',
}

const detailLevels = {
    basic: 'בסיסי',
    standard: 'רגיל',
    detailed: 'מעמיק',
}

export default function AIPractice({session, onSessionExpired}) {
    const [catalog, setCatalog] = useState(null)
    const [catalogError, setCatalogError] = useState(false)
    const [reloadCount, setReloadCount] = useState(0)
    const [mode, setMode] = useState('practice')
    const [source, setSource] = useState('demo')
    const [courseId, setCourseId] = useState('')
    const [topicId, setTopicId] = useState('')
    const [detailLevel, setDetailLevel] = useState('standard')
    const [attempt, setAttempt] = useState(null)
    const [answers, setAnswers] = useState([])
    const [currentQuestion, setCurrentQuestion] = useState(0)
    const [result, setResult] = useState(null)
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState('')
    const pending = useRef(null)
    const token = session.access_token
    const library = useCourseLibrary(source === 'course', session, courseId, onSessionExpired)

    useEffect(() => {
        const controller = new AbortController()

        async function loadCatalog() {
            try {
                const response = await fetch(`${SERVICES.ai}/api/ai/practice/catalog`, {
                    headers: {Authorization: `Bearer ${token}`},
                    signal: controller.signal,
                })
                if (controller.signal.aborted) return
                if (response.status === 401) return onSessionExpired()
                if (!response.ok) throw new Error('Catalog unavailable')
                const courses = await response.json()
                if (!controller.signal.aborted) setCatalog(courses)
            } catch {
                if (!controller.signal.aborted) setCatalogError(true)
            }
        }

        loadCatalog()
        return () => controller.abort()
    }, [token, onSessionExpired, reloadCount])

    useEffect(() => () => pending.current?.abort(), [])

    async function request(path, body, onSuccess, defaultError) {
        if (pending.current) return
        const controller = new AbortController()
        pending.current = controller
        let timedOut = false
        const deadline = setTimeout(() => {
            timedOut = true
            controller.abort()
        }, 37000)
        setBusy(true)
        setError('')
        try {
            const response = await fetch(`${SERVICES.ai}/api/ai/practice${path}`, {
                method: 'POST',
                headers: {
                    Authorization: `Bearer ${token}`,
                    'Content-Type': 'application/json',
                },
                body: JSON.stringify(body),
                signal: controller.signal,
            })
            if (controller.signal.aborted) return
            if (response.status === 401) return onSessionExpired()
            if (response.status === 429) {
                setError('הגעת למגבלת בקשות התרגול בדקה. אפשר לנסות שוב בעוד דקה.')
                return
            }
            if (response.status === 404 && attempt) {
                setError('פג תוקף התרגול. אפשר להתחיל תרגול חדש.')
                return
            }
            if (!response.ok) throw new Error('Practice request failed')
            const data = await response.json()
            if (!controller.signal.aborted) onSuccess(data)
        } catch {
            if (!controller.signal.aborted || timedOut) setError(defaultError)
        } finally {
            clearTimeout(deadline)
            pending.current = null
            if (!controller.signal.aborted || timedOut) setBusy(false)
        }
    }

    function start(event) {
        event.preventDefault()
        request('/attempts', {
                course_id: courseId,
                topic_id: mode === 'practice' ? topicId : null,
                mode,
                ...(source === 'course' && {source}),
                ...(detailLevel !== 'standard' && {detail_level: detailLevel}),
            },
            data => {
                setAttempt(data)
                setAnswers(Array(data.questions.length).fill(null))
                setCurrentQuestion(0)
            }, 'לא ניתן ליצור את השאלות כרגע. אפשר לנסות שוב.')
    }

    function submit() {
        request(`/attempts/${encodeURIComponent(attempt.id)}/submit`, {answers},
            setResult, 'לא ניתן לבדוק את התשובות כרגע. אפשר להגיש שוב.')
    }

    function reset() {
        setAttempt(null)
        setResult(null)
        setError('')
    }

    const availableCourses = source === 'demo' ? catalog : library.courses
    const course = availableCourses?.find(item => item.id === courseId)
    const topics = source === 'demo' ? course?.topics ?? [] :
        Array.from(new Map(library.materials.filter(item => item.topic)
            .map(item => [item.topic.id, item.topic])).values())
    const question = attempt?.questions[currentQuestion]

    return <main>
        <h1>תרגול וסימולציית מבחן</h1>
        {!attempt && <>
            <p>התוצאות פרטיות ומיועדות לתרגול.</p>
            <p><label>מקור השאלות{' '}
                <select value={source} disabled={busy} onChange={event => {
                    setSource(event.target.value)
                    setCourseId('')
                    setTopicId('')
                    setError('')
                }}>
                    <option value="demo">חומרי הדגמה</option>
                    <option value="course">הקורסים שלי</option>
                </select>
            </label></p>
        </>}
        {source === 'demo' && catalogError && <>
            <p role="alert">לא ניתן לטעון את חומרי התרגול.</p>
            <button onClick={() => {
                setCatalogError(false);
                setReloadCount(reloadCount + 1)
            }}>ניסיון חוזר
            </button>
        </>}
        {source === 'course' && library.error && <>
            <p role="alert">לא ניתן לטעון את חומרי הקורס.</p>
            <button onClick={library.reload}>ניסיון חוזר</button>
        </>}
        {(source === 'demo' ? !catalog && !catalogError : library.loading && !library.error) &&
            <p role="status">טוען חומרי תרגול…</p>}
        {availableCourses && !attempt && <form onSubmit={start}>
            <p><label>סוג התרגול{' '}
                <select value={mode} onChange={event => setMode(event.target.value)} disabled={busy}>
                    {Object.entries(labels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                </select>
            </label></p>
            <p><label>קורס{' '}
                <select value={courseId} disabled={busy} onChange={event => {
                    setCourseId(event.target.value)
                    setTopicId('')
                }}>
                    <option value="">בחירת קורס</option>
                    {availableCourses.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
                </select>
            </label></p>
            {mode === 'practice' && <p><label>נושא{' '}
                <select value={topicId} onChange={event => setTopicId(event.target.value)} disabled={!course || busy}>
                    <option value="">בחירת נושא</option>
                    {topics.map(topic => <option key={topic.id} value={topic.id}>{topic.title}</option>)}
                </select>
            </label></p>}
            <p><label>רמת פירוט{' '}
                <select value={detailLevel} onChange={event => setDetailLevel(event.target.value)} disabled={busy}>
                    {Object.entries(detailLevels).map(([value, label]) => <option key={value}
                                                                                  value={value}>{label}</option>)}
                </select>
            </label></p>
            <button disabled={busy || !course || (source === 'course' && (library.loading || library.error)) ||
                (mode === 'practice' && !topicId)}>יצירת שאלות
            </button>
        </form>}
        {question && !result && <>
            <p role="status">שאלה {currentQuestion + 1} מתוך {attempt.questions.length}</p>
            <fieldset disabled={busy}>
                <legend>{question.question}</legend>
                {question.options.map((option, index) => <div key={index}>
                    <label><input type="radio" name={`question-${question.id}`}
                                  checked={answers[currentQuestion] === index}
                                  onChange={() => setAnswers(previous => previous.map(
                                      (answer, questionIndex) => questionIndex === currentQuestion ? index : answer,
                                  ))}/> {option}</label>
                </div>)}
            </fieldset>
            <button disabled={busy || currentQuestion === 0} onClick={() => setCurrentQuestion(currentQuestion - 1)}>
                שאלה קודמת
            </button>
            {' '}
            <button disabled={busy || currentQuestion === attempt.questions.length - 1}
                    onClick={() => setCurrentQuestion(currentQuestion + 1)}>שאלה הבאה
            </button>
            {' '}
            <button disabled={busy} onClick={submit}>הגשת תשובות</button>
        </>}
        {busy && <p role="status">{attempt ? 'בודק תשובות…' : 'מייצר שאלות…'}</p>}
        {error && <p role="alert">{error}</p>}
        {result && <>
            <h2>תוצאות {labels[mode]}</h2>
            <p>{result.correct} מתוך {result.total} תשובות נכונות · {result.percentage}%</p>
            <PracticeResults results={result}/>
        </>}
        {attempt && <p>
            <button disabled={busy} onClick={reset}>תרגול חדש</button>
        </p>}
    </main>
}
