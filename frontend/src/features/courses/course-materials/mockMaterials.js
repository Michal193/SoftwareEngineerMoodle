export const mockTopics = [
  {
    id: "topic-1",
    course_id: "course-1",
    title: "שבוע 1: מבוא",
  },
  {
    id: "topic-2",
    course_id: "course-1",
    title: "שבוע 2: ארכיטקטורה ו-API",
  },
];

export const mockMaterials = [
  {
    id: "mat-101",
    course_id: "course-1",
    topic_id: "topic-1",
    title: "מצגת מבוא להנדסת תוכנה",
    file_name: "lecture1.pdf",
    file_url: "/api/courses/materials/mat-101/download",
    created_at: "2026-11-29T20:00:00Z",
  },
  {
    id: "mat-102",
    course_id: "course-1",
    topic_id: "topic-2",
    title: "דף עבודה — עבודה מול REST API",
    file_name: "worksheet2.pdf",
    file_url: "/api/courses/materials/mat-102/download",
    created_at: "2026-12-01T14:30:00Z",
  },
];