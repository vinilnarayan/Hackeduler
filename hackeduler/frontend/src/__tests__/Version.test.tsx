import { render, screen } from '@testing-library/react'
import { AboutDialog, APP_VERSION, APP_VERSION_LABEL } from '../components/Brand'
import pkg from '../../package.json'

describe('Application version', () => {
  it('comes from package.json (version + build) and shows in About as V1.0.0(1)', () => {
    expect(APP_VERSION).toBe(pkg.version)
    expect(APP_VERSION_LABEL).toBe(`V${pkg.version}(${pkg.appBuild})`)
    render(<AboutDialog open onClose={() => undefined} />)
    expect(screen.getByText(APP_VERSION_LABEL)).toBeTruthy()
  })
})
