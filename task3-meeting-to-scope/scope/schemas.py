from typing import Literal, Optional
from pydantic import BaseModel, Field

Action = Literal["new", "modified", "removed", "unchanged"]


class ExtractedReq(BaseModel):
    match_id: Optional[str] = Field(default=None, description="existing REQ id this refers to, else null")
    title: str
    description: str
    quote: str = ""
    line: int = 0
    origin: Literal["explicit", "inferred"] = "explicit"
    status: Literal["confirmed", "unclear", "disputed"] = "unclear"
    priority: Literal["must", "should", "optional"] = "should"
    action: Action = "new"


class AnalystOut(BaseModel):
    requirements: list[ExtractedReq] = []
    open_questions: list[str] = []
    deadline: Optional[str] = None
    budget: Optional[str] = None
    decisions: list[str] = []


class FeasOut(BaseModel):
    category: Literal["existing_config", "existing_limited", "custom_development", "needs_clarification"]
    reasoning: str


class TaskEst(BaseModel):
    name: str
    low: float
    likely: float
    high: float
    assumption: str = ""


class EstOut(BaseModel):
    tasks: list[TaskEst]


class ScopeOut(BaseModel):
    objective: str
    current_problem: str
    proposed_solution: str
    acceptance: dict[str, list[str]] = {}
    exclusions: list[str] = []
    assumptions: list[str] = []
    client_responsibilities: list[str] = []
    risks: list[str] = []
