import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts'
import './GradeDistributionChart.css'

function getGradeStatistics(analytics) {
  return [
    { label: 'Average grade', value: analytics?.average_grade },
    { label: 'Median grade', value: analytics?.median_grade },
  ].filter(({ value }) => typeof value === 'number' && Number.isFinite(value))
}

export default function GradeDistributionChart({ analytics }) {
  const statistics = getGradeStatistics(analytics)

  return (
    <section className="grade-distribution" aria-labelledby="grade-distribution-title">
      <h2 id="grade-distribution-title">Grade statistics</h2>
      {statistics.length === 0 ? (
        <p>No grade distribution data available yet.</p>
      ) : (
        <>
          <p className="grade-distribution__summary">
            Chart of API-reported grade statistics:{' '}
            {statistics
              .map(({ label, value }) => `${label}: ${value}`)
              .join('; ')}
          </p>
          <div
            className="grade-distribution__chart"
            role="img"
            aria-label={`Grade statistics chart. ${statistics
              .map(({ label, value }) => `${label}: ${value}`)
              .join('; ')}`}
          >
            <ResponsiveContainer width="100%" height={280}>
              <BarChart
                data={statistics}
                margin={{ top: 20, right: 24, bottom: 20, left: 12 }}
                accessibilityLayer
              >
                <CartesianGrid strokeDasharray="3 3" />
                <XAxis
                  dataKey="label"
                  label={{ value: 'Statistic', position: 'insideBottom', offset: -10 }}
                />
                <YAxis
                  label={{
                    value: 'Grade',
                    angle: -90,
                    position: 'insideLeft',
                  }}
                  width={55}
                />
                <Tooltip formatter={(value) => [value, 'Grade']} />
                <Bar dataKey="value" name="Grade" fill="#2563eb" />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </>
      )}
    </section>
  )
}
