from typing import Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

Role = Literal["ADMIN", "OPERATOR", "MANAGER", "PARTICIPANT"]
TaskStatus = Literal["TODO", "IN_PROGRESS", "DONE", "CANCELLED"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Strict):
    email: str = Field(max_length=254)
    password: str = Field(max_length=256)


class UserCreate(Strict):
    email: str = Field(
        min_length=3, max_length=254, pattern=r"^[^\s@]+@[^\s@]+\.[^\s@]+$"
    )
    full_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=12, max_length=256)
    role: Role


class UserPatch(Strict):
    role: Role | None = None
    active: bool | None = None


class MeetingCreate(Strict):
    title: str = Field(min_length=1, max_length=300)
    description: str = Field(default="", max_length=10000)
    meeting_date: AwareDatetime
    language: str | None = Field(default=None, max_length=20)
    retention_until: AwareDatetime | None = None


class MeetingPatch(Strict):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=10000)
    meeting_date: AwareDatetime | None = None
    retention_until: AwareDatetime | None = None


class ParticipantInput(Strict):
    full_name: str = Field(min_length=1, max_length=200)
    position: str | None = Field(default=None, max_length=200)
    organization: str | None = Field(default=None, max_length=200)
    user_id: str | None = None
    speaker_id: str | None = Field(default=None, max_length=80)


class SegmentPatch(Strict):
    text: str = Field(min_length=1, max_length=20000)


class Evidence(Strict):
    evidence_segment_ids: list[str] = Field(min_length=1, max_length=100)


class Agenda(Evidence):
    title: str = Field(min_length=1, max_length=500)
    summary: str = Field(max_length=20000)


class DecisionInput(Evidence):
    text: str = Field(min_length=1, max_length=20000)
    confidence: float = Field(ge=0, le=1)
    requires_review: bool = True


class ActionInput(Evidence):
    description: str = Field(min_length=1, max_length=20000)
    assignee_name: str | None = Field(default=None, max_length=200)
    deadline: AwareDatetime | None = None
    confidence: float = Field(ge=0, le=1)
    requires_review: bool = True


class MeetingAnalysis(Strict):
    agenda_items: list[Agenda] = Field(max_length=100)
    discussion_summary: str = Field(max_length=100000)
    decisions: list[DecisionInput] = Field(max_length=200)
    action_items: list[ActionInput] = Field(max_length=200)
    final_summary: str = Field(max_length=100000)
    warnings: list[str] = Field(max_length=100)


class EditableAction(ActionInput):
    id: str | None = None
    participant_id: str | None = None
    status: TaskStatus = "TODO"


class ProtocolPatch(MeetingAnalysis):
    action_items: list[EditableAction] = Field(max_length=200)
    version: int


class TaskPatch(Strict):
    status: TaskStatus


class Review(Strict):
    version: int
    note: str = Field(default="", max_length=5000)


class Process(Strict):
    mode: Literal["FULL", "ANALYSIS"] = "FULL"


class AccessInput(Strict):
    user_id: str
    can_edit: bool = False


class ASRSegment(Strict):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    text: str = Field(min_length=1)

    @model_validator(mode="after")
    def times(self):
        if self.end <= self.start:
            raise ValueError("Invalid timestamps")
        return self


class TranscriptionResult(Strict):
    language: str | None
    duration: float = Field(gt=0)
    segments: list[ASRSegment] = Field(min_length=1)


class SpeakerTurn(Strict):
    speaker_id: str = Field(min_length=1, max_length=80)
    start: float = Field(ge=0)
    end: float = Field(gt=0)

    @model_validator(mode="after")
    def times(self):
        if self.end <= self.start:
            raise ValueError("Invalid timestamps")
        return self
