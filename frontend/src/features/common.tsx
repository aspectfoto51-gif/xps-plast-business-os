/** Общие типы и помощники модулей продаж, производства, склада и закупок. */
import { Badge, Card, Group, Text } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { api, ApiError } from '../api/client'

export type Num = string | number | null

export interface ProductType {
  id: string; name: string; min_length_mm: number; max_length_mm: number; min_width_mm: number; max_width_mm: number
  thicknesses_mm: number[]; base_price: string | null; thickness_prices?: Record<string, string>
}
/** Цена за м² для толщины: из таблицы цен типа, иначе базовая. */
export const priceFor = (pt: ProductType | undefined, thickness: number | null | undefined): string | null =>
  (thickness ? pt?.thickness_prices?.[String(thickness)] : undefined) ?? pt?.base_price ?? null
export interface Customer {
  id: string; kind: string; name: string; inn: string; phone: string; email: string; source: string; manager: string | null
  manager_name: string | null; notes: string; duplicates: { id: string; name: string; phone: string; email: string }[]
  orders_count: number; version: number
}
export interface Deal {
  id: string; customer: string; customer_name: string; title: string; product_type: string | null; area_m2: Num
  amount: Num; probability: number; expected_confirm_date: string | null; expected_production_date: string | null
  next_step: string; status: string; status_label: string; lost_reason: string; manager_name: string | null; version: number
}
export interface OrderItem {
  id?: number; product_type: string; product_type_name?: string; length_mm: number; width_mm: number
  thickness_mm: number | null; color: string; quantity: number; price_per_m2: Num; inserts: string; note: string
  cuts_count?: number; cutting_price?: Num; inserts_count?: number; inserts_price?: Num
  area_m2?: string; amount?: string; problems?: string[]; exception_approved?: boolean
}
export interface Totals { area_m2: string; subtotal: string; cutting?: string; inserts?: string; total: string; vat: string; grand_total: string; net_revenue: string }
export interface Order {
  id: string; number: string; customer: string; customer_name: string; deal: string | null; manager_name: string | null
  status: string; status_label: string; payment_status: string; payment_label: string; paid_amount: string
  vat_mode: string; vat_rate: string; discount_amount: string; services_amount: string; due_date: string | null
  payment_terms: string; shipment_plan: string; comment: string; spec_version: number; submitted_at: string | null
  shipped_at: string | null; cancel_reason: string; items: OrderItem[]; totals: Totals; version: number
  job: null | { id: string; status: string; status_label: string; planned_start: string | null; planned_end: string | null
    return_reason: string; spec_changed: boolean }
}
export interface MaterialRow { material_id: string; material: string; unit: string; need: string; on_hand: string; available: string; shortage: string }
export interface Job {
  id: string; order: string; order_number: string; customer_name: string; order_due_date: string | null; status: string
  status_label: string; planned_start: string | null; planned_end: string | null; actual_start: string | null
  actual_end: string | null; planned_area_m2: string; required_hours: string | null; good_output_m2: string | null
  scrap_m2: string | null; scrap_reason: string; return_reason: string; override_reason: string; spec_changed: boolean
  responsible_name: string | null; comment: string; is_late: boolean; version: number
  items: { product_type: string; length_mm: number; width_mm: number; thickness_mm: number | null; color: string
    quantity: number; inserts: string; area_m2: string }[]
  materials: MaterialRow[] | null
}
export interface Material {
  id: string; sku: string; name: string; kind: string; kind_label: string; unit: string; unit_label: string
  price: string | null; supplier: string | null; min_stock: string; target_stock: string; lead_time_days: number; pack_size: string
}
export interface Balance {
  material_id: string; sku: string; name: string; unit: string; on_hand: string; reserved: string; available: string
  min_stock: string; target_stock: string; expected: string; planned_use: string; projected_min: string
  projected_min_date: string; shortage_date: string | null; recommended_qty: string; order_by: string | null
  order_overdue: boolean; overdue_receipts: { po: number; expected_date: string; qty: string }[]
}
export interface Supplier { id: string; name: string; inn: string; contact_person: string; phone: string; email: string; terms: string; lead_time_days: number; version: number }
export interface PurchaseItem { id?: number; material: string; material_name?: string; unit?: string; quantity: Num; price: Num; received_quantity?: string; remaining?: string }
export interface PurchaseOrder {
  id: string; number: number; supplier: string; supplier_name: string; status: string; status_label: string
  order_date: string | null; expected_date: string | null; payment_date: string | null; comment: string; cancel_reason: string
  items: PurchaseItem[]; total: string; is_overdue: boolean; version: number
}

