import { render, screen } from '@testing-library/react'
import { AboutDialog, APP_VERSION } from '../components/Brand'
import pkg from '../../package.json'

describe('Application version', () => {
  it('comes from package.json and shows in About', () => {
    expect(APP_VERSION).toBe(pkg.version)
    render(<AboutDialog open onClose={() => undefined} />)
    expect(screen.getByText(`Version ${pkg.version}`)).toBeTruthy()
  })
})
