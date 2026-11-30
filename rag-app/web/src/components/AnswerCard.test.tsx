import type { ReactElement } from 'react'
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { ThemeProvider } from '@mui/material/styles'
import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { describe, expect, it, vi } from 'vitest'
import { answeredAsk, outOfScopeAsk } from '../test/fixtures'
import { theme } from '../theme'
import { AnswerCard } from './AnswerCard'

function wrap(ui: ReactElement) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  })
  return (
    <QueryClientProvider client={client}>
      <ThemeProvider theme={theme}>{ui}</ThemeProvider>
    </QueryClientProvider>
  )
}

describe('AnswerCard', () => {
  it('renders a citation chip per cite segment', () => {
    render(
      wrap(
        <AnswerCard
          answer={answeredAsk}
          question="سقف مرخصی؟"
          onCiteClick={vi.fn()}
        />,
      ),
    )

    expect(screen.getByText('AR-HR-005 · بند ۱۲')).toBeInTheDocument()
    expect(screen.getByText('AR-HR-005 · بند ۱۳')).toBeInTheDocument()
    expect(screen.getAllByRole('button').filter((el) =>
      /AR-HR-005/.test(el.textContent ?? ''),
    )).toHaveLength(2)
  })

  it('calls onCiteClick with the citation label', async () => {
    const user = userEvent.setup()
    const onCiteClick = vi.fn()
    render(
      wrap(
        <AnswerCard
          answer={answeredAsk}
          question="سقف مرخصی؟"
          onCiteClick={onCiteClick}
        />,
      ),
    )

    await user.click(screen.getByText('AR-HR-005 · بند ۱۲'))
    expect(onCiteClick).toHaveBeenCalledWith('AR-HR-005 §12')
  })

  it('shows escalate target name for out_of_scope', () => {
    render(
      wrap(
        <AnswerCard
          answer={outOfScopeAsk}
          question="سقف مرخصی بدون حقوق؟"
          onCiteClick={vi.fn()}
        />,
      ),
    )

    expect(screen.getByText(/پیشنهاد ارجاع به:/)).toBeInTheDocument()
    expect(screen.getByText(/مدیرعامل/)).toBeInTheDocument()
  })

  it('shows grounded fact-flag status label', () => {
    render(
      wrap(
        <AnswerCard
          answer={{ ...answeredAsk, fact_flags: ['۴', '۱۶'] }}
          question="سقف مرخصی؟"
          onCiteClick={vi.fn()}
        />,
      ),
    )

    expect(
      screen.getByText('پاسخ مستند با اعداد تأییدنشده'),
    ).toBeInTheDocument()
  })

  it('shows promote button for grounded answers', () => {
    render(
      wrap(
        <AnswerCard
          answer={answeredAsk}
          question="سقف مرخصی؟"
          onCiteClick={vi.fn()}
        />,
      ),
    )
    expect(screen.getByRole('button', { name: 'ارتقا به دانش' })).toBeInTheDocument()
  })
})