export const ORDER_STATUS: Record<string, string> = {
  draft: 'gray', agreed: 'blue', submitted: 'violet', accepted: 'indigo', in_production: 'orange', ready: 'teal',
  shipped: 'green', closed: 'dark', cancelled: 'red', paused: 'yellow',
}
export const JOB_STATUS: Record<string, string> = {
  queue: 'violet', accepted: 'indigo', planned: 'blue', in_progress: 'orange', done: 'green', paused: 'yellow',
  cancelled: 'red', returned: 'red',
}
export const DEAL_STATUSES: { value: string; label: string; color: string }[] = [
  { value: 'lead', label: 'Новый лид', color: 'gray' },
  { value: 'negotiation', label: 'Переговоры', color: 'blue' },
  { value: 'proposal', label: 'Предложение', color: 'indigo' },
  { value: 'approval', label: 'Согласование', color: 'violet' },
  { value: 'won', label: 'Выиграна', color: 'green' },
  { value: 'lost', label: 'Проиграна', color: 'red' },
]
export const PO_STATUS: Record<string, string> = {
  draft: 'gray', approved: 'blue', ordered: 'indigo', partially_received: 'orange', received: 'green', closed: 'dark', cancelled: 'red',
}

export const StatusPill = ({ map, status, label }: { map: Record<string, string>; status: string; label: string }) => (
  <Badge color={map[status] || 'gray'} variant="light">{label}</Badge>
)

export const money = (v: Num | undefined) =>
  v === null || v === undefined || v === '' ? '—' : new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 0 }).format(Number(v)) + ' ₽'
export const qty = (v: Num | undefined, unit = '') =>
  v === null || v === undefined || v === '' ? '—' : new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 2 }).format(Number(v)) + (unit ? ' ' + unit : '')

export function Tile({ label, value, hint, color }: { label: string; value: React.ReactNode; hint?: string; color?: string }) {
  return (
    <Card withBorder padding="md">
      <Text size="sm" c="dimmed">{label}</Text>
      <Text fw={700} size="xl" c={color}>{value}</Text>
      {hint && <Text size="xs" c="dimmed">{hint}</Text>}
    </Card>
  )
}

export const showError = (e: unknown) =>
  notifications.show({ color: 'red', title: 'Не получилось', message: e instanceof ApiError ? e.message : 'Ошибка связи с сервером' })

/** Командное действие: POST, уведомление, обновление списков. Ключ идемпотентности — на одно нажатие. */
export function useCommand<V = Record<string, unknown>>(invalidate: string[][], success?: string) {
  const qc = useQueryClient()
  return useMutation({
    mutationFn: ({ path, body, idem }: { path: string; body?: V; idem?: boolean }) =>
      api(path, { method: 'POST', body: body ?? {}, idempotencyKey: idem ? crypto.randomUUID() : undefined }),
    onSuccess: () => {
      invalidate.forEach((k) => qc.invalidateQueries({ queryKey: k }))
      if (success) notifications.show({ color: 'green', message: success })
    },
    onError: showError,
  })
}

export function KeyValue({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <Group justify="space-between" wrap="nowrap" gap="xs">
      <Text size="sm" c="dimmed">{label}</Text>
      <Text size="sm" ta="right" component="div">{children}</Text>
    </Group>
  )
}
