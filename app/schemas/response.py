
# app/schemas/response.py

from typing import Optional
from pydantic import BaseModel


class OptionSchema(BaseModel):

    option: str
    option_number: int
    text: str


class QuestionSchema(BaseModel):

    question_id: Optional[str] = None
    section: str
    question: str
    options: list[OptionSchema]
    option_ids: dict[str, str]
    your_answer: Optional[str] = None
    correct_answer: Optional[str] = None
    result: str
    marks: float


class SummarySchema(BaseModel):

    total_questions: int
    attempted: int
    correct: int
    wrong: int
    skipped: int
    unknown: int
    positive_marks: float
    negative_marks: float
    final_marks: float
    accuracy: float


class SectionSchema(BaseModel):

    section_name: str
    summary: SummarySchema


class MarkingSchemeSchema(BaseModel):

    correct_mark: float
    negative_mark: float


class AnalysisDataSchema(BaseModel):

    source: str
    marking_scheme: MarkingSchemeSchema
    summary: SummarySchema
    sections: list[SectionSchema]
    questions: list[QuestionSchema]


class APIResponse(BaseModel):

    success: bool
    message: str
    data: dict
