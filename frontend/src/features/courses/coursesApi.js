/**
 * שליפת רשימת הנושאים של הקורס
 * Currently returns sample data until the courses API is available.
 */
export async function getCourseTopics(courseId) {
  // הדמיה זמנית עד שה-API של תמר יהיה מוכן
  await new Promise((resolve) => setTimeout(resolve, 300));
  return [
    { id: 'topic-1', course_id: courseId, title: 'מבוא להנדסת תוכנה' },
    { id: 'topic-2', course_id: courseId, title: 'ארכיטקטורה ועיצוב מערכת' },
    { id: 'topic-3', course_id: courseId, title: 'בדיקות תוכנה ואינטגרציה' },
  ];
}


/**
 * העלאת חומר לימוד חדש לקורס
 * Currently simulates an upload until the courses API is available.
 */
export async function uploadMaterial(courseId, { title, topicId, file }) {
  // סימולציה של המתנה לשרת (1 שנייה) לבדיקת מצב Loading
  await new Promise((resolve) => setTimeout(resolve, 1000));

  // סימולציית שגיאה לבדיקה (אם שם הקובץ מכיל "error")
  if (file.name.toLowerCase().includes('error')) {
    throw new Error('שגיאה בהעלאת הקובץ לשרת (בדיקת שגיאה)');
  }

  // החזרת אובייקט חומר לימוד בדיוק לפי המבנה המוסכם בחוזה
  const materialId = `mat-${Date.now()}`;
  return {
    id: materialId,
    course_id: courseId,
    topic_id: topicId,
    title: title,
    file_name: file.name,
    file_url: `/api/courses/materials/${materialId}/download`,
    created_at: new Date().toISOString(),
  };
}