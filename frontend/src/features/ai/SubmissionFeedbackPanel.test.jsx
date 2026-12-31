import React from "react";
import { describe, it, expect, vi, afterEach } from "vitest";
import { render, screen, fireEvent, within, waitFor } from "@testing-library/react";
import SubmissionFeedbackPanel from "./SubmissionFeedbackPanel";
import * as feedbackApi from "./feedbackApi";

afterEach(() => {
  vi.restoreAllMocks();
});

describe("SubmissionFeedbackPanel", () => {
  it("renders lecturer comments, AI insights/recommendations, and attached files", () => {
    const onOpenAttachment = vi.fn();

    render(
      <SubmissionFeedbackPanel
        assignmentTitle="מטלה 2 - מודלים"
        feedbackItems={[
          {
            id: 1,
            author_type: "lecturer",
            comment_text: "עבודה מסודרת מאוד, כדאי לחדד את ההסבר על RLS.",
          },
          {
            id: 2,
            author_type: "ai",
            comment_text: "סיכום אוטומטי של המטלה",
            ai_insights: {
              insights: ["הכיסוי של מקרי הקצה טוב"],
              recommendations: ["להוסיף בדיקה עבור הרשאות משתמש"],
            },
          },
        ]}
        attachments={[
          {
            id: 10,
            file_name: "feedback-notes.pdf",
            storage_path: "feedback-files/user-1/sub-2/feedback-notes.pdf",
            size_bytes: 2048,
          },
        ]}
        onOpenAttachment={onOpenAttachment}
      />
    );

    expect(screen.getByText(/מטלה 2 - מודלים/)).toBeInTheDocument();
    expect(
      screen.getByText("עבודה מסודרת מאוד, כדאי לחדד את ההסבר על RLS.")
    ).toBeInTheDocument();
    expect(screen.getByText("הכיסוי של מקרי הקצה טוב")).toBeInTheDocument();
    expect(screen.getByText("להוסיף בדיקה עבור הרשאות משתמש")).toBeInTheDocument();
    expect(screen.getByText("feedback-notes.pdf")).toBeInTheDocument();
    expect(screen.getByText(/2\.0 KB/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "צפייה בקובץ" }));
    expect(onOpenAttachment).toHaveBeenCalledTimes(1);
  });

  it("shows empty states when no feedback or attachments exist", () => {
    render(<SubmissionFeedbackPanel assignmentTitle="מטלה ריקה" />);

    expect(
      screen.getByText("אין הערות מרצה להצגה עבור מטלה זו.")
    ).toBeInTheDocument();
    expect(
      screen.getByText("אין תובנות או המלצות AI זמינות עבור מטלה זו.")
    ).toBeInTheDocument();
    expect(
      screen.getByText("לא צורפו קבצי משוב למטלה זו.")
    ).toBeInTheDocument();
  });

  it("does not duplicate lecturer comment text into the AI section when ai_insights are present", () => {
    render(
      <SubmissionFeedbackPanel
        assignmentTitle="מטלה 3"
        feedbackItems={[
          {
            id: 3,
            author_type: "lecturer",
            comment_text: "Check step 2",
            ai_insights: { insights: ["Explain the formula"] },
          },
        ]}
      />
    );

    const lecturerMatches = screen.getAllByText("Check step 2");
    expect(lecturerMatches).toHaveLength(1);

    const lecturerSection = screen.getByLabelText("הערות מרצה");
    const aiSection = screen.getByLabelText("תובנות והמלצות AI");

    expect(within(lecturerSection).getByText("Check step 2")).toBeInTheDocument();
    expect(within(aiSection).queryByText("Check step 2")).not.toBeInTheDocument();
    expect(within(aiSection).getByText("Explain the formula")).toBeInTheDocument();
  });

  it("fetches the bundle and renders lecturer feedback, AI feedback, and attachments", async () => {
    const onOpenAttachment = vi.fn();
    const bundleSpy = vi.spyOn(feedbackApi, "getFeedbackBundle").mockResolvedValue({
      course_id: "course-a",
      lecturer_feedback: [
        {
          id: 10,
          body: "Great structure",
          attachments: [{ id: 1, file_name: "rubric.pdf", size_bytes: 1024 }],
        },
      ],
      ai_feedback: [
        {
          id: 11,
          body: "Add edge-case tests",
          attachments: [{ id: 2, file_name: "notes.md", size_bytes: 512 }],
        },
      ],
    });

    render(
      <SubmissionFeedbackPanel
        assignmentTitle="מטלה 4"
        assignmentId="a1"
        studentId="student-1"
        submissionId="sub-1"
        accessToken="token-123"
        onOpenAttachment={onOpenAttachment}
      />
    );

    await waitFor(() => {
      expect(screen.getByText("Great structure")).toBeInTheDocument();
      expect(screen.getByText("Add edge-case tests")).toBeInTheDocument();
    });

    expect(bundleSpy).toHaveBeenCalledWith(
      "a1",
      "student-1",
      "token-123",
      expect.objectContaining({ submissionId: "sub-1" })
    );

    expect(screen.getByText("rubric.pdf")).toBeInTheDocument();
    expect(screen.getByText(/1\.0 KB/)).toBeInTheDocument();
    expect(screen.getByText("notes.md")).toBeInTheDocument();
    expect(screen.getByText(/512 B/)).toBeInTheDocument();

    const buttons = screen.getAllByRole("button", { name: "צפייה בקובץ" });
    fireEvent.click(buttons[0]);
    expect(onOpenAttachment).toHaveBeenCalledWith(
      expect.objectContaining({ file_name: "rubric.pdf" })
    );
  });

  it("calls onSessionExpired on 401 when fetching the bundle", async () => {
    const onSessionExpired = vi.fn();
    vi.spyOn(feedbackApi, "getFeedbackBundle").mockRejectedValue(
      Object.assign(new Error("Unauthorized"), { status: 401 })
    );

    render(
      <SubmissionFeedbackPanel
        assignmentId="a1"
        studentId="student-1"
        accessToken="expired-token"
        onSessionExpired={onSessionExpired}
      />
    );

    await waitFor(() => {
      expect(onSessionExpired).toHaveBeenCalledTimes(1);
    });
  });

  it("shows an alert message on non-401 bundle errors", async () => {
    vi.spyOn(feedbackApi, "getFeedbackBundle").mockRejectedValue(
      new Error("המשוב לא נמצא. רעננו את הרשימה.")
    );

    render(
      <SubmissionFeedbackPanel
        assignmentId="a1"
        studentId="student-1"
        accessToken="token-123"
      />
    );

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(
        "המשוב לא נמצא. רעננו את הרשימה."
      );
    });
  });

  it("renders top-level insights and recommendations arrays on AI bundle entries", async () => {
    vi.spyOn(feedbackApi, "getFeedbackBundle").mockResolvedValue({
      submission_id: "sub-2",
      lecturer_feedback: [],
      ai_feedback: [
        {
          id: "ai-1",
          source_type: "ai",
          body: "Overall solid structure.",
          insights: ["Clear thesis statement"],
          recommendations: ["Add concrete benchmarks"],
          attachments: [],
        },
      ],
    });

    render(
      <SubmissionFeedbackPanel
        assignmentId="a-1"
        studentId="s-1"
        accessToken="token-1"
      />
    );

    expect(await screen.findByText("Overall solid structure.")).toBeInTheDocument();
    expect(screen.getByText("Clear thesis statement")).toBeInTheDocument();
    expect(screen.getByText("Add concrete benchmarks")).toBeInTheDocument();
  });

  it("clears stale bundle data and attachments when accessToken becomes null", async () => {
    vi.spyOn(feedbackApi, "getFeedbackBundle").mockResolvedValue({
      submission_id: "sub-1",
      lecturer_feedback: [
        {
          id: "lec-1",
          body: "Previous lecturer comment",
          attachments: [{ id: "att-1", file_name: "prev.pdf", size_bytes: 1024 }],
        },
      ],
      ai_feedback: [],
    });

    const { rerender } = render(
      <SubmissionFeedbackPanel
        assignmentId="a-1"
        studentId="s-1"
        accessToken="token-1"
      />
    );

    expect(await screen.findByText("Previous lecturer comment")).toBeInTheDocument();
    expect(screen.getByText("prev.pdf")).toBeInTheDocument();

    rerender(
      <SubmissionFeedbackPanel
        assignmentId="a-1"
        studentId="s-1"
        accessToken={null}
      />
    );

    await waitFor(() => {
      expect(screen.queryByText("Previous lecturer comment")).not.toBeInTheDocument();
      expect(screen.queryByText("prev.pdf")).not.toBeInTheDocument();
    });
  });

  it("clears stale bundle data and attachments when switching studentId or submissionId", async () => {
    vi.spyOn(feedbackApi, "getFeedbackBundle")
      .mockResolvedValueOnce({
        submission_id: "sub-1",
        lecturer_feedback: [
          {
            id: "lec-1",
            body: "Student 1 comment",
            attachments: [{ id: "att-1", file_name: "s1.pdf", size_bytes: 2048 }],
          },
        ],
        ai_feedback: [],
      })
      .mockResolvedValueOnce({
        submission_id: "sub-2",
        lecturer_feedback: [],
        ai_feedback: [],
      });

    const { rerender } = render(
      <SubmissionFeedbackPanel
        assignmentId="a-1"
        studentId="s-1"
        submissionId="sub-1"
        accessToken="token-1"
      />
    );

    expect(await screen.findByText("Student 1 comment")).toBeInTheDocument();
    expect(screen.getByText("s1.pdf")).toBeInTheDocument();

    rerender(
      <SubmissionFeedbackPanel
        assignmentId="a-1"
        studentId="s-2"
        submissionId="sub-2"
        accessToken="token-1"
      />
    );

    await waitFor(() => {
      expect(screen.queryByText("Student 1 comment")).not.toBeInTheDocument();
      expect(screen.queryByText("s1.pdf")).not.toBeInTheDocument();
    });
  });
