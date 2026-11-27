export type MembershipRole = "school_admin" | "teacher" | "staff";
export type EnrollmentStatus = "pending" | "active" | "withdrawn" | "completed";
export type AttendanceStatus = "present" | "absent" | "tardy" | "excused";
export type ApprovalStatus = "pending" | "executed" | "rejected" | "expired";

export interface School {
  id: string;
  slug: string;
  name: string;
  is_active: boolean;
}

export interface Membership {
  id: string;
  school_id: string;
  user_id: string;
  role: MembershipRole;
  is_active: boolean;
}

export interface Student {
  id: string;
  school_id: string;
  student_identifier: string;
  display_name: string;
  is_active: boolean;
}

export interface Classroom {
  id: string;
  school_id: string;
  class_identifier: string;
  name: string;
  teacher_membership_id: string | null;
  is_active: boolean;
}

export interface Enrollment {
  id: string;
  school_id: string;
  student_id: string;
  class_id: string;
  status: EnrollmentStatus;
  start_date: string | null;
  end_date: string | null;
  created_at: string;
  updated_at: string;
}

export interface AttendanceSummary {
  start_date: string;
  end_date: string;
  total_records: number;
  statuses: { status: AttendanceStatus; count: number }[];
}

export type ApprovalAction =
  | "membership_role_grant"
  | "membership_role_change"
  | "membership_deactivation"
  | "student_deactivation"
  | "enrollment_status_change";

export interface ApprovalRequest {
  id: string;
  school_id: string;
  requested_by_user_id: string;
  action: ApprovalAction;
  target_id: string;
  payload: Record<string, unknown>;
  status: ApprovalStatus;
  expires_at: string;
  decided_by_user_id: string | null;
  decided_at: string | null;
  outcome: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface ApprovalAuditEvent {
  id: string;
  approval_request_id: string;
  actor_user_id: string | null;
  actor_type: "user" | "system";
  event: "request_created" | "approved" | "executed" | "rejected" | "expired";
  decision: string | null;
  occurred_at: string;
  outcome: Record<string, unknown>;
}

export interface ApprovalHistory {
  approval: ApprovalRequest;
  events: ApprovalAuditEvent[];
}

export interface AIChatMessage {
  role: "user" | "assistant";
  content: string;
}

export interface AIChatResponse {
  message: string;
  model: string;
}
