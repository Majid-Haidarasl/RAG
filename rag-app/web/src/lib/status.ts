import { ApiError } from '../api/client'
import type { QaStatus } from '../api/types'

export type StatusColor = 'success' | 'warning' | 'default' | 'info'
export type StatusIcon = 'ok' | 'warn' | 'none' | 'route'

export type StatusView = {
  label: string
  color: StatusColor
  icon: StatusIcon
}

export function statusView(
  status: QaStatus,
  grounded: boolean,
  factFlags: readonly string[] = [],
): StatusView {
  switch (status) {
    case 'answered':
      if (grounded && factFlags.length > 0) {
        return {
          label: 'پاسخ مستند با اعداد تأییدنشده',
          color: 'warning',
          icon: 'warn',
        }
      }
      return grounded
        ? { label: 'پاسخ مستند', color: 'success', icon: 'ok' }
        : { label: 'پاسخ بدون ارجاع معتبر', color: 'warning', icon: 'warn' }
    case 'insufficient_context':
      return { label: 'شواهد کافی نیست', color: 'warning', icon: 'warn' }
    case 'not_found_in_scope':
      return {
        label: 'در دامنهٔ این واحد پیدا نشد',
        color: 'default',
        icon: 'none',
      }
    case 'out_of_scope':
      return {
        label: 'خارج از دامنه، ارجاع به واحد دیگر',
        color: 'info',
        icon: 'route',
      }
  }
}

const ERROR_MESSAGES: Record<string, string> = {
  warming_up: 'سیستم در حال آماده‌سازی است؛ چند لحظه بعد دوباره بپرسید',
  startup_failed: 'راه‌اندازی سرور ناموفق بود',
  model_unavailable: 'مدل زبانی در دسترس نیست',
  model_error: 'مدل زبانی پاسخ معتبری نداد',
  unknown_node: 'واحد انتخاب‌شده معتبر نیست',
  validation_error: 'پرسش نامعتبر است',
  network_error: 'ارتباط با سرور برقرار نشد',
  below_threshold: 'نمره داور برای ارتقا کافی نیست',
  already_promoted: 'این پاسخ پیش‌تر به دانش ارتقا یافته است',
  not_grounded: 'پاسخ مستند نیست و قابل ارتقا نیست',
  answer_not_found: 'شناسه پاسخ یافت نشد یا منقضی شده است',
}

export function errorMessage(err: ApiError): string {
  if (
    err.code === 'below_threshold' ||
    err.code === 'already_promoted' ||
    err.code === 'not_grounded' ||
    err.code === 'answer_not_found'
  ) {
    return err.message || ERROR_MESSAGES[err.code] || 'خطای غیرمنتظره'
  }
  return ERROR_MESSAGES[err.code] ?? 'خطای غیرمنتظره'
}
