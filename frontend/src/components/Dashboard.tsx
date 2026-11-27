import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type {
  ApprovalHistory,
  ApprovalRequest,
  AttendanceSummary,
  Classroom,
  Enrollment,
  Membership,
  Student,
} from "../types";
import { EmptyState, ErrorBlock, LoadingBlock } from "./Feedback";
import { Icon } from "./Icon";

interface DashboardProps {
  token: string;
  schoolId: string;
  membership: Membership;
}

interface DashboardData {
  students: Student[];
  classes: Classroom[];
  enrollments: Enrollment[];
  attendance: AttendanceSummary | null;
  pending: ApprovalRequest[] | null;
  activity: ApprovalHistory[] | null;
  attendanceError: string | null;
  activityError: string | null;
}

const statusNames: Record<string, string> = {
  present: "Present",
  absent: "Absent",
  tardy: "Late",
  excused: "Excused",
};

const actionNames: Record<string, string> = {
  membership_role_grant: "Role access request",
  membership_role_change: "Role change",
  membership_deactivation: "Membership deactivation",
  student_deactivation: "Student deactivation",
  enrollment_status_change: "Enrollment status change",
};

function shortId(value: string) {
  return `${value.slice(0, 8)}…`;
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, { month: "short", day: "numeric" }).format(
    new Date(value),
  );
}

