import React from "react";
import { describe, it, expect, vi } from "vitest";
import { render, screen, fireEvent } from "@testing-library/react";
import SubmissionFeedbackPanel from "./SubmissionFeedbackPanel";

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
    expect(screen.getByText("2.0 KB")).toBeInTheDocument();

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
});
