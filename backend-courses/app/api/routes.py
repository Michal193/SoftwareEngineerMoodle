from datetime import datetime

import httpx
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.data.supabase_client import SupabaseNotConfigured
from app.services import courses_service

router = APIRouter()

EMPTY_TOPIC_TITLE_DETAIL = "חובה להזין שם לנושא"


class TopicCreate(BaseModel):
    title: str


class TopicResponse(BaseModel):
    id: str
    course_id: str
    title: str
    created_at: datetime


@router.get("/ping")
def ping():
    return courses_service.ping()


@router.post("/{course_id}/topics", response_model=TopicResponse, status_code=201)
def create_topic(course_id: str, topic: TopicCreate):
    title = topic.title.strip()
    if not title:
        raise HTTPException(status_code=400, detail=EMPTY_TOPIC_TITLE_DETAIL)

    try:
        return courses_service.create_topic(course_id, title)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=EMPTY_TOPIC_TITLE_DETAIL,
        ) from exc
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail="Failed to create topic in Supabase",
        ) from exc


@router.get("/{course_id}/topics", response_model=list[TopicResponse])
def list_topics(course_id: str):
    try:
        return courses_service.list_topics(course_id)
    except SupabaseNotConfigured as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    except httpx.HTTPError as exc:
        raise HTTPException(
            status_code=502,
            detail="Failed to fetch topics from Supabase",
        ) from exc
