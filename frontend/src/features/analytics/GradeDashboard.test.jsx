import { render, screen } from '@testing-library/react'
import GradeDashboard from './GradeDashboard.jsx'

describe('GradeDashboard UI/UX layout', () => {
  it('renders the central overall average KPI tile and visual chart container', () => {
    render(<GradeDashboard overallAverage={91.5} gradedCount={8} />)

    const kpiTile = screen.getByTestId('overall-average-kpi')
    expect(kpiTile).toHaveTextContent('Overall Average')
    expect(kpiTile).toHaveTextContent('91.5')

    const chartSlot = screen.getByTestId('grade-visual-chart')
    expect(chartSlot).toHaveTextContent('Course Average Breakdown')
    expect(screen.getByRole('img', { name: /course grade averages bar chart/i })).toBeInTheDocument()
  })

  it('shows empty states cleanly when no grades are available', () => {
    render(<GradeDashboard overallAverage={null} gradedCount={0} courseGrades={[]} />)

    expect(screen.getByTestId('overall-average-kpi')).toHaveTextContent('No grades recorded yet')
    expect(screen.getByText(/no course grade data available for chart/i)).toBeInTheDocument()
  })
})