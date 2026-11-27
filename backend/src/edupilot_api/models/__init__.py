"""SQLAlchemy ORM models and metadata registration."""

from edupilot_api.models.approval import ApprovalAuditEvent, ApprovalRequest
from edupilot_api.models.assessment import Assessment, Grade
from edupilot_api.models.attendance import AttendanceRecord
from edupilot_api.models.base import Base
from edupilot_api.models.classroom import Class
from edupilot_api.models.enrollment import Enrollment
from edupilot_api.models.guardian import Guardian, StudentGuardian
from edupilot_api.models.membership import SchoolMembership
from edupilot_api.models.school import School
from edupilot_api.models.student import Student
from edupilot_api.models.user import User

__all__ = [
    "Assessment",
    "ApprovalAuditEvent",
    "ApprovalRequest",
    "AttendanceRecord",
    "Base",
    "Class",
    "Enrollment",
    "Grade",
    "Guardian",
    "School",
    "SchoolMembership",
    "Student",
    "StudentGuardian",
    "User",
]
