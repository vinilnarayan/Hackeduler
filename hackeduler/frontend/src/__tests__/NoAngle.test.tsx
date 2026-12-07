import { render, screen, fireEvent } from '@testing-library/react'
import { installNoAngle } from '../lib/noAngle'
import { Modal } from '../components/ui'

describe('Comment boxes block < and >', () => {
  it('cancels typing of < and > in a textarea but not other characters', () => {
    const off = installNoAngle()
    render(<textarea aria-label="c" />)
    const ta = screen.getByLabelText('c')
    const mk = (data: string) => new InputEvent('beforeinput', { data, cancelable: true, bubbles: true })
    const bad = mk('<'); ta.dispatchEvent(bad)
    const good = mk('a'); ta.dispatchEvent(good)
    expect(bad.defaultPrevented).toBe(true)
    expect(good.defaultPrevented).toBe(false)
    off()
  })
})

describe('Modal', () => {
  it('is rendered on the page body, in front of everything', () => {
    const { container } = render(<div className="sticky backdrop-blur"><Modal open onClose={() => undefined} title="Pop">x</Modal></div>)
    const dlg = screen.getByRole('dialog')
    expect(container.contains(dlg)).toBe(false)
    expect(document.body.contains(dlg)).toBe(true)
    fireEvent.keyDown(document, { key: 'Escape' })
  })
})
