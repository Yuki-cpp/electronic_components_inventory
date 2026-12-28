import { QueryClientProvider } from '@tanstack/react-query'
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'

import { ApiError } from '@/lib/api'
import { createQueryClient } from '@/lib/queries'

import { Combobox } from './combobox'
import { OutLink, Problem, StockNumber } from './common'
import { JobStatus } from './job-status'

describe('the field with values in use', () => {
  function Location({ onSubmit }: { onSubmit: () => void }) {
    const [value, setValue] = useState('Drawer A1')
    return (
      <form
        onSubmit={(event) => {
          event.preventDefault()
          onSubmit()
        }}
      >
        <Combobox aria-label="Location" value={value} onChange={setValue} options={['Drawer A1', 'Drawer B2', 'Shelf']} />
        <button type="submit">Save</button>
      </form>
    )
  }

  it('offers everything first, and what fits while typing', async () => {
    const user = userEvent.setup()
    render(<Location onSubmit={() => {}} />)
    const field = screen.getByRole('combobox', { name: 'Location' })
    await user.click(field)
    expect(screen.getAllByRole('option')).toHaveLength(3)
    await user.clear(field)
    await user.type(field, 'b draw')
    expect(screen.getAllByRole('option').map((option) => option.textContent)).toEqual(['Drawer B2'])
    await user.click(screen.getByRole('option'))
    expect(field).toHaveValue('Drawer B2')
    expect(screen.queryByRole('option')).not.toBeInTheDocument()
  })

  it('is used with the keyboard, and Enter only saves when no value is marked', async () => {
    const onSubmit = vi.fn()
    const user = userEvent.setup()
    render(<Location onSubmit={onSubmit} />)
    const field = screen.getByRole('combobox', { name: 'Location' })
    await user.type(field, '{ArrowDown}{ArrowDown}{Enter}')
    expect(field).toHaveValue('Drawer B2')
    expect(onSubmit).not.toHaveBeenCalled()
    await user.type(field, '{Enter}')
    expect(onSubmit).toHaveBeenCalledOnce()
  })

  it('takes a value that is not in the list', async () => {
    const user = userEvent.setup()
    render(<Location onSubmit={() => {}} />)
    const field = screen.getByRole('combobox', { name: 'Location' })
    await user.clear(field)
    await user.type(field, 'Somewhere new{Escape}')
    expect(field).toHaveValue('Somewhere new')
  })
})

it('shows every problem of a form', () => {
  const error = new ApiError(400, { error: 'x', errors: ['Quantity must be a number.', 'A part needs an ID.'] })
  render(
    <MemoryRouter>
      <Problem error={error} />
    </MemoryRouter>,
  )
  expect(screen.getByRole('alert')).toHaveTextContent('Quantity must be a number.')
  expect(screen.getByRole('alert')).toHaveTextContent('A part needs an ID.')
})

it('opens websites in a new tab, without telling them where the visitor came from', () => {
  render(<OutLink href="https://example.com">Site</OutLink>)
  const link = screen.getByRole('link', { name: /Site/ })
  expect(link).toHaveAttribute('target', '_blank')
  expect(link.getAttribute('rel')).toMatch(/noopener|noreferrer/)
})

it('does not turn a dangerous address into a link', () => {
  render(<OutLink href="javascript:alert(1)">Site</OutLink>)
  expect(screen.queryByRole('link')).not.toBeInTheDocument()
})

it('loads the parts again when datasheets have arrived', () => {
  // Never answers, so that only what this test sets is shown.
  vi.stubGlobal('fetch', () => new Promise(() => {}))
  const client = createQueryClient()
  const show = (running: boolean, saved: string[]) =>
    client.setQueryData(['overview'], {
      suppliers: [],
      datasheet_job: { running, seen: false, total: 2, saved, failed: [] },
      cad_job: { running: false, seen: true, total: 0, saved: [], failed: [] },
    })
  show(true, [])
  client.setQueryData(['parts', {}], { parts: [] })
  render(
    <QueryClientProvider client={client}>
      <JobStatus />
    </QueryClientProvider>,
  )
  expect(screen.getByRole('status')).toHaveTextContent('0 of 2 done')
  expect(client.getQueryState(['parts', {}])?.isInvalidated).toBe(false)
  act(() => void show(false, ['A', 'B']))
  // The reply arrives after a moment, like every change of the data.
  return vi.waitFor(() => {
    expect(screen.getByRole('status')).toHaveTextContent('2 datasheets saved.')
    expect(client.getQueryState(['parts', {}])?.isInvalidated).toBe(true)
  })
})

describe('StockNumber', () => {
  it('says how many there should be only when the stock is low', () => {
    const { container, rerender } = render(<StockNumber quantity={36} isLow minimum={50} />)
    expect(container).toHaveTextContent('36 of 50 (running low)')
    rerender(<StockNumber quantity={60} isLow={false} minimum={50} />)
    expect(container).toHaveTextContent(/^60$/)
    rerender(<StockNumber quantity={0} isLow={false} minimum={null} />)
    expect(container).toHaveTextContent(/^0$/)
  })
})
