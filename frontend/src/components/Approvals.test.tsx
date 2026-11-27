import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api";
import type { ApprovalRequest, Membership } from "../types";
import { Approvals } from "./Approvals";

vi.mock("../api", () => ({
  api: {
    pendingApprovals: vi.fn(),
    decideApproval: vi.fn(),
  },
}));

const request: ApprovalRequest = {
  id: "approval-12345678",
  school_id: "school-1",
  requested_by_user_id: "requester-12345678",
  action: "student_deactivation",
  target_id: "student-12345678",
  payload: {},
  status: "pending",
  expires_at: "2026-12-01T10:00:00Z",
  decided_by_user_id: null,
  decided_at: null,
  outcome: null,
  created_at: "2026-11-27T10:00:00Z",
  updated_at: "2026-11-27T10:00:00Z",
};

const administrator: Membership = {
  id: "membership-1",
  school_id: "school-1",
  user_id: "administrator-1",
  role: "school_admin",
  is_active: true,
};

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((accept) => {
    resolve = accept;
  });
  return { promise, resolve };
}

describe("approval inbox", () => {
  beforeEach(() => {
    vi.mocked(api.pendingApprovals).mockResolvedValue([request]);
    vi.mocked(api.decideApproval).mockReset();
  });

  it("submits a single approval and displays the server decision", async () => {
    const user = userEvent.setup();
    const decision = deferred<ApprovalRequest>();
    vi.mocked(api.decideApproval).mockReturnValue(decision.promise);
    render(<Approvals membership={administrator} schoolId="school-1" token="token" />);

    await screen.findByText("Deactivate student");
    const approveButton = screen.getByRole("button", { name: "Approve" });
    await user.click(approveButton);

    expect(api.decideApproval).toHaveBeenCalledTimes(1);
    expect(api.decideApproval).toHaveBeenCalledWith(
      "token",
      "school-1",
      request.id,
      "approve",
    );
    expect(approveButton).toBeDisabled();
    fireEvent.click(approveButton);
    expect(api.decideApproval).toHaveBeenCalledTimes(1);

    decision.resolve({ ...request, status: "executed", outcome: { status: "executed" } });
    expect(await screen.findByRole("status")).toHaveTextContent("approved (executed)");
    await waitFor(() => expect(screen.getByText("You’re all caught up")).toBeInTheDocument());
  });

  it("prevents an administrator from approving their own request", async () => {
    vi.mocked(api.pendingApprovals).mockResolvedValue([
      { ...request, requested_by_user_id: administrator.user_id },
    ]);
    render(<Approvals membership={administrator} schoolId="school-1" token="token" />);

    expect(await screen.findByText(/different administrator must approve/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Approve" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "Reject" })).toBeEnabled();
    expect(api.decideApproval).not.toHaveBeenCalled();
  });

  it("keeps decisions unavailable to non-administrators", async () => {
    render(
      <Approvals
        membership={{ ...administrator, role: "teacher" }}
        schoolId="school-1"
        token="token"
      />,
    );

    expect(screen.getByText("Administrator access required")).toBeInTheDocument();
    expect(api.pendingApprovals).not.toHaveBeenCalled();
  });
});
