import dayjs from 'dayjs'
import 'dayjs/locale/ru'

dayjs.locale('ru')

export const fmtDate = (d?: string | null) => (d ? dayjs(d).format('DD.MM.YYYY') : '—')
export const fmtDateTime = (d?: string | null) => (d ? dayjs(d).format('DD.MM.YYYY HH:mm') : '—')
export const toIsoDate = (d: Date | string | null | undefined) => (d ? dayjs(d).format('YYYY-MM-DD') : null)

export function fmtNumber(v?: string | number | null, unit = ''): string {
  if (v === null || v === undefined || v === '') return '—'
  const n = typeof v === 'string' ? Number(v) : v
  const s = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 }).format(n)
  return unit ? `${s} ${unit}` : s
}

export function relativeDue(d?: string | null): string {
  if (!d) return 'без срока'
  const diff = dayjs(d).startOf('day').diff(dayjs().startOf('day'), 'day')
  if (diff === 0) return 'сегодня'
  if (diff === 1) return 'завтра'
  if (diff === -1) return 'вчера'
  if (diff < 0) return `${-diff} дн. назад`
  return `через ${diff} дн.`
}
