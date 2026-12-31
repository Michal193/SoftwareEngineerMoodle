import React from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

const SAMPLE_COURSES = [
  { id: "CS101", name: "Intro to Computer Science", average: 92 },
  { id: "CS201", name: "Data Structures", average: 86 },
  { id: "CS301", name: "Algorithms", average: 89 },
  { id: "CS305", name: "Software Engineering", average: 94 },
];

export default function GradeDashboard({
  overallAverage = 90.3,
  gradedCount = 12,
  courseGrades = SAMPLE_COURSES,
  loading = false,
  error = null,
}) {
  const hasAverage = typeof overallAverage === "number" && !Number.isNaN(overallAverage);
  const formattedAverage = hasAverage ? overallAverage.toFixed(1) : "—";

  const chartData = courseGrades.map((course) => ({
    id: course.id,
    name: course.name,
    average: Math.max(0, Math.min(100, Number(course.average) || 0)),
  }));

  return (
    <section
      aria-label="Grade Dashboard"
      style={{
        border: "1px solid #d1d5db",
        borderRadius: "10px",
        padding: "20px",
        marginBottom: "16px",
        backgroundColor: "#ffffff",
      }}
    >
      {/* Header */}
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginBottom: "16px",
          flexWrap: "wrap",
          gap: "8px",
        }}
      >
        <div>
          <h2 style={{ margin: 0, fontSize: "1.25rem", color: "#111827" }}>
            Grade Dashboard
          </h2>
          <p style={{ margin: "4px 0 0", fontSize: "0.875rem", color: "#6b7280" }}>
            Overall academic average and visual grade distribution
          </p>
        </div>
        <span
          style={{
            fontSize: "0.75rem",
            fontWeight: 600,
            padding: "4px 10px",
            borderRadius: "999px",
            backgroundColor: "#eff6ff",
            color: "#1d4ed8",
            border: "1px solid #bfdbfe",
          }}
        >
          {gradedCount} Graded Items
        </span>
      </div>

      {error && (
        <div
          role="alert"
          style={{
            padding: "10px 12px",
            marginBottom: "16px",
            borderRadius: "6px",
            backgroundColor: "#fef2f2",
            color: "#991b1b",
            border: "1px solid #fecaca",
          }}
        >
          {error}
        </div>
      )}

      {/* Main 2-Column Responsive Layout: Central KPI Tile + Visual Chart Slot */}
      <div
        style={{
          display: "grid",
          gridTemplateColumns: "repeat(auto-fit, minmax(260px, 1fr))",
          gap: "16px",
          alignItems: "stretch",
        }}
      >
        {/* Dedicated Slot 1: Central Overall Average KPI Tile */}
        <div
          data-testid="overall-average-kpi"
          style={{
            display: "flex",
            flexDirection: "column",
            justifyContent: "center",
            alignItems: "center",
            textAlign: "center",
            padding: "24px 16px",
            borderRadius: "10px",
            background: "linear-gradient(135deg, #1e3a8a 0%, #2563eb 100%)",
            color: "#ffffff",
            boxShadow: "0 2px 6px rgba(37, 99, 235, 0.2)",
          }}
        >
          <span
            style={{
              fontSize: "0.8rem",
              textTransform: "uppercase",
              letterSpacing: "0.06em",
              opacity: 0.9,
              marginBottom: "8px",
            }}
          >
            Overall Average
          </span>

          <div
            style={{
              fontSize: "3rem",
              fontWeight: 700,
              lineHeight: 1.1,
              marginBottom: "8px",
            }}
          >
            {loading ? "..." : formattedAverage}
          </div>

          <span
            style={{
              fontSize: "0.85rem",
              padding: "3px 10px",
              borderRadius: "999px",
              backgroundColor: "rgba(255, 255, 255, 0.18)",
            }}
          >
            {hasAverage && overallAverage >= 85
              ? "Dean's List Standing"
              : hasAverage
              ? "Good Standing"
              : "No grades recorded yet"}
          </span>
        </div>

        {/* Dedicated Slot 2: Visual Chart Container */}
        <div
          data-testid="grade-visual-chart"
          style={{
            display: "flex",
            flexDirection: "column",
            justifyContent: "space-between",
            padding: "16px",
            borderRadius: "10px",
            border: "1px solid #e5e7eb",
            backgroundColor: "#f9fafb",
          }}
        >
          <div
            style={{
              display: "flex",
              justifyContent: "space-between",
              alignItems: "center",
              marginBottom: "12px",
            }}
          >
            <h3 style={{ margin: 0, fontSize: "0.95rem", color: "#1f2937" }}>
              Course Average Breakdown
            </h3>
            <span style={{ fontSize: "0.75rem", color: "#6b7280" }}>Scale 0–100</span>
          </div>

          {loading ? (
            <p role="status" style={{ color: "#6b7280", margin: "auto 0" }}>
              Loading chart...
            </p>
          ) : chartData.length === 0 ? (
            <p style={{ color: "#6b7280", margin: "auto 0" }}>
              No course grade data available for chart.
            </p>
          ) : (
            <div
              role="img"
              aria-label="Course grade averages bar chart"
              style={{ width: "100%", height: "220px" }}
            >
              <ResponsiveContainer width="100%" height="100%">
                <BarChart
                  data={chartData}
                  margin={{ top: 8, right: 12, left: -16, bottom: 4 }}
                >
                  <CartesianGrid strokeDasharray="3 3" stroke="#e5e7eb" />
                  <XAxis dataKey="id" tick={{ fontSize: 12, fill: "#374151" }} />
                  <YAxis domain={[0, 100]} tick={{ fontSize: 12, fill: "#6b7280" }} />
                  <Tooltip
                    formatter={(value) => [`${value}%`, "Average"]}
                    labelFormatter={(_, payload) => {
                      const row = payload?.[0]?.payload;
                      return row ? `${row.id} — ${row.name}` : "";
                    }}
                  />
                  <Bar dataKey="average" radius={[6, 6, 0, 0]}>
                    {chartData.map((entry) => (
                      <Cell
                        key={entry.id}
                        fill={entry.average >= 85 ? "#2563eb" : "#60a5fa"}
                      />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}
        </div>
      </div>
    </section>
  );
}