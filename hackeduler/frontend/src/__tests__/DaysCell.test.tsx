import { render, screen } from '@testing-library/react'
import { DaysCell } from '../components/DaysCell'

describe('DaysCell', () => {
  it('shows planned and utilised with the difference', () => {
    const { rerender } = render(<DaysCell b={{ days_planned: 5, days_utilized: 4 }} />)
    expect(screen.getByText('−1')).toBeTruthy()
    rerender(<DaysCell b={{ days_planned: 3, days_utilized: 5 }} />)
    expect(screen.getByText('+2')).toBeTruthy()
    rerender(<DaysCell b={{ days_planned: 5, days_utilized: null }} />)
    expect(screen.getAllByText('—').length).toBe(1)
  })
})
