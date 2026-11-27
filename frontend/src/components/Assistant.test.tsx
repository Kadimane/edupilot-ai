import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "../api";
import { Assistant } from "./Assistant";

vi.mock("../api", () => ({
  api: {
    chat: vi.fn(),
  },
}));

describe("AI assistant", () => {
  beforeEach(() => {
    vi.mocked(api.chat).mockReset();
  });

  it("sends a question, shows the tool-backed answer, and retains session history", async () => {
    const user = userEvent.setup();
    vi.mocked(api.chat)
      .mockResolvedValueOnce({ message: "There are 4 active classes.", model: "test-model" })
      .mockResolvedValueOnce({ message: "The school has 12 students.", model: "test-model" });
    render(<Assistant schoolId="school-1" token="token" />);

    const input = screen.getByRole("textbox", { name: "Ask EduPilot a question" });
    await user.type(input, "How many active classes do we have?");
    await user.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByText("There are 4 active classes.")).toBeInTheDocument();
    await user.type(input, "How many students are there?");
    await user.click(screen.getByRole("button", { name: "Send message" }));

    expect(await screen.findByText("The school has 12 students.")).toBeInTheDocument();
    expect(api.chat).toHaveBeenLastCalledWith("token", "school-1", "How many students are there?", [
      { role: "user", content: "How many active classes do we have?" },
      { role: "assistant", content: "There are 4 active classes." },
    ]);
  });

  it("shows loading and API errors without inventing an answer", async () => {
    const user = userEvent.setup();
    let rejectRequest!: (reason: Error) => void;
    vi.mocked(api.chat).mockReturnValue(
      new Promise((_, reject) => {
        rejectRequest = reject;
      }),
    );
    render(<Assistant schoolId="school-1" token="token" />);
    await user.type(
      screen.getByRole("textbox", { name: "Ask EduPilot a question" }),
      "Show attendance",
    );
    await user.click(screen.getByRole("button", { name: "Send message" }));
    expect(screen.getByRole("status")).toHaveTextContent("Looking across your school data");
    rejectRequest(new Error("AI assistant is not configured"));

    expect(await screen.findByRole("alert")).toHaveTextContent("AI assistant is not configured");
    expect(screen.queryByText(/Here is your attendance/i)).not.toBeInTheDocument();
  });
});