export function Dashboard({ token, schoolId, membership }: DashboardProps) {
  const [data, setData] = useState<DashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const isAdministrator = membership.role === "school_admin";
  const canViewAttendance = isAdministrator || membership.role === "teacher";

  const load = useCallback(async () => {
    try {
      const [students, classes, enrollments] = await Promise.all([
        api.students(token, schoolId),
        api.classes(token, schoolId),
        api.enrollments(token, schoolId),
      ]);
      const [attendanceResult, pendingResult, activityResult] = await Promise.all([
        canViewAttendance
          ? api.attendance(token, schoolId).then(
              (value) => ({ value, error: null }),
              (reason: unknown) => ({
                value: null,
                error: reason instanceof Error ? reason.message : "Attendance is unavailable.",
              }),
            )
          : Promise.resolve({ value: null, error: null }),
        isAdministrator
          ? api.pendingApprovals(token, schoolId).then(
              (value) => ({ value, error: null }),
              () => ({ value: null, error: "Pending approvals are unavailable." }),
            )
          : Promise.resolve({ value: null, error: null }),
        isAdministrator
          ? api.approvalHistory(token, schoolId).then(
              (value) => ({ value, error: null }),
              () => ({ value: null, error: "Recent activity is unavailable." }),
            )
          : Promise.resolve({ value: null, error: null }),
      ]);
      setData({
        students,
        classes,
        enrollments,
        attendance: attendanceResult.value,
        attendanceError: attendanceResult.error,
        pending: pendingResult.value,
        activity: activityResult.value,
        activityError: activityResult.error,
      });
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "School information is unavailable.");
    } finally {
      setLoading(false);
    }
  }, [canViewAttendance, isAdministrator, schoolId, token]);

  useEffect(() => {
    // Fetch live school data when this school-scoped dashboard mounts.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void load();
  }, [load]);

  if (loading) return <LoadingBlock />;
  if (error || !data) return <ErrorBlock message={error || "No dashboard data is available."} onRetry={() => { setError(null); setLoading(true); void load(); }} />;

  const activeEnrollments = data.enrollments.filter((entry) => entry.status === "active").length;
  const attendancePresent = data.attendance?.statuses.find((entry) => entry.status === "present")?.count ?? 0;
  const attendanceRate = data.attendance?.total_records
    ? Math.round((attendancePresent / data.attendance.total_records) * 100)
    : null;
  const latestActivity =
    data.activity?.flatMap((record) =>
      record.events.map((event) => ({ approval: record.approval, event })),
    ) ?? [];
  latestActivity.sort(
    (left, right) =>
      new Date(right.event.occurred_at).getTime() - new Date(left.event.occurred_at).getTime(),
  );

  return (
    <div className="page-stack">
      <section className="welcome-panel">
        <div>
          <div className="eyebrow"><Icon name="school" /> SCHOOL OVERVIEW</div>
          <h1>Your school, at a glance.</h1>
          <p>Keep track of day-to-day operations and the people who make your school thrive.</p>
        </div>
        <div className="welcome-date">
          <span className="date-icon"><Icon name="calendar" /></span>
          <span>
            <small>Today</small>
            <strong>{new Intl.DateTimeFormat(undefined, { weekday: "long", month: "long", day: "numeric" }).format(new Date())}</strong>
          </span>
        </div>
      </section>

      <section className="metric-grid" aria-label="School summary">
        <MetricCard label="Active students" value={data.students.length} note="Currently enrolled" icon="users" tone="blue" />
        <MetricCard label="Active classes" value={data.classes.length} note="Across your school" icon="school" tone="violet" />
        <MetricCard label="Active enrollments" value={activeEnrollments} note="Student-class placements" icon="grid" tone="green" />
        {isAdministrator && (
          <MetricCard
            label="Pending approvals"
            value={data.pending?.length ?? "—"}
            note={data.pending ? "Awaiting your decision" : "Approval inbox unavailable"}
            icon="inbox"
            tone="amber"
          />
        )}
      </section>

      <div className="dashboard-columns">
        <section className="surface-card attendance-card">
          <div className="section-heading">
            <div>
              <span className="eyebrow">ATTENDANCE</span>
              <h2>Attendance overview</h2>
            </div>
            <span className="period-chip">Last 30 days</span>
          </div>
          {!canViewAttendance ? (
            <EmptyState icon={<Icon name="shield" />} title="Restricted information">
              Attendance summaries are available to school administrators and teachers.
            </EmptyState>
          ) : data.attendanceError ? (
            <p className="inline-error" role="alert">{data.attendanceError}</p>
          ) : !data.attendance || data.attendance.total_records === 0 ? (
            <EmptyState icon={<Icon name="calendar" />} title="No attendance records yet">
              Attendance will appear here once records are available for this school.
            </EmptyState>
          ) : (
            <>
              <div className="attendance-total">
                <strong>{attendanceRate}%</strong>
                <span>of recorded attendance was marked present</span>
              </div>
              <div className="attendance-bars">
                {data.attendance.statuses.map(({ status, count }) => {
                  const percentage = Math.round((count / data.attendance!.total_records) * 100);
                  return (
                    <div className={`attendance-row attendance-${status}`} key={status}>
                      <div className="attendance-label">
                        <span><i />{statusNames[status] ?? status}</span>
                        <strong>{count}</strong>
                      </div>
                      <div
                        aria-label={`${statusNames[status] ?? status}: ${percentage}%`}
                        className="progress-track"
                        role="img"
                      >
                        <span style={{ width: `${percentage}%` }} />
                      </div>
                    </div>
                  );
                })}
              </div>
              <p className="subtle-copy">
                {data.attendance.total_records} attendance records · {formatDate(data.attendance.start_date)} – {formatDate(data.attendance.end_date)}
              </p>
            </>
          )}
        </section>

        <section className="surface-card activity-card">
          <div className="section-heading">
            <div>
              <span className="eyebrow">SCHOOL UPDATES</span>
              <h2>Recent activity</h2>
            </div>
            <Icon className="heading-icon" name="history" />
          </div>
          {!isAdministrator ? (
            <EmptyState icon={<Icon name="shield" />} title="Administrator access">
              Approval activity is available to school administrators.
            </EmptyState>
          ) : data.activityError ? (
            <p className="inline-error" role="alert">{data.activityError}</p>
          ) : latestActivity.length === 0 ? (
            <EmptyState icon={<Icon name="history" />} title="Nothing to report yet">
              Approval requests and decisions will show up here.
            </EmptyState>
          ) : (
            <div className="activity-list">
              {latestActivity.slice(0, 5).map(({ approval, event }) => (
                <div className="activity-item" key={event.id}>
                  <span className={`activity-dot event-${event.event}`} />
                  <div className="activity-copy">
                    <strong>{actionNames[approval.action] ?? approval.action}</strong>
                    <span>{event.event.replaceAll("_", " ")} · request {shortId(approval.id)}</span>
                  </div>
                  <time dateTime={event.occurred_at}>{formatDate(event.occurred_at)}</time>
                </div>
              ))}
            </div>
          )}
        </section>
      </div>
    </div>
  );
}

function MetricCard({
  label,
  value,
  note,
  icon,
  tone,
}: {
  label: string;
  value: number | string;
  note: string;
  icon: "users" | "school" | "grid" | "inbox";
  tone: string;
}) {
  return (
    <article className="metric-card">
      <div className={`metric-icon ${tone}`}><Icon name={icon} /></div>
      <span className="metric-label">{label}</span>
      <strong className="metric-value">{value}</strong>
      <span className="metric-note">{note}</span>
    </article>
  );
}
