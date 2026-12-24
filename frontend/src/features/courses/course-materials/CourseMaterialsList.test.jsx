import { render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import CourseMaterialsList from "./CourseMaterialsList.jsx";

const courseId = "course-1";
const topic = {
  id: "topic-1",
  course_id: courseId,
  title: "שבוע 1: מבוא",
};

function material(id, title, topicId) {
  return {
    id,
    course_id: courseId,
    topic_id: topicId,
    title,
    file_name: `${id}.pdf`,
    file_url: `/materials/${id}.pdf`,
    created_at: "2026-12-01T14:30:00Z",
  };
}

function mockCourseApi(materials) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url) => {
      const data = String(url).endsWith("/topics") ? [topic] : materials;
      return Response.json(data);
    })
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("CourseMaterialsList unassigned materials", () => {
  it("renders a course with only unassigned materials in a separate group", async () => {
    mockCourseApi([material("material-1", "קובץ ללא נושא", null)]);

    render(<CourseMaterialsList courseId={courseId} useMock={false} />);

    const group = await screen.findByRole("heading", {
      name: "חומרי לימוד ללא נושא",
    });
    expect(within(group.parentElement).getByText("קובץ ללא נושא")).toBeVisible();
    expect(screen.getByRole("heading", { name: topic.title })).toBeVisible();
    expect(screen.getAllByRole("button", { name: "הורדה" })).toHaveLength(1);
  });

  it("renders unassigned materials alongside materials assigned to a topic", async () => {
    mockCourseApi([
      material("material-1", "קובץ משויך", topic.id),
      material("material-2", "קובץ ללא נושא", null),
    ]);

    render(<CourseMaterialsList courseId={courseId} useMock={false} />);

    const topicHeading = await screen.findByRole("heading", { name: topic.title });
    const unassignedHeading = screen.getByRole("heading", {
      name: "חומרי לימוד ללא נושא",
    });
    expect(within(topicHeading.parentElement).getByText("קובץ משויך")).toBeVisible();
    expect(within(unassignedHeading.parentElement).getByText("קובץ ללא נושא")).toBeVisible();
    expect(screen.getAllByRole("button", { name: "הורדה" })).toHaveLength(2);
  });
});
