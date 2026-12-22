from pydantic import BaseModel


class CourseAnalytics(BaseModel):
    course_id: str
    average_grade: float | None
    median_grade: float | None
    submission_rate: float | None
    graded_count: int
    assignments_count: int
    submitted_count: int | None
    enrolled_count: int | None
