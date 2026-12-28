import { useEffect, useRef, useState } from 'react';
import {
  getCourseMaterials,
  getCourseTopics,
  uploadMaterial,
} from './coursesApi';

export default function UploadMaterialForm({ courseId, accessToken, onUploadSuccess }) {
  const [topics, setTopics] = useState([]);
  const [materials, setMaterials] = useState([]);
  const [topicId, setTopicId] = useState('');
  const [title, setTitle] = useState('');
  const [file, setFile] = useState(null);
  const [isLoadingTopics, setIsLoadingTopics] = useState(false);
  const [isLoadingMaterials, setIsLoadingMaterials] = useState(false);
  const [isLoading, setIsLoading] = useState(false);
  const [successMessage, setSuccessMessage] = useState('');
  const [errorMessage, setErrorMessage] = useState('');
  const [materialsError, setMaterialsError] = useState('');
  const fileInputRef = useRef(null);

  useEffect(() => {
    let isCurrent = true;

    setTopics([]);
    setMaterials([]);
    setTopicId('');
    setErrorMessage('');
    setMaterialsError('');
    setSuccessMessage('');

    if (!courseId) {
      setIsLoadingTopics(false);
      setIsLoadingMaterials(false);
      setErrorMessage('לא נבחר קורס.');
      return () => {
        isCurrent = false;
      };
    }

    setIsLoadingTopics(true);
    setIsLoadingMaterials(true);

    async function loadCourseTopics() {
      try {
        const data = await getCourseTopics(courseId, accessToken);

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

    async function loadMaterials() {
      try {
        const data = await getCourseMaterials(courseId, accessToken);

        if (isCurrent) {
          setMaterials(data);
          setMaterialsError('');
        }
      } catch (error) {
        if (isCurrent) {
          setMaterialsError(error.message || 'לא ניתן לטעון את חומרי הלימוד.');
        }
      } finally {
        if (isCurrent) {
          setIsLoadingMaterials(false);
        }
      }
    }

    loadCourseTopics();
    loadMaterials();

    return () => {
      isCurrent = false;
    };
  }, [courseId, accessToken]);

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
        accessToken,
      });
    } catch (err) {
      setErrorMessage(err.message || 'אירעה שגיאה בהעלאת הקובץ. נסי שוב.');
      return;
    } finally {
      setIsLoading(false);
    }

    setSuccessMessage(`החומר "${newMaterial.title}" הועלה בהצלחה!`);
    setMaterialsError('');
    setMaterials((currentMaterials) => [
      ...currentMaterials.filter((material) => material.id !== newMaterial.id),
      newMaterial,
    ]);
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
            accept=".pdf,.doc,.docx,.ppt,.pptx,.xls,.xlsx,.txt,.csv"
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
          role="alert"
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

      <section aria-labelledby="course-materials-heading" style={{ marginTop: '20px' }}>
        <h3 id="course-materials-heading">חומרי הלימוד בקורס</h3>
        {isLoadingMaterials ? (
          <p>טוען חומרי לימוד...</p>
        ) : materialsError ? (
          <p role="alert" style={{ color: '#721c24' }}>
            {materialsError}
          </p>
        ) : materials.length === 0 ? (
          <p>עדיין לא הועלו חומרי לימוד לקורס.</p>
        ) : (
          <ul>
            {materials.map((material) => (
              <li key={material.id}>
                <strong>{material.title}</strong>
                {' — '}
                <span>{material.file_name}</span>
                <small>
                  {' '}
                  ({new Date(material.created_at).toLocaleDateString('he-IL')})
                </small>
              </li>
            ))}
          </ul>
        )}
        <p>הורדת קבצים תופעל לאחר חיבור הרשאות הקורס.</p>
      </section>
    </div>
  );
}