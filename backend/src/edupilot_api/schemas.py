"""HTTP request and response schemas, separate from ORM mappings."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

MembershipRole = Literal["school_admin", "teacher", "staff"]
EnrollmentStatus = Literal["pending", "active", "withdrawn", "completed"]
AttendanceStatus = Literal["present", "absent", "tardy", "excused"]
GuardianRelationshipType = Literal[
    "parent", "grandparent", "sibling", "foster_parent", "legal_guardian", "other"
]


class ORMResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class AIChatHistoryMessage(BaseModel):
    model_config = ConfigDict(extra="forbid")

    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=1000)


class AIChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    history: list[AIChatHistoryMessage] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def limit_conversation_size(self) -> "AIChatRequest":
        if sum(len(item.content) for item in self.history) > 6000:
            raise ValueError("Conversation history is too long")
        return self


class AIChatResponse(BaseModel):
    message: str
    model: str


SensitiveAction = Literal[
    "membership_role_grant",
    "membership_role_change",
    "membership_deactivation",
    "student_deactivation",
    "enrollment_status_change",
]
ApprovalStatus = Literal["pending", "executed", "rejected", "expired"]


class ApprovalRequestCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: SensitiveAction
    target_id: UUID
    role: MembershipRole | None = None
    status: EnrollmentStatus | None = None
    end_date: date | None = None

    @model_validator(mode="after")
    def validate_action_payload(self) -> "ApprovalRequestCreate":
        if self.action in ("membership_role_grant", "membership_role_change"):
            valid = self.role is not None and self.status is None and self.end_date is None
        elif self.action == "enrollment_status_change":
            valid = self.role is None and self.status is not None
        else:
            valid = self.role is None and self.status is None and self.end_date is None
        if not valid:
            raise ValueError("Fields do not match the approval action")
        return self


class ApprovalDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=500)


class ApprovalRequestResponse(ORMResponse):
    id: UUID
    school_id: UUID
    requested_by_user_id: UUID
    action: SensitiveAction
    target_id: UUID
    payload: dict[str, object]
    status: ApprovalStatus
    expires_at: datetime
    decided_by_user_id: UUID | None
    decided_at: datetime | None
    outcome: dict[str, object] | None
    created_at: datetime
    updated_at: datetime


class ApprovalAuditResponse(ORMResponse):
    id: UUID
    approval_request_id: UUID
    actor_user_id: UUID | None
    actor_type: Literal["user", "system"]
    event: Literal["request_created", "approved", "executed", "rejected", "expired"]
    decision: str | None
    occurred_at: datetime
    outcome: dict[str, object]


class ApprovalHistoryResponse(BaseModel):
    approval: ApprovalRequestResponse
    events: list[ApprovalAuditResponse]


class SchoolResponse(ORMResponse):
    id: UUID
    slug: str
    name: str
    is_active: bool


class MembershipResponse(ORMResponse):
    id: UUID
    school_id: UUID
    user_id: UUID
    role: MembershipRole
    is_active: bool


class MembershipCreate(BaseModel):
    user_id: UUID
    role: MembershipRole


class MembershipRoleUpdate(BaseModel):
    role: MembershipRole


class StudentCreate(BaseModel):
    student_identifier: str = Field(min_length=1, max_length=100)
    display_name: str = Field(min_length=1, max_length=200)


class StudentResponse(ORMResponse):
    id: UUID
    school_id: UUID
    student_identifier: str
    display_name: str
    is_active: bool


class StudentUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    is_active: bool | None = None


class GuardianCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    phone_number: str | None = Field(default=None, max_length=40)
    email: str | None = Field(default=None, max_length=320)


class GuardianResponse(ORMResponse):
    id: UUID
    school_id: UUID
    name: str
    phone_number: str | None
    email: str | None
    is_active: bool


class StudentGuardianCreate(BaseModel):
    guardian_id: UUID
    relationship_type: GuardianRelationshipType


class StudentGuardianResponse(ORMResponse):
    id: UUID
    school_id: UUID
    student_id: UUID
    guardian_id: UUID
    relationship_type: GuardianRelationshipType
    is_active: bool


class ClassCreate(BaseModel):
    class_identifier: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    teacher_membership_id: UUID | None = None


class ClassResponse(ORMResponse):
    id: UUID
    school_id: UUID
    class_identifier: str
    name: str
    teacher_membership_id: UUID | None
    is_active: bool


class EnrollmentCreate(BaseModel):
    student_id: UUID
    class_id: UUID
    status: EnrollmentStatus = "pending"
    start_date: date | None = None
    end_date: date | None = None


class EnrollmentUpdate(BaseModel):
    status: EnrollmentStatus
    end_date: date | None = None


class EnrollmentResponse(ORMResponse):
    id: UUID
    school_id: UUID
    student_id: UUID
    class_id: UUID
    status: EnrollmentStatus
    start_date: date | None
    end_date: date | None
    created_at: datetime
    updated_at: datetime


class AttendanceStatusCount(BaseModel):
    status: AttendanceStatus
    count: int


class AttendanceSummaryResponse(BaseModel):
    start_date: date
    end_date: date
    total_records: int
    statuses: list[AttendanceStatusCount]
