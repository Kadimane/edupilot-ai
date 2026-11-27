import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import type { ApprovalAction, ApprovalRequest, Membership } from "../types";
import { EmptyState, ErrorBlock, LoadingBlock } from "./Feedback";
import { Icon } from "./Icon";

interface ApprovalsProps {
  token: string;
  schoolId: string;
  membership: Membership;
}

const actionLabels: Record<ApprovalAction, string> = {
  membership_role_grant: "Grant school access",
  membership_role_change: "Change member role",
  membership_deactivation: "Deactivate membership",
  student_deactivation: "Deactivate student",
  enrollment_status_change: "Change enrollment status",
};

function shortId(value: string) {
  return `${value.slice(0, 8)}…`;
}

function formatTime(value: string) {
  return new Intl.DateTimeFormat(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
    hour: "numeric",
    minute: "2-digit",
  }).format(new Date(value));
}

function requestDetails(request: ApprovalRequest) {
  if ("role" in request.payload) return `Requested role: ${String(request.payload.role).replaceAll("_", " ")}`;
  if ("status" in request.payload) return `Requested status: ${String(request.payload.status)}`;
  return null;
}

export function Approvals({ token, schoolId, membership }: ApprovalsProps) {
  const [requests, setRequests] = useState<ApprovalRequest[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [processingId, setProcessingId] = useState<string | null>(null);
  const [result, setResult] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setRequests(await api.pendingApprovals(token, schoolId));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The approval inbox could not be loaded.");
    } finally {
      setLoading(false);
    }
  }, [schoolId, token]);

  useEffect(() => {
    // Load the authorized inbox once the school context is mounted.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    if (membership.role === "school_admin") void load();
  }, [load, membership.role]);

  async function decide(request: ApprovalRequest, decision: "approve" | "reject") {
    if (processingId) return;
    setProcessingId(request.id);
    setError(null);
    setResult(null);
    try {
      const updated = await api.decideApproval(token, schoolId, request.id, decision);
      setRequests((current) => current?.filter((item) => item.id !== request.id) ?? []);
      const outcome = updated.outcome?.reason;
      setResult(
        `${actionLabels[request.action]} ${decision === "approve" ? "approved" : "rejected"} (${updated.status}).${typeof outcome === "string" && outcome ? ` ${outcome}` : ""}`,
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "The decision could not be submitted.");
    } finally {
      setProcessingId(null);
    }
  }

  if (membership.role !== "school_admin") {
    return (
      <div className="page-stack">
        <PageIntro eyebrow="SCHOOL OPERATIONS" title="Approval inbox" description="Review sensitive school changes before they take effect." />
        <div className="surface-card access-message">
          <Icon name="shield" />
          <div><h2>Administrator access required</h2><p>Only school administrators can review and decide approval requests.</p></div>
        </div>
      </div>
    );
  }

  return (
    <div className="page-stack">
      <PageIntro eyebrow="SCHOOL OPERATIONS" title="Approval inbox" description="Review sensitive school changes before they take effect." />
      {result && <div className="result-banner" role="status"><Icon name="check" />{result}<button aria-label="Dismiss result" onClick={() => setResult(null)} type="button"><Icon name="close" /></button></div>}
      {loading ? <LoadingBlock label="Loading approval requests…" /> : error && requests === null ? (
        <ErrorBlock message={error} onRetry={() => void load()} />
      ) : (
        <>
          {error && <div className="inline-error" role="alert">{error}</div>}
          {!requests?.length ? (
            <section className="surface-card">
              <EmptyState icon={<Icon name="inbox" />} title="You’re all caught up">
                New requests requiring an administrator decision will appear here.
              </EmptyState>
            </section>
          ) : (
            <section aria-label="Pending approval requests" className="approval-list">
              {requests.map((request) => {
                const ownRequest = request.requested_by_user_id === membership.user_id;
                const busy = processingId !== null;
                return (
                  <article className="surface-card approval-card" key={request.id}>
                    <div className="approval-card-main">
                      <span className="approval-icon"><Icon name="inbox" /></span>
                      <div className="approval-copy">
                        <div className="approval-title-line">
                          <h2>{actionLabels[request.action]}</h2>
                          <span className="status-pill status-pending">Pending</span>
                        </div>
                        <p>{requestDetails(request) ?? `Target record ${shortId(request.target_id)}`}</p>
                        <div className="approval-meta">
                          <span>Requested by <strong>{shortId(request.requested_by_user_id)}</strong></span>
                          <span><Icon name="calendar" />Created {formatTime(request.created_at)}</span>
                          <span className="expires"><Icon name="history" />Expires {formatTime(request.expires_at)}</span>
                        </div>
                        {ownRequest && <small className="approval-hint">A different administrator must approve your own request.</small>}
                      </div>
                    </div>
                    <div className="approval-actions">
                      <button
                        className="button button-secondary"
                        disabled={busy}
                        onClick={() => void decide(request, "reject")}
                        type="button"
                      >
                        {processingId === request.id ? "Processing…" : "Reject"}
                      </button>
                      <button
                        className="button button-primary"
                        disabled={busy || ownRequest}
                        onClick={() => void decide(request, "approve")}
                        type="button"
                      >
                        <Icon name="check" />Approve
                      </button>
                    </div>
                  </article>
                );
              })}
            </section>
          )}
        </>
      )}
    </div>
  );
}

export function PageIntro({
  eyebrow,
  title,
  description,
}: {
  eyebrow: string;
  title: string;
  description: string;
}) {
  return (
    <header className="page-intro">
      <span className="eyebrow">{eyebrow}</span>
      <h1>{title}</h1>
      <p>{description}</p>
    </header>
  );
}
