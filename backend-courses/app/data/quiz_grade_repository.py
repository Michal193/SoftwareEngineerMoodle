"""Data layer for quiz grades (AB#274): calls the functions of 202612300006_team1_quiz_grades.sql."""
from app.data.quiz_taking_repository import call_quiz_function


def publish_results(course_id: str, quiz_id: str, access_token: str) -> dict:
    return call_quiz_function("publish_quiz_results", course_id, quiz_id, access_token)


def get_my_grade(course_id: str, quiz_id: str, access_token: str) -> dict:
    return call_quiz_function("get_my_quiz_grade", course_id, quiz_id, access_token)
