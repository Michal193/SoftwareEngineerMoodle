import React from "react";
import { render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import GradeDashboard from "./GradeDashboard.jsx";

vi.mock("recharts", async () => {
  const actual = await vi.importActual("recharts");
  return {
    ...actual,
    ResponsiveContainer: ({ children }) => {
      if (!React.isValidElement(children)) {
        return children ?? null;
      }
      return React.cloneElement(children, { width: 500, height: 220 });
    },
  };
});

const sampleCourseGrades = [
  { id: "CS101", name: "Intro to Computer Science", average: 92 },
  { id: "MATH201", name: "Linear Algebra", average: 78 },
  { id: "SE301", name: "Software Engineering", average: 85 },
];

describe("GradeDashboard UI/UX layout", () => {
  it("renders the KPI tile, chart container, and a bar for each course", () => {
    const { container } = render(
      <GradeDashboard
        overallAverage={91.5}
        gradedCount={8}
        courseGrades={sampleCourseGrades}
      />
    );

    const kpiTile = screen.getByTestId("overall-average-kpi");
    expect(kpiTile).toHaveTextContent("Overall Average");
    expect(kpiTile).toHaveTextContent("91.5");

    const chartSlot = screen.getByTestId("grade-visual-chart");
    expect(chartSlot).toHaveTextContent("Course Average Breakdown");
    expect(
      screen.getByRole("img", { name: /course grade averages bar chart/i })
    ).toBeInTheDocument();

    const wrapper = container.querySelector(".recharts-wrapper");
    expect(wrapper).toBeInTheDocument();

    const barLayer = wrapper.querySelector(".recharts-bar-rectangles");
    expect(barLayer).toBeInTheDocument();

    const barShapes = wrapper.querySelectorAll(
      ".recharts-bar-rectangle, .recharts-bar-rectangles path, .recharts-bar-rectangles rect, path.recharts-rectangle"
    );
    expect(barShapes.length).toBeGreaterThanOrEqual(sampleCourseGrades.length);
  });

  it("shows empty states cleanly when no grades are available", () => {
    const { container } = render(
      <GradeDashboard overallAverage={null} gradedCount={0} courseGrades={[]} />
    );

    expect(screen.getByTestId("overall-average-kpi")).toHaveTextContent("No grades recorded yet");
    expect(screen.getByText(/no course grade data available for chart/i)).toBeInTheDocument();
    expect(container.querySelector(".recharts-bar-rectangles")).toBeNull();
  });
});