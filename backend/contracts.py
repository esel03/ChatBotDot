from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Profile(StrictModel):
    role: str = Field(max_length=1000)
    style: str = Field(max_length=1000)
    priorities: list[str] = Field(max_length=10)


class Decision(StrictModel):
    action: Literal["reply", "search", "summarize", "save_event", "recall_events"]
    query: str = Field(max_length=500)
    event: str = Field(max_length=2000)
    event_date: str = Field(max_length=100)
    related_event_ids: list[int] = Field(max_length=10)


class Answer(StrictModel):
    text: str = Field(min_length=1, max_length=4000)


class Source(StrictModel):
    title: str
    url: str
    excerpt: str


class Turn(StrictModel):
    id: str
    transcript: str
    text: str
    sources: list[Source]
    created_at: str
