import { useEffect, useRef, useState } from 'react';
import { getCourseTopics, uploadMaterial } from './coursesApi';

export default function UploadMaterialForm({ courseId, onUploadSuccess }) {
  const [topics, setTopics] = useState([]);
  const [topicId, setTopicId] = useState('');
  const [title, setTitle] = useState('');
  const [file, setFile] = useState(null);
  const [isLoadingTopics, setIsLoadingTopics] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [successMessage, setSuccessMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const fileInputRef = useRef(null);

  useEffect(() => {
    let isCurrent = true;

    setTopics([]);
    setTopicId('');
    setErrorMessage('');

    if (!courseId) {
      setIsLoadingTopics(false);
      setErrorMessage('לא נבחר קורס.');
      return () => {
        isCurrent = false;
      };
    }


    setIsLoadingTopics(true);

    async function loadTopics() {
      try {
        const data = await getCourseTopics(courseId);

        if (isCurrent) {
          setTopics(data);
          setTopicId(data[0]?.id ?? '');
        }
      } catch {
        if (isCurrent) {
          setErrorMessage('לא ניתן לטעון את רשימת הנושאים של הקורס.');
        }
      } finally {
        if (isCurrent) {
          setIsLoadingTopics(false);
        }
      }
    }

    loadTopics();

    return () => {
      isCurrent = false;
    };
  }, [courseId]);

  async function handleSubmit(e) {
    e.preventDefault();
    setSuccessMessage('');
    setErrorMessage('');

    if (!courseId) {
      setErrorMessage('לא נבחר קורס.');
      return;
    }
    if (isLoadingTopics) {
      setErrorMessage('רשימת הנושאים עדיין נטענת.');
      return;
    }
    if (!topicId) {
      setErrorMessage('יש לבחור נושא מהרשימה.');
      return;
    }
    if (!title.trim()) {
      setErrorMessage('יש להזין כותרת לחומר הלימוד.');
      return;
    }
    if (!file) {
      setErrorMessage('יש לבחור קובץ להעלאה.');
      return;
    }

    setIsLoading(true);

    let newMaterial;
    try {
      newMaterial = await uploadMaterial(courseId, {
        title: title.trim(),
        topicId,
        file,
      });
    } catch (err) {
      setErrorMessage(err.message || 'אירעה שגיאה בהעלאת הקובץ. נסי שוב.');
      return;
    } finally {
      setIsLoading(false);
    }

    setSuccessMessage(`החומר "${newMaterial.title}" הועלה בהצלחה!`);
    setTitle('');
    setFile(null);

    if (fileInputRef.current) {
      fileInputRef.current.value = '';
    }

    onUploadSuccess?.(newMaterial);
  }

  return (
    <div
      dir="rtl"
      style={{
        border: '1px solid #ccc',
        padding: '16px',
        borderRadius: '8px',
        maxWidth: '450px',
        margin: '16px 0',
      }}
    >
      <h3>העלאת חומר לימוד חדש</h3>

      <form onSubmit={handleSubmit}>
        <div style={{ marginBottom: '12px' }}>
          <label htmlFor="topic-select" style={{ display: 'block', marginBottom: '4px' }}>
            בחירת נושא:
          </label>
          <select
            id="topic-select"
            value={topicId}
            onChange={(e) => setTopicId(e.target.value)}
            disabled={isLoading || isLoadingTopics || topics.length === 0}
            style={{ width: '100%', padding: '8px' }}
          >
            {isLoadingTopics ? (
              <option value="">טוען נושאים...</option>
            ) : topics.length === 0 ? (
              <option value="">אין נושאים זמינים</option>
            ) : (
              topics.map((topic) => (
                <option key={topic.id} value={topic.id}>
                  {topic.title}
                </option>
              ))
            )}
          </select>
        </div>

        <div style={{ marginBottom: '12px' }}>
          <label htmlFor="material-title" style={{ display: 'block', marginBottom: '4px' }}>
            שם חומר הלימוד:
          </label>
          <input
            id="material-title"
            type="text"
            value={title}
            onChange={(e) => setTitle(e.target.value)}
            placeholder="לדוגמה: מצגת הרצאה 1"
            disabled={isLoading}
            style={{ width: '100%', padding: '8px', boxSizing: 'border-box' }}
          />
        </div>

        <div style={{ marginBottom: '12px' }}>
          <label htmlFor="material-file" style={{ display: 'block', marginBottom: '4px' }}>
            בחירת קובץ:
          </label>
          <input
            id="material-file"
            ref={fileInputRef}
            type="file"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
            disabled={isLoading}
          />
        </div>

        <button
          type="submit"
          disabled={isLoading || isLoadingTopics || !courseId || topics.length === 0}
          style={{
            padding: '10px 16px',
            backgroundColor: isLoading ? '#999' : '#0066cc',
            color: '#fff',
            border: 'none',
            borderRadius: '4px',
            cursor: isLoading ? 'not-allowed' : 'pointer',
          }}
        >
          {isLoading ? 'מעלה קובץ...' : 'העלאת חומר'}
        </button>
      </form>

      {successMessage && (
        <div
          style={{
            marginTop: '12px',
            color: '#155724',
            backgroundColor: '#d4edda',
            padding: '10px',
            borderRadius: '4px',
          }}
        >
          {successMessage}
        </div>
      )}

      {errorMessage && (
        <div
          style={{
            marginTop: '12px',
            color: '#721c24',
            backgroundColor: '#f8d7da',
            padding: '10px',
            borderRadius: '4px',
          }}
        >
          {errorMessage}
        </div>
      )}
    </div>
  );
}