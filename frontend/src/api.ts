import type {
  AIChatMessage,
  AIChatResponse,
  ApprovalHistory,
  ApprovalRequest,
  AttendanceSummary,
  Classroom,
  Enrollment,
  Membership,
  School,
  Student,
} from "./types";

const apiBaseUrl = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/$/, "");

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function request<T>(
  path: string,
  token: string,
  init?: RequestInit,
): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiBaseUrl}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        Authorization: `Bearer ${token}`,
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
    });
  } catch {
    throw new ApiError("Could not reach the EduPilot API. Check the backend URL and try again.", 0);
  }

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const body: unknown = await response.json();
      if (typeof body === "object" && body !== null && "detail" in body) {
        const detail = body.detail;
        message = typeof detail === "string" ? detail : JSON.stringify(detail);
      }
    } catch {
      message = response.statusText || message;
    }
    throw new ApiError(message, response.status);
  }
  if (response.status === 204) return undefined as T;
  return (await response.json()) as T;
}

const schoolPath = (schoolId: string) => `/schools/${encodeURIComponent(schoolId)}`;

export const api = {
  schools: (token: string) => request<School[]>("/schools", token),
  membership: (token: string, schoolId: string) =>
    request<Membership>(`${schoolPath(schoolId)}/membership`, token),
  students: (token: string, schoolId: string) =>
    request<Student[]>(`${schoolPath(schoolId)}/students`, token),
  classes: (token: string, schoolId: string) =>
    request<Classroom[]>(`${schoolPath(schoolId)}/classes`, token),
  enrollments: (token: string, schoolId: string) =>
    request<Enrollment[]>(`${schoolPath(schoolId)}/enrollments`, token),
  attendance: (token: string, schoolId: string) =>
    request<AttendanceSummary>(`${schoolPath(schoolId)}/attendance/summary`, token),
  pendingApprovals: (token: string, schoolId: string) =>
    request<ApprovalRequest[]>(`${schoolPath(schoolId)}/approvals/pending`, token),
  approvalHistory: (token: string, schoolId: string) =>
    request<ApprovalHistory[]>(`${schoolPath(schoolId)}/approvals/history`, token),
  decideApproval: (
    token: string,
    schoolId: string,
    approvalId: string,
    decision: "approve" | "reject",
  ) =>
    request<ApprovalRequest>(
      `${schoolPath(schoolId)}/approvals/${encodeURIComponent(approvalId)}/${decision}`,
      token,
      { method: "POST", body: JSON.stringify({}) },
    ),
  chat: (token: string, schoolId: string, message: string, history: AIChatMessage[]) =>
    request<AIChatResponse>(`${schoolPath(schoolId)}/ai/chat`, token, {
      method: "POST",
      body: JSON.stringify({ message, history }),
    }),
};
