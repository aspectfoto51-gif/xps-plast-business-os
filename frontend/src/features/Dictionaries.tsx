/** Справочники: типы панелей, материалы, поставщики, счета, статьи ДДС, участки. Заполняются прямо в программе. */
import { useEffect, useState } from 'react'
import {
  ActionIcon, Alert, Anchor, Button, Card, Group, Loader, Modal, NumberInput, Select, SimpleGrid, Stack, Table, TagsInput, Text,
  Textarea, TextInput, Tooltip,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { IconPencil, IconPlus, IconTrash } from '@tabler/icons-react'
import { Link, useSearchParams } from 'react-router-dom'
import { api, type Paginated } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { toIsoDate } from '../lib/format'
import { money, qty, showError } from './common'

type Row = Record<string, unknown> & { id: string; version?: number }
type Opt = { value: string; label: string }

interface Field {
  key: string
  label: string
  type: 'text' | 'textarea' | 'number' | 'select' | 'thicknesses' | 'thicknessPrices' | 'date'
  required?: boolean
  options?: Opt[]
  /** Варианты из другого справочника. */
  ref?: DictKey
  decimals?: number
  /** Пустое значение отправлять как null, а не 0. */
  nullable?: boolean
  description?: string
  span?: boolean
}

export type DictKey = 'product-types' | 'materials' | 'suppliers' | 'accounts' | 'finance-categories' | 'resources'

interface Dict {
  title: string
  /** Как называть одну запись в кнопках: «тип панели». */
  one: string
  hint: string
  path: string
  queryKey: string[]
  paginated: boolean
  perm: string
  label: (r: Row) => string
  fields: Field[]
  columns: { label: string; render: (r: Row) => React.ReactNode }[]
  blank: () => Record<string, unknown>
}

const MATERIAL_KINDS: Opt[] = [
  { value: 'frp', label: 'FRP-лист' }, { value: 'xps', label: 'ЭППС' }, { value: 'glue', label: 'Клей' },
  { value: 'insert', label: 'Закладные' }, { value: 'packaging', label: 'Упаковка' }, { value: 'other', label: 'Прочее' },
]
const UNITS: Opt[] = [
  { value: 'm2', label: 'м²' }, { value: 'kg', label: 'кг' }, { value: 'pcs', label: 'шт' }, { value: 'm', label: 'м' }, { value: 'l', label: 'л' },
]
const CATEGORY_GROUPS: Opt[] = [
  { value: 'revenue', label: 'Выручка (по отгрузке)' }, { value: 'cogs', label: 'Прямые затраты на производство' },
  { value: 'inventory', label: 'Закупка сырья' }, { value: 'opex', label: 'Операционные расходы' },
  { value: 'other_income', label: 'Прочие доходы' }, { value: 'other_expense', label: 'Прочие расходы' },
  { value: 'tax', label: 'Налоги' }, { value: 'interest', label: 'Проценты' }, { value: 'capex', label: 'Капвложения (только ДДС)' },
  { value: 'financing', label: 'Кредиты и займы, тело (только ДДС)' }, { value: 'vat', label: 'НДС (только ДДС)' },
  { value: 'owner', label: 'Собственники (только ДДС)' },
]
const today = () => toIsoDate(new Date())

export const DICTS: Record<DictKey, Dict> = {
  'product-types': {
    title: 'Типы панелей', one: 'тип панели', path: '/product-types/', queryKey: ['product-types'], paginated: false, perm: 'admin.settings',
    hint: 'Наименования продукции для заказов и сделок: допустимые размеры, толщины и базовая цена за м².',
    label: (r) => String(r.name),
    blank: () => ({ name: '', technology: '', min_length_mm: 500, max_length_mm: 6000, min_width_mm: 300, max_width_mm: 1250, thicknesses_mm: [], thickness_prices: {}, base_price: '' }),
    fields: [
      { key: 'name', label: 'Наименование', type: 'text', required: true, span: true },
      { key: 'technology', label: 'Технология', type: 'text' },
      { key: 'base_price', label: 'Базовая цена за м², ₽', type: 'number', decimals: 2, nullable: true },
      { key: 'thicknesses_mm', label: 'Толщины, мм', type: 'thicknesses', span: true, description: 'Введите число и нажмите Enter, например 50, 80, 100' },
      { key: 'thickness_prices', label: 'Цена за м² по толщинам, ₽', type: 'thicknessPrices', span: true, description: 'Если для толщины цена не указана, берётся базовая' },
      { key: 'min_length_mm', label: 'Мин. длина, мм', type: 'number' },
      { key: 'max_length_mm', label: 'Макс. длина, мм', type: 'number' },
      { key: 'min_width_mm', label: 'Мин. ширина, мм', type: 'number' },
      { key: 'max_width_mm', label: 'Макс. ширина, мм', type: 'number' },
    ],
    columns: [
      { label: 'Наименование', render: (r) => String(r.name) },
      { label: 'Толщины, мм', render: (r) => ((r.thicknesses_mm as number[]) ?? []).join(', ') || '—' },
      { label: 'Длина, мм', render: (r) => `${r.min_length_mm}–${r.max_length_mm}` },
      { label: 'Ширина, мм', render: (r) => `${r.min_width_mm}–${r.max_width_mm}` },
      { label: 'Цена за м²', render: (r) => {
        const tp = (r.thickness_prices ?? {}) as Record<string, string>
        const parts = ((r.thicknesses_mm as number[]) ?? []).filter((t) => tp[String(t)]).map((t) => `${t} мм — ${money(tp[String(t)])}`)
        return parts.length ? parts.join(', ') : money(r.base_price as string)
      } },
    ],
  },
  materials: {
    title: 'Материалы', one: 'материал', path: '/materials/', queryKey: ['materials'], paginated: true, perm: 'procurement.edit',
    hint: 'Сырьё и комплектующие для склада и закупок.',
    label: (r) => String(r.name),
    blank: () => ({ sku: '', name: '', kind: 'other', unit: 'pcs', price: '', supplier: null, min_stock: 0, target_stock: 0, lead_time_days: 7, safety_days: 2, pack_size: 1 }),
    fields: [
      { key: 'name', label: 'Наименование', type: 'text', required: true },
      { key: 'sku', label: 'Артикул', type: 'text', required: true },
      { key: 'kind', label: 'Тип', type: 'select', options: MATERIAL_KINDS, required: true },
      { key: 'unit', label: 'Единица', type: 'select', options: UNITS, required: true },
      { key: 'price', label: 'Учётная цена за ед., ₽', type: 'number', decimals: 2, nullable: true },
      { key: 'supplier', label: 'Основной поставщик', type: 'select', ref: 'suppliers' },
      { key: 'min_stock', label: 'Минимальный запас', type: 'number', decimals: 4 },
      { key: 'target_stock', label: 'Целевой запас', type: 'number', decimals: 4 },
      { key: 'lead_time_days', label: 'Срок поставки, дн.', type: 'number' },
      { key: 'safety_days', label: 'Страховой буфер, дн.', type: 'number' },
      { key: 'pack_size', label: 'Кратность заказа', type: 'number', decimals: 4 },
    ],
    columns: [
      { label: 'Артикул', render: (r) => String(r.sku) },
      { label: 'Наименование', render: (r) => String(r.name) },
      { label: 'Тип', render: (r) => String(r.kind_label ?? '') },
      { label: 'Ед.', render: (r) => String(r.unit_label ?? '') },
      { label: 'Мин. / цель', render: (r) => `${qty(r.min_stock as string)} / ${qty(r.target_stock as string)}` },
    ],
  },
  suppliers: {
    title: 'Поставщики', one: 'поставщика', path: '/suppliers/', queryKey: ['suppliers'], paginated: true, perm: 'procurement.edit',
    hint: 'Для заказов поставщикам и основного поставщика материала.',
    label: (r) => String(r.name),
    blank: () => ({ name: '', inn: '', contact_person: '', phone: '', email: '', terms: '', lead_time_days: 7, notes: '' }),
    fields: [
      { key: 'name', label: 'Название', type: 'text', required: true },
      { key: 'inn', label: 'ИНН', type: 'text' },
      { key: 'contact_person', label: 'Контактное лицо', type: 'text' },
      { key: 'phone', label: 'Телефон', type: 'text' },
      { key: 'email', label: 'Email', type: 'text' },
      { key: 'lead_time_days', label: 'Срок поставки, дн.', type: 'number' },
      { key: 'terms', label: 'Условия', type: 'textarea', span: true },
    ],
    columns: [
      { label: 'Название', render: (r) => String(r.name) },
      { label: 'ИНН', render: (r) => String(r.inn || '—') },
      { label: 'Контакт', render: (r) => [r.contact_person, r.phone].filter(Boolean).join(', ') || '—' },
      { label: 'Срок, дн.', render: (r) => String(r.lead_time_days) },
    ],
  },
  accounts: {
    title: 'Денежные счета', one: 'счёт', path: '/accounts/', queryKey: ['accounts'], paginated: false, perm: 'finance.edit',
    hint: 'Банковские счета и кассы для операций и прогноза денег.',
    label: (r) => String(r.name),
    blank: () => ({ name: '', kind: 'bank', currency: 'RUB', opening_balance: 0, opening_date: today() }),
    fields: [
      { key: 'name', label: 'Название', type: 'text', required: true },
      { key: 'kind', label: 'Вид', type: 'select', options: [{ value: 'bank', label: 'Банк' }, { value: 'cash', label: 'Касса' }], required: true },
      { key: 'opening_balance', label: 'Начальный остаток, ₽', type: 'number', decimals: 2 },
      { key: 'opening_date', label: 'На дату', type: 'date', required: true },
    ],
    columns: [
      { label: 'Название', render: (r) => String(r.name) },
      { label: 'Вид', render: (r) => (r.kind === 'cash' ? 'Касса' : 'Банк') },
      { label: 'Начальный остаток', render: (r) => money(r.opening_balance as string) },
    ],
  },
  'finance-categories': {
    title: 'Статьи ДДС', one: 'статью', path: '/finance-categories/', queryKey: ['finance-categories'], paginated: false, perm: 'finance.edit',
    hint: 'Статьи поступлений и выплат. Группа определяет, как статья попадает в P&L.',
    label: (r) => String(r.name),
    blank: () => ({ name: '', direction: 'out', group: 'opex' }),
    fields: [
      { key: 'name', label: 'Название', type: 'text', required: true, span: true },
      { key: 'direction', label: 'Направление', type: 'select', options: [{ value: 'in', label: 'Поступление' }, { value: 'out', label: 'Выплата' }], required: true },
      { key: 'group', label: 'Группа', type: 'select', options: CATEGORY_GROUPS, required: true },
    ],
    columns: [
      { label: 'Название', render: (r) => String(r.name) },
      { label: 'Направление', render: (r) => (r.direction === 'in' ? 'Поступление' : 'Выплата') },
      { label: 'Группа', render: (r) => String(r.group_label ?? '') },
    ],
  },
  resources: {
    title: 'Участки и линии', one: 'участок', path: '/resources/', queryKey: ['resources'], paginated: false, perm: 'admin.settings',
    hint: 'Производственные мощности для плана: часы в смене, смен в день, коэффициент.',
    label: (r) => String(r.name),
    blank: () => ({ name: '', hours_per_shift: 8, shifts_per_day: 1, efficiency: 1 }),
    fields: [
      { key: 'name', label: 'Название', type: 'text', required: true, span: true },
      { key: 'hours_per_shift', label: 'Часов в смене', type: 'number', decimals: 2 },
      { key: 'shifts_per_day', label: 'Смен в день', type: 'number' },
      { key: 'efficiency', label: 'Коэффициент', type: 'number', decimals: 2 },
    ],
    columns: [
      { label: 'Название', render: (r) => String(r.name) },
      { label: 'Часов × смен', render: (r) => `${qty(r.hours_per_shift as string)} × ${r.shifts_per_day}` },
      { label: 'Коэффициент', render: (r) => qty(r.efficiency as string) },
    ],
  },
}

export const DICT_ORDER: DictKey[] = ['product-types', 'materials', 'suppliers', 'resources', 'accounts', 'finance-categories']

/** Записи справочника (без пагинации на клиенте — справочники небольшие). */
export function useDict(key: DictKey) {
  const d = DICTS[key]
  return useQuery({
    queryKey: d.paginated ? [...d.queryKey, 'all'] : d.queryKey,
    queryFn: async () => d.paginated
      ? (await api<Paginated<Row>>(d.path, { params: { page_size: 500 } })).results
      : api<Row[]>(d.path),
  })
}

function invalidate(qc: ReturnType<typeof useQueryClient>, key: DictKey) {
  qc.invalidateQueries({ queryKey: DICTS[key].queryKey })
  if (key === 'materials') qc.invalidateQueries({ queryKey: ['stock-balances'] })
}

function RefSelect({ field, value, onChange }: { field: Field; value: unknown; onChange: (v: string | null) => void }) {
  const q = useDict(field.ref!)
  return (
    <Select label={field.label} clearable searchable value={(value as string) || null} onChange={onChange}
      data={(q.data ?? []).map((r) => ({ value: r.id, label: DICTS[field.ref!].label(r) }))}
      nothingFoundMessage={`Пусто — сначала добавьте в «${DICTS[field.ref!].title}»`} />
  )
}

function FieldInput({ field, value, onChange, all }: { field: Field; value: unknown; onChange: (v: unknown) => void; all: Record<string, unknown> }) {
  const common = { label: field.label, required: field.required, description: field.description }
  switch (field.type) {
    case 'text':
      return <TextInput {...common} value={(value as string) ?? ''} onChange={(e) => onChange(e.currentTarget.value)} />
    case 'textarea':
      return <Textarea {...common} autosize minRows={2} value={(value as string) ?? ''} onChange={(e) => onChange(e.currentTarget.value)} />
    case 'number':
      return <NumberInput {...common} value={(value as number | string) ?? ''} decimalScale={field.decimals ?? 0} thousandSeparator=" "
        onChange={onChange} />
    case 'date':
      return <DatePickerInput {...common} valueFormat="DD.MM.YYYY" value={(value as string) ?? null} onChange={(d) => onChange(toIsoDate(d))} />
    case 'thicknesses':
      return <TagsInput {...common} value={((value as number[]) ?? []).map(String)} splitChars={[',', ' ', ';']}
        onChange={(tags) => onChange([...new Set(tags.map((t) => Number(t.replace(',', '.'))).filter((n) => Number.isInteger(n) && n > 0))].sort((a, b) => a - b))} />
    case 'thicknessPrices': {
      const ts = (all.thicknesses_mm as number[]) ?? []
      const prices = (value as Record<string, string | number>) ?? {}
      if (!ts.length) return null
      return (
        <Stack gap={4}>
          <Text size="sm" fw={500}>{field.label}</Text>
          <Group gap="xs">
            {ts.map((t) => (
              <NumberInput key={t} w={130} label={`${t} мм`} min={0} decimalScale={2} thousandSeparator=" " value={prices[String(t)] ?? ''}
                onChange={(x) => onChange({ ...prices, [String(t)]: x === '' ? '' : String(x) })} />
            ))}
          </Group>
          {field.description && <Text size="xs" c="dimmed">{field.description}</Text>}
        </Stack>
      )
    }
    case 'select':
      if (field.ref) return <RefSelect field={field} value={value} onChange={onChange} />
      return <Select {...common} data={field.options ?? []} value={(value as string) ?? null} onChange={onChange} allowDeselect={false} />
  }
}

/** Форма записи справочника в модальном окне. Используется и в настройках, и «на лету» из форм заказа, закупки и т. п. */
export function DictForm({ dictKey, row, onClose, onSaved }: {
  dictKey: DictKey; row?: Row | null; onClose: () => void; onSaved?: (r: Row) => void
}) {
  const d = DICTS[dictKey]
  const qc = useQueryClient()
  const [v, setV] = useState<Record<string, unknown>>(() => ({ ...d.blank(), ...(row ?? {}) }))
  const [busy, setBusy] = useState(false)
  const missing = d.fields.filter((f) => f.required && (v[f.key] === '' || v[f.key] === null || v[f.key] === undefined))
  const save = async () => {
    setBusy(true)
    const body: Record<string, unknown> = {}
    for (const f of d.fields) {
      const x = v[f.key]
      // При правке шлём только изменённые поля: скрытые от пользователя значения (например, цены) не затираются.
      if (row && JSON.stringify(x) === JSON.stringify(row[f.key])) continue
      body[f.key] = f.type === 'number' ? (x === '' || x === null || x === undefined ? (f.nullable ? null : 0) : String(x)) : x
    }
    try {
      const saved = await api<Row>(row ? `${d.path}${row.id}/` : d.path, {
        method: row ? 'PATCH' : 'POST', body: row ? { ...body, version: row.version } : body,
      })
      invalidate(qc, dictKey)
      notifications.show({ color: 'green', message: row ? 'Сохранено' : `Добавлено: ${d.label(saved)}` })
      onSaved?.(saved)
      onClose()
    } catch (e) { showError(e) } finally { setBusy(false) }
  }
  return (
    <Modal opened onClose={onClose} title={row ? `${d.title}: ${d.label(row)}` : `Добавить ${d.one}`} size="lg">
      <Stack>
        <SimpleGrid cols={{ base: 1, sm: 2 }}>
          {d.fields.map((f) => (
            <div key={f.key} style={f.span ? { gridColumn: '1 / -1' } : undefined}>
              <FieldInput field={f} value={v[f.key]} all={v} onChange={(x) => setV((s) => ({ ...s, [f.key]: x }))} />
            </div>
          ))}
        </SimpleGrid>
        <Group justify="end">
          <Button variant="default" onClick={onClose}>Отмена</Button>
          <Button onClick={save} loading={busy} disabled={missing.length > 0}>Сохранить</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

/** Кнопка «+» рядом с выпадающим списком: добавить запись в справочник, не уходя из формы. */
export function QuickAdd({ dictKey, onCreated, label }: { dictKey: DictKey; onCreated: (r: Row) => void; label?: string }) {
  const { can } = useAuth()
  const [open, setOpen] = useState(false)
  if (!can(DICTS[dictKey].perm)) return null
  return (
    <>
      {label
        ? <Button variant="light" leftSection={<IconPlus size={16} />} onClick={() => setOpen(true)}>{label}</Button>
        : <Tooltip label={`Добавить ${DICTS[dictKey].one}`}>
            <ActionIcon variant="light" size="lg" onClick={() => setOpen(true)} aria-label={`Добавить ${DICTS[dictKey].one}`}><IconPlus size={16} /></ActionIcon>
          </Tooltip>}
      {open && <DictForm dictKey={dictKey} onClose={() => setOpen(false)} onSaved={onCreated} />}
    </>
  )
}

/** Подсказка под пустым выпадающим списком. */
export function EmptyDictHint({ dictKey, show }: { dictKey: DictKey; show: boolean }) {
  const { can } = useAuth()
  if (!show) return null
  const d = DICTS[dictKey]
  return (
    <Text size="xs" c="orange">
      Справочник «{d.title}» пуст.{' '}
      {can(d.perm)
        ? <>Добавьте запись кнопкой «+» или в <Anchor component={Link} to={`/settings?tab=dicts&dict=${dictKey}`} size="xs">Настройки → Справочники</Anchor>.</>
        : 'Попросите руководителя заполнить его в настройках.'}
    </Text>
  )
}

function DictCard({ dictKey }: { dictKey: DictKey }) {
  const d = DICTS[dictKey]
  const qc = useQueryClient()
  const q = useDict(dictKey)
  const [editing, setEditing] = useState<Row | null | 'new'>(null)
  const [archiving, setArchiving] = useState<Row | null>(null)
  const archive = async (r: Row) => {
    try {
      await api(`${d.path}${r.id}/`, { method: 'DELETE' })
      invalidate(qc, dictKey)
      notifications.show({ color: 'green', message: `Убрано в архив: ${d.label(r)}` })
    } catch (e) { showError(e) } finally { setArchiving(null) }
  }
  return (
    <Card withBorder padding={0} id={`dict-${dictKey}`}>
      <Group justify="space-between" p="sm">
        <div>
          <Text fw={600}>{d.title} · {q.data?.length ?? 0}</Text>
          <Text size="xs" c="dimmed">{d.hint}</Text>
        </div>
        <Button leftSection={<IconPlus size={16} />} variant="light" onClick={() => setEditing('new')}>Добавить</Button>
      </Group>
      {q.isLoading && <Loader m="sm" size="sm" />}
      {q.data && q.data.length === 0 && <Alert color="orange" m="sm" mt={0}>Пока пусто. Без этих записей соответствующие формы нечем заполнить.</Alert>}
      {q.data && q.data.length > 0 && (
        <Table.ScrollContainer minWidth={640}>
          <Table striped highlightOnHover>
            <Table.Thead><Table.Tr>{d.columns.map((c) => <Table.Th key={c.label}>{c.label}</Table.Th>)}<Table.Th w={80} /></Table.Tr></Table.Thead>
            <Table.Tbody>
              {q.data.map((r) => (
                <Table.Tr key={r.id}>
                  {d.columns.map((c) => <Table.Td key={c.label}>{c.render(r)}</Table.Td>)}
                  <Table.Td>
                    <Group gap={4} wrap="nowrap">
                      <ActionIcon variant="subtle" onClick={() => setEditing(r)} aria-label="Изменить"><IconPencil size={16} /></ActionIcon>
                      <ActionIcon variant="subtle" color="red" onClick={() => setArchiving(r)} aria-label="В архив"><IconTrash size={16} /></ActionIcon>
                    </Group>
                  </Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </Table.ScrollContainer>
      )}
      {editing && <DictForm dictKey={dictKey} row={editing === 'new' ? null : editing} onClose={() => setEditing(null)} />}
      <Modal opened={!!archiving} onClose={() => setArchiving(null)} title="Убрать в архив?">
        <Stack>
          <Text size="sm">«{archiving && d.label(archiving)}» пропадёт из списков выбора. Старые документы с этой записью не изменятся.</Text>
          <Group justify="end">
            <Button variant="default" onClick={() => setArchiving(null)}>Отмена</Button>
            <Button color="red" onClick={() => archiving && archive(archiving)}>В архив</Button>
          </Group>
        </Stack>
      </Modal>
    </Card>
  )
}

/** Вкладка «Справочники» в настройках: показываются те, что пользователь вправе менять. */
export function DictionariesPanel() {
  const { can } = useAuth()
  const keys = DICT_ORDER.filter((k) => can(DICTS[k].perm))
  const [params] = useSearchParams()
  const target = params.get('dict')
  useEffect(() => {
    if (target) document.getElementById(`dict-${target}`)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }, [target])
  return <Stack>{keys.map((k) => <DictCard key={k} dictKey={k} />)}</Stack>
}

export const canEditAnyDict = (can: (p: string) => boolean) => DICT_ORDER.some((k) => can(DICTS[k].perm))
