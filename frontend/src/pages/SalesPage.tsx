import { useMemo, useState } from 'react'
import {
  ActionIcon, Alert, Badge, Button, Card, Drawer, Group, Loader, Menu, Modal, NumberInput, ScrollArea, SegmentedControl,
  Select, SimpleGrid, Stack, Table, Tabs, Text, Textarea, TextInput, Title, Tooltip,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import {
  IconAlertTriangle, IconCheck, IconDots, IconPlus, IconSearch, IconSend, IconTrash, IconTruckDelivery,
} from '@tabler/icons-react'
import ReactECharts from 'echarts-for-react'
import { api, ApiError, type Paginated } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import {
  type Customer, DEAL_STATUSES, type Deal, KeyValue, money, ORDER_STATUS, type Order, type OrderItem, type ProductType,
  priceFor, qty, showError, StatusPill, Tile, useCommand,
} from '../features/common'
import { fmtDate, fmtDateTime, toIsoDate } from '../lib/format'
import { EmptyDictHint, QuickAdd } from '../features/Dictionaries'

const useCustomers = () =>
  useQuery({
    queryKey: ['customers', 'options'],
    queryFn: () => api<Paginated<Customer>>('/customers/', { params: { page_size: 500 } }),
    select: (d) => d.results.map((c) => ({ value: c.id, label: c.name })),
  })
const useProductTypes = () => useQuery({ queryKey: ['product-types'], queryFn: () => api<ProductType[]>('/product-types/') })

/* ---------- Клиенты ---------- */

function CustomerForm({ customer, onDone }: { customer?: Customer; onDone: (c: Customer) => void }) {
  const qc = useQueryClient()
  const [v, setV] = useState({
    kind: customer?.kind ?? 'company', name: customer?.name ?? '', inn: customer?.inn ?? '', phone: customer?.phone ?? '',
    email: customer?.email ?? '', source: customer?.source ?? '', notes: customer?.notes ?? '',
  })
  const [dups, setDups] = useState<Customer['duplicates']>([])
  const [errors, setErrors] = useState<Record<string, string>>({})
  const check = async () => {
    if (!v.phone && !v.email) return setDups([])
    setDups(await api('/customers/check-duplicates/', { params: { phone: v.phone, email: v.email, exclude: customer?.id } }))
  }
  const save = async () => {
    try {
      const c = await api<Customer>(customer ? `/customers/${customer.id}/` : '/customers/', {
        method: customer ? 'PATCH' : 'POST', body: { ...v, ...(customer ? { version: customer.version } : {}) },
      })
      qc.invalidateQueries({ queryKey: ['customers'] })
      notifications.show({ color: 'green', message: 'Клиент сохранён' })
      onDone(c)
    } catch (e) {
      if (e instanceof ApiError) setErrors(Object.fromEntries(Object.entries(e.fieldErrors).map(([k, m]) => [k, m.join(' ')])))
      showError(e)
    }
  }
  return (
    <Stack>
      <SegmentedControl data={[{ value: 'company', label: 'Компания' }, { value: 'person', label: 'Частное лицо' }]}
        value={v.kind} onChange={(kind) => setV({ ...v, kind })} />
      <TextInput label="Название или ФИО" required value={v.name} error={errors.name} onChange={(e) => setV({ ...v, name: e.currentTarget.value })} />
      <SimpleGrid cols={2}>
        <TextInput label="Телефон" value={v.phone} onBlur={check} onChange={(e) => setV({ ...v, phone: e.currentTarget.value })} />
        <TextInput label="E-mail" value={v.email} error={errors.email} onBlur={check} onChange={(e) => setV({ ...v, email: e.currentTarget.value })} />
        <TextInput label="ИНН" value={v.inn} onChange={(e) => setV({ ...v, inn: e.currentTarget.value })} />
        <Select label="Источник" data={['Сайт', 'Авито', 'Рекомендация', 'Звонок', 'Выставка', 'Повторный клиент']}
          value={v.source || null} onChange={(s) => setV({ ...v, source: s ?? '' })} searchable clearable />
      </SimpleGrid>
      {dups.length > 0 && (
        <Alert color="yellow" icon={<IconAlertTriangle />} title="Похоже, такой клиент уже есть">
          {dups.map((d) => <Text key={d.id} size="sm">{d.name} · {d.phone} {d.email}</Text>)}
          <Text size="xs" c="dimmed" mt={4}>Сохранить всё равно можно, если это другой клиент.</Text>
        </Alert>
      )}
      <Textarea label="Заметки" value={v.notes} onChange={(e) => setV({ ...v, notes: e.currentTarget.value })} />
      <Button onClick={save}>Сохранить</Button>
    </Stack>
  )
}

function CustomersTab() {
  const [search, setSearch] = useState('')
  const [edit, setEdit] = useState<Customer | null | undefined>(undefined)
  const q = useQuery({
    queryKey: ['customers', search],
    queryFn: () => api<Paginated<Customer>>('/customers/', { params: { search, page_size: 200 } }),
  })
  return (
    <Stack>
      <Group>
        <TextInput leftSection={<IconSearch size={16} />} placeholder="Поиск: название, телефон, e-mail, ИНН" value={search}
          onChange={(e) => setSearch(e.currentTarget.value)} style={{ flex: 1 }} />
        <Button leftSection={<IconPlus size={16} />} onClick={() => setEdit(null)}>Клиент</Button>
      </Group>
      <Table highlightOnHover striped>
        <Table.Thead><Table.Tr><Table.Th>Клиент</Table.Th><Table.Th>Телефон</Table.Th><Table.Th>E-mail</Table.Th>
          <Table.Th>Источник</Table.Th><Table.Th>Менеджер</Table.Th><Table.Th>Заказов</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {q.data?.results.map((c) => (
            <Table.Tr key={c.id} style={{ cursor: 'pointer' }} onClick={() => setEdit(c)}>
              <Table.Td>{c.name} {c.duplicates.length > 0 && <Badge color="yellow" size="xs">возможный дубль</Badge>}</Table.Td>
              <Table.Td>{c.phone}</Table.Td><Table.Td>{c.email}</Table.Td><Table.Td>{c.source}</Table.Td>
              <Table.Td>{c.manager_name}</Table.Td><Table.Td>{c.orders_count}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      <Modal opened={edit !== undefined} onClose={() => setEdit(undefined)} title={edit ? edit.name : 'Новый клиент'} size="lg">
        {edit !== undefined && <CustomerForm customer={edit ?? undefined} onDone={() => setEdit(undefined)} />}
      </Modal>
    </Stack>
  )
}

/* ---------- Сделки ---------- */

function DealForm({ deal, onDone }: { deal?: Deal; onDone: () => void }) {
  const qc = useQueryClient()
  const customers = useCustomers()
  const types = useProductTypes()
  const [newCustomer, setNewCustomer] = useState(false)
  const [v, setV] = useState({
    customer: deal?.customer ?? null as string | null, title: deal?.title ?? '', product_type: deal?.product_type ?? null as string | null,
    area_m2: deal?.area_m2 ?? '', amount: deal?.amount ?? '', probability: deal?.probability ?? 20,
    expected_confirm_date: deal?.expected_confirm_date ?? null as string | null,
    expected_production_date: deal?.expected_production_date ?? null as string | null, next_step: deal?.next_step ?? '',
    status: deal?.status ?? 'lead', lost_reason: deal?.lost_reason ?? '',
  })
  const save = async () => {
    try {
      await api(deal ? `/deals/${deal.id}/` : '/deals/', {
        method: deal ? 'PATCH' : 'POST',
        body: { ...v, area_m2: v.area_m2 === '' ? null : v.area_m2, amount: v.amount === '' ? null : v.amount,
          ...(deal ? { version: deal.version } : {}) },
      })
      qc.invalidateQueries({ queryKey: ['deals'] })
      notifications.show({ color: 'green', message: 'Сделка сохранена' })
      onDone()
    } catch (e) { showError(e) }
  }
  if (newCustomer) return <CustomerForm onDone={(c) => { setV({ ...v, customer: c.id }); setNewCustomer(false) }} />
  return (
    <Stack>
      <Group align="end">
        <Select label="Клиент" required data={customers.data ?? []} value={v.customer} searchable style={{ flex: 1 }}
          onChange={(customer) => setV({ ...v, customer })} />
        <Button variant="light" onClick={() => setNewCustomer(true)}>Новый клиент</Button>
      </Group>
      <TextInput label="Что продаём" placeholder="Например: ангар 24×48, стены" value={v.title} onChange={(e) => setV({ ...v, title: e.currentTarget.value })} />
      <SimpleGrid cols={3}>
        <Stack gap={2}>
          <Group gap="xs" align="end" wrap="nowrap">
            <Select label="Тип панели" data={(types.data ?? []).map((t) => ({ value: t.id, label: t.name }))} value={v.product_type}
              onChange={(product_type) => setV({ ...v, product_type })} clearable searchable style={{ flex: 1 }}
              nothingFoundMessage="Нет типов панелей" />
            <QuickAdd dictKey="product-types" onCreated={(r) => setV((s) => ({ ...s, product_type: r.id }))} />
          </Group>
          <EmptyDictHint dictKey="product-types" show={!!types.data && types.data.length === 0} />
        </Stack>
        <NumberInput label="Площадь, м²" value={v.area_m2 ?? ''} onChange={(a) => setV({ ...v, area_m2: String(a) })} thousandSeparator=" " />
        <NumberInput label="Сумма, ₽" value={v.amount ?? ''} onChange={(a) => setV({ ...v, amount: String(a) })} thousandSeparator=" " />
        <NumberInput label="Вероятность, %" min={0} max={100} value={v.probability} onChange={(p) => setV({ ...v, probability: Number(p) })} />
        <DatePickerInput label="Ожидаем решение" valueFormat="DD.MM.YYYY" value={v.expected_confirm_date} clearable
          onChange={(d) => setV({ ...v, expected_confirm_date: toIsoDate(d) })} />
        <DatePickerInput label="Ожидаем производство" valueFormat="DD.MM.YYYY" value={v.expected_production_date} clearable
          onChange={(d) => setV({ ...v, expected_production_date: toIsoDate(d) })} />
      </SimpleGrid>
      <TextInput label="Следующий шаг" value={v.next_step} onChange={(e) => setV({ ...v, next_step: e.currentTarget.value })} />
      <Select label="Этап" data={DEAL_STATUSES} value={v.status} onChange={(s) => setV({ ...v, status: s ?? 'lead' })} />
      {v.status === 'lost' && <Textarea label="Причина отказа" required value={v.lost_reason}
        onChange={(e) => setV({ ...v, lost_reason: e.currentTarget.value })} />}
      <Button onClick={save} disabled={!v.customer || !v.title}>Сохранить</Button>
    </Stack>
  )
}

function DealsTab({ openOrder }: { openOrder: (id: string) => void }) {
  const qc = useQueryClient()
  const [edit, setEdit] = useState<Deal | null | undefined>(undefined)
  const deals = useQuery({ queryKey: ['deals'], queryFn: () => api<Paginated<Deal>>('/deals/', { params: { page_size: 500 } }) })
  const move = async (d: Deal, status: string) => {
    if (status === 'lost') return setEdit({ ...d, status: 'lost' })
    try {
      await api(`/deals/${d.id}/`, { method: 'PATCH', body: { status, version: d.version } })
      qc.invalidateQueries({ queryKey: ['deals'] })
    } catch (e) { showError(e) }
  }
  const createOrder = async (d: Deal) => {
    try {
      const o = await api<Order>(`/deals/${d.id}/create-order/`, { method: 'POST' })
      qc.invalidateQueries({ queryKey: ['orders'] })
      openOrder(o.id)
    } catch (e) { showError(e) }
  }
  return (
    <Stack>
      <Group justify="space-between">
        <Text c="dimmed" size="sm">Перемещайте сделку по этапам через меню «…». Выигранная сделка превращается в заказ одной кнопкой.</Text>
        <Button leftSection={<IconPlus size={16} />} onClick={() => setEdit(null)}>Сделка</Button>
      </Group>
      <ScrollArea>
        <Group align="start" wrap="nowrap" gap="sm">
          {DEAL_STATUSES.map((st) => {
            const items = deals.data?.results.filter((d) => d.status === st.value) ?? []
            const sum = items.reduce((s, d) => s + Number(d.amount || 0), 0)
            return (
              <Card key={st.value} withBorder w={260} miw={260} bg="gray.0" padding="xs">
                <Group justify="space-between" mb="xs">
                  <Badge color={st.color} variant="light">{st.label}</Badge>
                  <Text size="xs" c="dimmed">{items.length} · {money(sum)}</Text>
                </Group>
                <Stack gap="xs">
                  {items.map((d) => (
                    <Card key={d.id} withBorder padding="xs" style={{ cursor: 'pointer' }} onClick={() => setEdit(d)}>
                      <Group justify="space-between" wrap="nowrap" align="start">
                        <Text fw={600} size="sm">{d.title}</Text>
                        <Menu position="bottom-end">
                          <Menu.Target>
                            <ActionIcon variant="subtle" size="sm" onClick={(e) => e.stopPropagation()} aria-label="Действия"><IconDots size={14} /></ActionIcon>
                          </Menu.Target>
                          <Menu.Dropdown onClick={(e) => e.stopPropagation()}>
                            {d.status === 'won' && <Menu.Item onClick={() => createOrder(d)}>Создать заказ</Menu.Item>}
                            <Menu.Label>Перевести на этап</Menu.Label>
                            {DEAL_STATUSES.filter((s) => s.value !== d.status).map((s) => (
                              <Menu.Item key={s.value} onClick={() => move(d, s.value)}>{s.label}</Menu.Item>
                            ))}
                          </Menu.Dropdown>
                        </Menu>
                      </Group>
                      <Text size="xs" c="dimmed">{d.customer_name}</Text>
                      <Group gap={6} mt={4}>
                        <Text size="xs">{money(d.amount)}</Text>
                        {d.area_m2 && <Text size="xs" c="dimmed">· {qty(d.area_m2, 'м²')}</Text>}
                        <Badge size="xs" variant="outline">{d.probability}%</Badge>
                      </Group>
                      {d.next_step && <Text size="xs" mt={4}>→ {d.next_step}</Text>}
                    </Card>
                  ))}
                </Stack>
              </Card>
            )
          })}
        </Group>
      </ScrollArea>
      <Modal opened={edit !== undefined} onClose={() => setEdit(undefined)} title={edit?.id ? edit.title : 'Новая сделка'} size="lg">
        {edit !== undefined && <DealForm deal={edit ?? undefined} onDone={() => setEdit(undefined)} />}
      </Modal>
    </Stack>
  )
}

/* ---------- Заказы ---------- */

const emptyItem = (pt?: ProductType): OrderItem => ({
  product_type: pt?.id ?? '', length_mm: 6000, width_mm: Math.min(Math.max(1190, pt?.min_width_mm ?? 0), pt?.max_width_mm ?? 1190), thickness_mm: pt?.thicknesses_mm?.[0] ?? null, color: '',
  quantity: 1, price_per_m2: priceFor(pt, pt?.thicknesses_mm?.[0]) ?? '', inserts: '', note: '', cuts_count: 0, cutting_price: 0, inserts_count: 0, inserts_price: 0,
})

function calcTotals(items: OrderItem[], discount: number, services: number, vatMode: string, vatRate: number) {
  const area = items.reduce((s, i) => s + (i.length_mm * i.width_mm * i.quantity) / 1e6, 0)
  const extras = items.reduce((s, i) => s + Number(i.cuts_count || 0) * Number(i.cutting_price || 0) + Number(i.inserts_count || 0) * Number(i.inserts_price || 0), 0)
  const subtotal = items.reduce((s, i) => s + ((i.length_mm * i.width_mm * i.quantity) / 1e6) * Number(i.price_per_m2 || 0), 0) + extras
  const total = subtotal - discount + services
  const vat = vatMode === 'included' ? (total * vatRate) / (100 + vatRate) : vatMode === 'on_top' ? (total * vatRate) / 100 : 0
  return { area, extras, total, vat, grand: vatMode === 'on_top' ? total + vat : total }
}

function OrderEditor({ order, onSaved }: { order?: Order; onSaved: (o: Order) => void }) {
  const qc = useQueryClient()
  const customers = useCustomers()
  const types = useProductTypes()
  const typeMap = useMemo(() => Object.fromEntries((types.data ?? []).map((t) => [t.id, t])), [types.data])
  const [v, setV] = useState({
    customer: order?.customer ?? null as string | null, due_date: order?.due_date ?? null as string | null,
    vat_mode: order?.vat_mode ?? 'included', vat_rate: Number(order?.vat_rate ?? 20),
    discount_amount: Number(order?.discount_amount ?? 0), services_amount: Number(order?.services_amount ?? 0),
    paid_amount: Number(order?.paid_amount ?? 0), payment_status: order?.payment_status ?? 'unpaid',
    payment_terms: order?.payment_terms ?? '', shipment_plan: order?.shipment_plan ?? '', comment: order?.comment ?? '',
  })
  const [items, setItems] = useState<OrderItem[]>(order?.items ?? [])
  const [newCustomer, setNewCustomer] = useState(false)
  const t = calcTotals(items, v.discount_amount, v.services_amount, v.vat_mode, v.vat_rate)
  const setItem = (i: number, patch: Partial<OrderItem>) => setItems(items.map((it, k) => (k === i ? { ...it, ...patch } : it)))
  const problems = (it: OrderItem) => {
    const pt = typeMap[it.product_type]
    if (!pt) return []
    const p: string[] = []
    if (it.length_mm < pt.min_length_mm || it.length_mm > pt.max_length_mm) p.push(`длина ${pt.min_length_mm}–${pt.max_length_mm}`)
    if (it.width_mm < pt.min_width_mm || it.width_mm > pt.max_width_mm) p.push(`ширина ${pt.min_width_mm}–${pt.max_width_mm}`)
    if (pt.thicknesses_mm.length && it.thickness_mm && !pt.thicknesses_mm.includes(it.thickness_mm)) p.push(`толщина ${pt.thicknesses_mm.join('/')}`)
    return p
  }
  const save = async () => {
    try {
      const o = await api<Order>(order ? `/orders/${order.id}/` : '/orders/', {
        method: order ? 'PATCH' : 'POST',
        body: { ...v, items: items.map((it) => ({ ...it, price_per_m2: String(it.price_per_m2 || 0) })), ...(order ? { version: order.version } : {}) },
      })
      qc.invalidateQueries({ queryKey: ['orders'] })
      notifications.show({ color: 'green', message: order ? 'Заказ сохранён' : `Заказ ${o.number} создан` })
      onSaved(o)
    } catch (e) { showError(e) }
  }
  if (newCustomer) return <CustomerForm onDone={(c) => { setV({ ...v, customer: c.id }); setNewCustomer(false) }} />
  return (
    <Stack>
      <Text fw={600}>1. Клиент и срок</Text>
      <Group align="end">
        <Select label="Клиент" data={customers.data ?? []} value={v.customer} searchable style={{ flex: 1 }} required
          onChange={(customer) => setV({ ...v, customer })} />
        <Button variant="light" onClick={() => setNewCustomer(true)}>Новый клиент</Button>
        <DatePickerInput label="Обещанный срок готовности" valueFormat="DD.MM.YYYY" value={v.due_date} required w={220}
          onChange={(d) => setV({ ...v, due_date: toIsoDate(d) })} />
      </Group>
      <Text fw={600}>2. Панели</Text>
      <Stack gap="sm">
        {items.map((it, i) => {
          const pt = typeMap[it.product_type]
          const pr = problems(it)
          const area = (it.length_mm * it.width_mm * it.quantity) / 1e6
          const panels = area * Number(it.price_per_m2 || 0)
          const extras = (Number(it.cuts_count || 0) * Number(it.cutting_price || 0) + Number(it.inserts_count || 0) * Number(it.inserts_price || 0))
          return (
            <Card key={i} withBorder padding="sm">
              <Group justify="space-between" mb="xs">
                <Text fw={600} size="sm">Позиция {i + 1}</Text>
                <Group gap="md">
                  <Text size="sm">{qty(area, 'м²')} · <b>{money(panels + extras)}</b></Text>
                  <ActionIcon variant="subtle" color="red" onClick={() => setItems(items.filter((_, k) => k !== i))} aria-label="Удалить позицию"><IconTrash size={16} /></ActionIcon>
                </Group>
              </Group>
              <SimpleGrid cols={{ base: 2, sm: 4, lg: 8 }} spacing="sm">
                <div style={{ gridColumn: 'span 2' }}>
                  <Select label="Тип панели" data={(types.data ?? []).map((x) => ({ value: x.id, label: x.name }))} value={it.product_type || null}
                    placeholder="Выберите" searchable nothingFoundMessage="Нет типов панелей" error={!it.product_type}
                    onChange={(id) => { const p = typeMap[id ?? '']; setItem(i, { product_type: id ?? '', thickness_mm: p?.thicknesses_mm[0] ?? null, price_per_m2: priceFor(p, p?.thicknesses_mm[0]) ?? it.price_per_m2 }) }} />
                  {pr.length > 0 && <Text size="xs" c="orange">Вне справочника: {pr.join(', ')}</Text>}
                </div>
                <NumberInput label="Длина, мм" value={it.length_mm} min={1} hideControls onChange={(x) => setItem(i, { length_mm: Number(x) })} />
                <NumberInput label="Ширина, мм" value={it.width_mm} min={1} hideControls onChange={(x) => setItem(i, { width_mm: Number(x) })} />
                {pt?.thicknesses_mm?.length
                  ? <Select label="Толщина, мм" data={pt.thicknesses_mm.map(String)} value={it.thickness_mm ? String(it.thickness_mm) : null}
                      onChange={(x) => { const t = x ? Number(x) : null; setItem(i, { thickness_mm: t, price_per_m2: (t && pt.thickness_prices?.[String(t)]) || it.price_per_m2 }) }} />
                  : <NumberInput label="Толщина, мм" value={it.thickness_mm ?? ''} min={1} hideControls
                      onChange={(x) => setItem(i, { thickness_mm: x === '' ? null : Number(x) })} />}
                <NumberInput label="Кол-во, шт" value={it.quantity} min={1} onChange={(x) => setItem(i, { quantity: Number(x) })} />
                <NumberInput label="Цена за м², ₽" value={it.price_per_m2 ?? ''} min={0} hideControls thousandSeparator=" "
                  onChange={(x) => setItem(i, { price_per_m2: String(x) })} />
                <TextInput label="Цвет / RAL" value={it.color} onChange={(e) => setItem(i, { color: e.currentTarget.value })} />
                <NumberInput label="Резов (всего), шт" value={it.cuts_count ?? 0} min={0} allowDecimal={false}
                  onChange={(x) => setItem(i, { cuts_count: Number(x) || 0 })} />
                <NumberInput label="Цена реза, ₽" value={it.cutting_price ?? ''} min={0} hideControls thousandSeparator=" " placeholder="0"
                  onChange={(x) => setItem(i, { cutting_price: x === '' ? 0 : String(x) })} />
                <TextInput label="Закладные (какие)" placeholder="например, под крепёж" value={it.inserts} style={{ gridColumn: 'span 2' }}
                  onChange={(e) => setItem(i, { inserts: e.currentTarget.value })} />
                <NumberInput label="Закладных, шт" value={it.inserts_count ?? 0} min={0} allowDecimal={false}
                  onChange={(x) => setItem(i, { inserts_count: Number(x) || 0 })} />
                <NumberInput label="Цена закладной, ₽" value={it.inserts_price ?? ''} min={0} hideControls thousandSeparator=" " placeholder="0"
                  onChange={(x) => setItem(i, { inserts_price: x === '' ? 0 : String(x) })} />
              </SimpleGrid>
              {extras > 0 && <Text size="xs" c="dimmed" mt={6}>Панели {money(panels)} + раскрой и закладные {money(extras)}</Text>}
            </Card>
          )
        })}
      </Stack>
      <EmptyDictHint dictKey="product-types" show={!!types.data && types.data.length === 0} />
      <Group gap="sm">
        <Button variant="light" leftSection={<IconPlus size={16} />} w="fit-content"
          onClick={() => {
            const last = items[items.length - 1]  // цены реза и закладной обычно одинаковые — берём из прошлой позиции
            setItems([...items, { ...emptyItem(types.data?.[0]), cutting_price: last?.cutting_price ?? 0, inserts_price: last?.inserts_price ?? 0 }])
          }}>Добавить позицию</Button>
        <QuickAdd dictKey="product-types" label="Новый тип панели" onCreated={(r) => {
          const nt = r as unknown as ProductType
          const fill = (it: OrderItem): OrderItem => (it.product_type ? it : { ...it, product_type: nt.id, thickness_mm: nt.thicknesses_mm[0] ?? null, price_per_m2: priceFor(nt, nt.thicknesses_mm[0]) ?? it.price_per_m2 })
          setItems((cur) => (cur.length ? cur.map(fill) : [emptyItem(nt)]))
        }} />
      </Group>
      <Text fw={600}>3. Деньги и условия</Text>
      <SimpleGrid cols={{ base: 2, md: 4 }}>
        <Select label="НДС" data={[{ value: 'none', label: 'Без НДС' }, { value: 'included', label: 'НДС в сумме' }, { value: 'on_top', label: 'НДС сверху' }]}
          value={v.vat_mode} onChange={(x) => setV({ ...v, vat_mode: x ?? 'none' })} />
        <NumberInput label="Ставка НДС, %" value={v.vat_rate} disabled={v.vat_mode === 'none'} onChange={(x) => setV({ ...v, vat_rate: Number(x) })} />
        <NumberInput label="Скидка, ₽" value={v.discount_amount} thousandSeparator=" " onChange={(x) => setV({ ...v, discount_amount: Number(x) })} />
        <NumberInput label="Доставка и услуги, ₽" value={v.services_amount} thousandSeparator=" " onChange={(x) => setV({ ...v, services_amount: Number(x) })} />
        <Select label="Оплата" data={[{ value: 'unpaid', label: 'Не оплачен' }, { value: 'partial', label: 'Частично' }, { value: 'paid', label: 'Оплачен' }]}
          value={v.payment_status} onChange={(x) => setV({ ...v, payment_status: x ?? 'unpaid' })} />
        <NumberInput label="Получено, ₽" value={v.paid_amount} thousandSeparator=" " onChange={(x) => setV({ ...v, paid_amount: Number(x) })} />
        <TextInput label="Условия оплаты" value={v.payment_terms} onChange={(e) => setV({ ...v, payment_terms: e.currentTarget.value })} />
        <TextInput label="План отгрузки" value={v.shipment_plan} onChange={(e) => setV({ ...v, shipment_plan: e.currentTarget.value })} />
      </SimpleGrid>
      <Textarea label="Комментарий для производства" value={v.comment} onChange={(e) => setV({ ...v, comment: e.currentTarget.value })} />
      <Card withBorder bg="gray.0">
        <Group justify="space-between">
          <Text>Площадь: <b>{qty(t.area, 'м²')}</b></Text>
          {t.extras > 0 && <Text>Раскрой и закладные: {money(t.extras)}</Text>}
          <Text>НДС: {money(t.vat)}</Text>
          <Text size="lg">Итого: <b>{money(t.grand)}</b></Text>
        </Group>
      </Card>
      <Group justify="end">
        {items.some((it) => !it.product_type) && <Text size="sm" c="red">Выберите тип панели во всех позициях</Text>}
        <Button onClick={save} disabled={!v.customer || items.some((it) => !it.product_type)}>Сохранить заказ</Button>
      </Group>
    </Stack>
  )
}

function OrderView({ order }: { order: Order }) {
  const { can } = useAuth()
  const cmd = useCommand([['orders'], ['production-jobs']])
  const [problems, setProblems] = useState<string[] | null>(null)
  const [reasonFor, setReasonFor] = useState<'revise' | 'cancel' | null>(null)
  const [reason, setReason] = useState('')
  const run = (action: string, body?: Record<string, unknown>, ok?: string) =>
    cmd.mutate({ path: `/orders/${order.id}/${action}/`, body, idem: action === 'submit-to-production' },
      { onSuccess: () => { if (ok) notifications.show({ color: 'green', message: ok }); setReasonFor(null); setReason('') } })
  const submit = async () => {
    const r = await api<{ problems: string[] }>(`/orders/${order.id}/check-submit/`, { method: 'POST' })
    if (r.problems.length) return setProblems(r.problems)
    run('submit-to-production', undefined, 'Заказ передан в производство')
  }
  const editable = order.status === 'draft' || order.status === 'agreed'
  return (
    <Stack>
      <Group gap="xs">
        {order.status === 'draft' && <Button onClick={() => run('agree', undefined, 'Заказ согласован')} loading={cmd.isPending}>Согласовать с клиентом</Button>}
        {order.status === 'agreed' && <Button leftSection={<IconSend size={16} />} onClick={submit} loading={cmd.isPending}>Передать в производство</Button>}
        {['submitted', 'accepted', 'in_production'].includes(order.status) &&
          <Button variant="light" onClick={() => setReasonFor('revise')}>Изменить спецификацию</Button>}
        {order.status === 'ready' && <Button leftSection={<IconTruckDelivery size={16} />} color="green" onClick={() => run('ship', undefined, 'Отгрузка отмечена')}>Отгружен</Button>}
        {!['shipped', 'closed', 'cancelled'].includes(order.status) &&
          <Button variant="subtle" color="red" onClick={() => setReasonFor('cancel')}>Отменить заказ</Button>}
      </Group>
      {problems && (
        <Alert color="orange" title="Перед передачей исправьте" withCloseButton onClose={() => setProblems(null)}>
          {problems.map((p) => <Text key={p} size="sm">• {p}</Text>)}
        </Alert>
      )}
      {order.job?.status === 'returned' && order.status === 'agreed' && (
        <Alert color="red" title="Производство вернуло заказ">{order.job.return_reason}</Alert>
      )}
      {order.cancel_reason && <Alert color="red" title="Заказ отменён">{order.cancel_reason}</Alert>}
      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Card withBorder>
          <Stack gap={4}>
            <KeyValue label="Клиент">{order.customer_name}</KeyValue>
            <KeyValue label="Менеджер">{order.manager_name}</KeyValue>
            <KeyValue label="Обещанный срок">{fmtDate(order.due_date)}</KeyValue>
            <KeyValue label="Оплата">{order.payment_label} · {money(order.paid_amount)}</KeyValue>
            <KeyValue label="Спецификация">версия {order.spec_version}</KeyValue>
            <KeyValue label="Передан">{fmtDateTime(order.submitted_at)}</KeyValue>
            {order.shipped_at && <KeyValue label="Отгружен">{fmtDateTime(order.shipped_at)}</KeyValue>}
          </Stack>
        </Card>
        <Card withBorder>
          <Stack gap={4}>
            <KeyValue label="Площадь">{qty(order.totals.area_m2, 'м²')}</KeyValue>
            {Number(order.totals.cutting || 0) > 0 && <KeyValue label="в т. ч. раскрой">{money(order.totals.cutting)}</KeyValue>}
            {Number(order.totals.inserts || 0) > 0 && <KeyValue label="в т. ч. закладные">{money(order.totals.inserts)}</KeyValue>}
            <KeyValue label="Сумма без скидки">{money(order.totals.subtotal)}</KeyValue>
            <KeyValue label="НДС">{money(order.totals.vat)}</KeyValue>
            <KeyValue label="Итого к оплате"><b>{money(order.totals.grand_total)}</b></KeyValue>
            {order.job && <KeyValue label="Производство">
              <StatusPill map={ORDER_STATUS} status={order.status} label={order.job.status_label} />{' '}
              {order.job.planned_start && `${fmtDate(order.job.planned_start)} – ${fmtDate(order.job.planned_end)}`}
            </KeyValue>}
          </Stack>
        </Card>
      </SimpleGrid>
      {!editable && (
        <Table>
          <Table.Thead><Table.Tr><Table.Th>Тип</Table.Th><Table.Th>Размер, мм</Table.Th><Table.Th>Цвет</Table.Th>
            <Table.Th>Кол-во</Table.Th><Table.Th>м²</Table.Th><Table.Th>Раскрой</Table.Th><Table.Th>Закладные</Table.Th><Table.Th>Сумма</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {order.items.map((it) => (
              <Table.Tr key={it.id}>
                <Table.Td>{it.product_type_name}</Table.Td><Table.Td>{it.length_mm}×{it.width_mm}×{it.thickness_mm ?? '—'}</Table.Td>
                <Table.Td>{it.color}</Table.Td><Table.Td>{it.quantity}</Table.Td><Table.Td>{qty(it.area_m2)}</Table.Td>
                <Table.Td>{it.cuts_count ? `${it.cuts_count} × ${money(it.cutting_price)}` : '—'}</Table.Td>
                <Table.Td>{[it.inserts, it.inserts_count ? `${it.inserts_count} × ${money(it.inserts_price)}` : ''].filter(Boolean).join(' · ') || '—'}</Table.Td>
                <Table.Td>{money(it.amount)}</Table.Td>
              </Table.Tr>
            ))}
          </Table.Tbody>
        </Table>
      )}
      {editable && order.items.some((i) => i.problems?.length && !i.exception_approved) && (
        <Alert color="orange" title="Нестандартные габариты">
          {order.items.filter((i) => i.problems?.length && !i.exception_approved).map((i) => (
            <Group key={i.id} justify="space-between">
              <Text size="sm">{i.product_type_name} {i.length_mm}×{i.width_mm}: {i.problems?.join(' ')}</Text>
              {can('sales.approve_exceptions') && (
                <Button size="xs" leftSection={<IconCheck size={14} />} onClick={() => run('approve-exception', { item_id: i.id }, 'Исключение подтверждено')}>Подтвердить</Button>
              )}
            </Group>
          ))}
        </Alert>
      )}
      <Modal opened={!!reasonFor} onClose={() => setReasonFor(null)} title={reasonFor === 'cancel' ? 'Отмена заказа' : 'Изменение спецификации'}>
        <Stack>
          {reasonFor === 'revise' && <Text size="sm">Заказ вернётся в статус «Согласован», производство увидит пометку «спецификация изменена». Уже выполненные факты сохранятся.</Text>}
          {reasonFor === 'cancel' && <Text size="sm">Резервы сырья будут сняты, задания отменены.</Text>}
          <Textarea label="Причина" required value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
          <Button color={reasonFor === 'cancel' ? 'red' : 'blue'} disabled={!reason.trim()} loading={cmd.isPending}
            onClick={() => run(reasonFor === 'cancel' ? 'cancel' : 'revise', { reason })}>Подтвердить</Button>
        </Stack>
      </Modal>
    </Stack>
  )
}

function OrderDrawer({ id, onClose }: { id: string | null; onClose: (newId?: string) => void }) {
  const creating = id === 'new'
  const q = useQuery({ queryKey: ['orders', id], queryFn: () => api<Order>(`/orders/${id}/`), enabled: !!id && !creating })
  const o = q.data
  return (
    <Drawer opened={!!id} onClose={() => onClose()} position="right" size="80rem"
      title={creating ? <Text fw={700} size="lg" component="span">Новый заказ</Text> : o && (
        <Group gap="sm"><Text fw={700} size="lg" component="span">Заказ {o.number}</Text><StatusPill map={ORDER_STATUS} status={o.status} label={o.status_label} /></Group>
      )}>
      {creating && <OrderEditor onSaved={(n) => onClose(n.id)} />}
      {!creating && !o && <Loader />}
      {o && (
        <Stack>
          <OrderView order={o} />
          {(o.status === 'draft' || o.status === 'agreed') && <OrderEditor key={o.version} order={o} onSaved={() => q.refetch()} />}
        </Stack>
      )}
    </Drawer>
  )
}

function OrdersTab({ open }: { open: (id: string) => void }) {
  const [scope, setScope] = useState('active')
  const [search, setSearch] = useState('')
  const statuses = scope === 'active' ? 'draft,agreed,submitted,accepted,in_production,ready,paused' : scope === 'done' ? 'shipped,closed,cancelled' : ''
  const q = useQuery({
    queryKey: ['orders', scope, search],
    queryFn: () => api<Paginated<Order>>('/orders/', { params: { status__in: statuses, search, page_size: 200 } }),
  })
  return (
    <Stack>
      <Group>
        <SegmentedControl value={scope} onChange={setScope} data={[{ value: 'active', label: 'В работе' }, { value: 'done', label: 'Завершённые' }, { value: 'all', label: 'Все' }]} />
        <TextInput leftSection={<IconSearch size={16} />} placeholder="Номер или клиент" value={search} onChange={(e) => setSearch(e.currentTarget.value)} style={{ flex: 1 }} />
        <Button leftSection={<IconPlus size={16} />} onClick={() => open('new')}>Заказ</Button>
      </Group>
      <ScrollArea>
        <Table highlightOnHover miw={820}>
          <Table.Thead><Table.Tr><Table.Th>№</Table.Th><Table.Th>Клиент</Table.Th><Table.Th>Статус</Table.Th><Table.Th>Площадь</Table.Th>
            <Table.Th>Сумма</Table.Th><Table.Th>Оплата</Table.Th><Table.Th>Срок</Table.Th></Table.Tr></Table.Thead>
          <Table.Tbody>
            {q.data?.results.map((o) => {
              const late = o.due_date && new Date(o.due_date) < new Date() && !['shipped', 'closed', 'cancelled'].includes(o.status)
              return (
                <Table.Tr key={o.id} style={{ cursor: 'pointer' }} onClick={() => open(o.id)}>
                  <Table.Td fw={600}>{o.number}</Table.Td><Table.Td>{o.customer_name}</Table.Td>
                  <Table.Td><StatusPill map={ORDER_STATUS} status={o.status} label={o.status_label} />
                    {o.job?.spec_changed && <Tooltip label="Спецификация изменена после принятия"><Badge color="orange" size="xs" ml={4}>изм.</Badge></Tooltip>}</Table.Td>
                  <Table.Td>{qty(o.totals.area_m2, 'м²')}</Table.Td><Table.Td>{money(o.totals.grand_total)}</Table.Td>
                  <Table.Td>{o.payment_label}</Table.Td>
                  <Table.Td c={late ? 'red' : undefined}>{fmtDate(o.due_date)}</Table.Td>
                </Table.Tr>
              )
            })}
          </Table.Tbody>
        </Table>
      </ScrollArea>
      {q.data?.results.length === 0 && <Text c="dimmed" ta="center">Заказов нет</Text>}
    </Stack>
  )
}

/* ---------- Показатели ---------- */

interface SalesDash {
  period_days: number; funnel: Record<string, number>; conversion_pct: number | null
  by_source: { source: string; deals: number; won: number }[]; revenue: number | null; avg_check: number | null
  confirmed_area_m2: number; confirmed_orders: number; potential_area_m2: number | null; potential_amount: number | null
}

function SalesDashboard() {
  const q = useQuery({ queryKey: ['sales-dashboard'], queryFn: () => api<SalesDash>('/sales/dashboard/') })
  const d = q.data
  if (!d) return <Loader />
  return (
    <Stack>
      <SimpleGrid cols={{ base: 2, md: 4 }}>
        <Tile label={`Выручка за ${d.period_days} дн.`} value={money(d.revenue)} hint="по отгруженным заказам, без НДС" />
        <Tile label="Средний чек" value={money(d.avg_check)} />
        <Tile label="Конверсия сделок" value={d.conversion_pct === null ? 'нет данных' : `${d.conversion_pct}%`} hint="выиграно / закрыто" />
        <Tile label="Подтверждённый объём" value={qty(d.confirmed_area_m2, 'м²')} hint={`${d.confirmed_orders} заказов в работе`} />
        <Tile label="Потенциальный объём" value={qty(d.potential_area_m2, 'м²')} hint={`${money(d.potential_amount)} в открытых сделках`} />
      </SimpleGrid>
      <SimpleGrid cols={{ base: 1, md: 2 }}>
        <Card withBorder>
          <Text fw={600}>Воронка сделок</Text>
          <ReactECharts style={{ height: 280 }} option={{
            tooltip: {}, grid: { left: 110, right: 20, top: 10, bottom: 20 },
            xAxis: { type: 'value', minInterval: 1 },
            yAxis: { type: 'category', inverse: true, data: DEAL_STATUSES.map((s) => s.label) },
            series: [{ type: 'bar', data: DEAL_STATUSES.map((s) => d.funnel[s.value] ?? 0), itemStyle: { color: '#228be6' }, label: { show: true, position: 'right' } }],
          }} />
        </Card>
        <Card withBorder>
          <Text fw={600} mb="xs">Источники клиентов</Text>
          <Table>
            <Table.Thead><Table.Tr><Table.Th>Источник</Table.Th><Table.Th>Сделок</Table.Th><Table.Th>Выиграно</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {d.by_source.map((s) => <Table.Tr key={s.source}><Table.Td>{s.source}</Table.Td><Table.Td>{s.deals}</Table.Td><Table.Td>{s.won}</Table.Td></Table.Tr>)}
            </Table.Tbody>
          </Table>
        </Card>
      </SimpleGrid>
    </Stack>
  )
}

export function SalesPage() {
  const [tab, setTab] = useState<string | null>('orders')
  const [orderId, setOrderId] = useState<string | null>(null)
  return (
    <Stack>
      <Title order={2}>Продажи</Title>
      <Tabs value={tab} onChange={setTab} keepMounted={false}>
        <Tabs.List>
          <Tabs.Tab value="orders">Заказы</Tabs.Tab>
          <Tabs.Tab value="deals">Сделки</Tabs.Tab>
          <Tabs.Tab value="customers">Клиенты</Tabs.Tab>
          <Tabs.Tab value="dashboard">Показатели</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="orders" pt="md"><OrdersTab open={setOrderId} /></Tabs.Panel>
        <Tabs.Panel value="deals" pt="md"><DealsTab openOrder={(id) => { setTab('orders'); setOrderId(id) }} /></Tabs.Panel>
        <Tabs.Panel value="customers" pt="md"><CustomersTab /></Tabs.Panel>
        <Tabs.Panel value="dashboard" pt="md"><SalesDashboard /></Tabs.Panel>
      </Tabs>
      <OrderDrawer id={orderId} onClose={(newId) => setOrderId(newId ?? null)} />
    </Stack>
  )
}
