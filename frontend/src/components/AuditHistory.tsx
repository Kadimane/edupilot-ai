import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { ApprovalAction, ApprovalHistory, Membership } from "../types";
import { EmptyState, ErrorBlock, LoadingBlock } from "./Feedback";
import { Icon } from "./Icon";
import { PageIntro } from "./Approvals";

interface AuditHistoryProps {
  token: string;
  schoolId: string;
  membership: Membership;
}

const actionNames: Record<ApprovalAction, string> = {
  membership_role_grant: "School access request",
  membership_role_change: "Member role change",
  membership_deactivation: "Membership deactivation",
  student_deactivation: "Student deactivation",
  enrollment_status_change: "Enrollment status change",
};

function formatTime(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(value));
}

export function AuditHistory({ token, schoolId, membership }: AuditHistoryProps) {
  const [history, setHistory] = useState<ApprovalHistory[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setHistory(await api.approvalHistory(token, schoolId));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Approval history could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [schoolId, token]);

  useEffect(() => {
    // Load scoped audit records only after the administrator context is mounted.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (membership.role === "school_admin") void load();
  }, [load, membership.role]);

  return (
    <div className="page-stack">
      <PageIntro eyebrow="GOVERNANCE" title="Audit history" description="A school-scoped record of approval requests, decisions, and outcomes." />
      {membership.role !== "school_admin" ? (
        <div className="surface-card access-message"><Icon name="shield" /><div><h2>Administrator access required</h2><p>Audit records are available only to school administrators.</p></div></div>
      ) : loading ? (
        <LoadingBlock label="Loading approval history…" />
      ) : error ? (
        <ErrorBlock message={error} onRetry={() => void load()} />
      ) : !history?.length ? (
        <section className="surface-card">
          <EmptyState icon={<Icon name="history" />} title="No approval history yet">
            Approval requests and their outcomes will appear here.
          </EmptyState>
        </section>
      ) : (
        <section aria-label="School approval audit history" className="surface-card audit-table-card">
          <div className="audit-table-head"><span>Request</span><span>Requester</span><span>Status</span><span>Last event</span></div>
          <div className="audit-list">
            {history.map(({ approval, events }) => {
              const lastEvent = events.at(-1);
              const outcome = approval.outcome?.reason;
              return (
                <article className="audit-entry" key={approval.id}>
                  <div className="audit-summary">
                    <div className="audit-action"><span className={`audit-event-icon event-${lastEvent?.event ?? "request_created"}`}><Icon name={lastEvent?.event === "executed" ? "check" : "history"} /></span><span><strong>{actionNames[approval.action]}</strong><small>Request {approval.id.slice(0, 8)}… · target {approval.target_id.slice(0, 8)}…</small></span></div>
                    <span className="audit-requester">{approval.requested_by_user_id.slice(0, 8)}…</span>
                    <span className={`status-pill status-${approval.status}`}>{approval.status}</span>
                    <span className="audit-time">{lastEvent ? formatTime(lastEvent.occurred_at) : formatTime(approval.created_at)}</span>
                  </div>
                  {typeof outcome === "string" && outcome && <p className="audit-outcome">{outcome}</p>}
                  <div className="audit-timeline">
                    {events.map((event) => (
                      <div className="audit-event" key={event.id}>
                        <span className={`timeline-dot event-${event.event}`} />
                        <span>{event.event.replaceAll("_", " ")}</span>
                        <time dateTime={event.occurred_at}>{formatTime(event.occurred_at)}</time>
                        {event.actor_type === "user" && event.actor_user_id && (
                          <small>by {event.actor_user_id.slice(0, 8)}…</small>
                        )}
                      </div>
                    ))}
                  </div>
                </article>
              );
            })}
          </div>
          <p className="audit-note">Showing the 100 most recent approval requests. Records are limited to this school and your administrator permissions.</p>
        </section>
      )}
    </div>
  );
}