it("shows loading state and aria-busy while fetching the feedback bundle", async () => {
    let resolveBundle;
    vi.spyOn(feedbackApi, "getFeedbackBundle").mockReturnValue(
      new Promise((resolve) => {
        resolveBundle = resolve;
      })
    );

    render(
      <SubmissionFeedbackPanel
        assignmentId="a-loading"
        studentId="s-loading"
        accessToken="token-1"
      />
    );

    const panel = screen.getByLabelText("משוב וקבצים מצורפים למטלה");
    expect(panel).toHaveAttribute("aria-busy", "true");
    expect(screen.getByRole("status")).toHaveTextContent("טוען משוב…");

    resolveBundle({
      lecturer_feedback: [{ id: "l1", body: "Loaded comment", attachments: [] }],
      ai_feedback: [],
    });

    expect(await screen.findByText("Loaded comment")).toBeInTheDocument();
    expect(panel).toHaveAttribute("aria-busy", "false");
  });

  it("disables and blocks unsupported attachment file types", () => {
    const onOpenAttachment = vi.fn();

    render(
      <SubmissionFeedbackPanel
        assignmentTitle="מטלה עם קובץ חסום"
        attachments={[
          {
            id: 99,
            file_name: "payload.exe",
            mime_type: "application/x-msdownload",
            size_bytes: 1024,
          },
        ]}
        onOpenAttachment={onOpenAttachment}
      />
    );

    expect(screen.getByText("payload.exe")).toBeInTheDocument();
    expect(screen.getByText(/סוג קובץ לא נתמך/)).toBeInTheDocument();

    const button = screen.getByRole("button", { name: "צפייה בקובץ" });
    expect(button).toBeDisabled();
    expect(onOpenAttachment).not.toHaveBeenCalled();
  });
});
