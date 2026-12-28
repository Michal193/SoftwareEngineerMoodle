import { render, screen } from '@testing-library/react'
import GradeDashboard from './GradeDashboard.jsx'

describe('GradeDashboard UI/UX layout', () => {
  it('renders the central overall average KPI tile and visual chart container', () => {
    render(<GradeDashboard overallAverage={91.5} gradedCount={8} />)

    const kpiTile = screen.getByTestId('overall-average-kpi')
    expect(kpiTile).toHaveTextContent('ממוצע כללי')
    expect(kpiTile).toHaveTextContent('91.5')

    const chartSlot = screen.getByTestId('grade-visual-chart')
    expect(chartSlot).toHaveTextContent('ממוצע לפי קורס')
    expect(screen.getByRole('group', { name: /תרשים ממוצעי ציונים לפי קורס/ })).toBeInTheDocument()
  })

  it('shows empty states cleanly when no grades are available', () => {
    render(<GradeDashboard overallAverage={null} gradedCount={0} courseGrades={[]} />)

    expect(screen.getByTestId('overall-average-kpi')).toHaveTextContent('עדיין אין ציונים')
    expect(screen.getByText(/אין נתוני ציונים לפי קורס/)).toBeInTheDocument()
  })
})