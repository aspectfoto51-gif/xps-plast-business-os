import { useState } from 'react'
import {
  ActionIcon, Alert, Badge, Button, Checkbox, Drawer, Group, Loader, Modal, NumberInput, ScrollArea, Select, SimpleGrid, Stack, Table, Tabs,
  Text, Textarea, TextInput, Title,
} from '@mantine/core'
import { DatePickerInput } from '@mantine/dates'
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { IconPlus, IconTrash } from '@tabler/icons-react'
import { api, type Paginated } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { type Balance, KeyValue, money, PO_STATUS, type PurchaseItem, type PurchaseOrder, qty, showError, StatusPill, type Supplier, useCommand } from '../features/common'
import { fmtDate, toIsoDate } from '../lib/format'
import { useMaterials } from './InventoryPage'
import { EmptyDictHint, QuickAdd } from '../features/Dictionaries'

const useSuppliers = () => useQuery({ queryKey: ['suppliers'], queryFn: () => api<Paginated<Supplier>>('/suppliers/', { params: { page_size: 500 } }) })

function Needs({ onCreated }: { onCreated: () => void }) {
  const { can } = useAuth()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['stock-balances'], queryFn: () => api<Balance[]>('/stock/balances/') })
  const materials = useMaterials()
  const [picked, setPicked] = useState<Set<string>>(new Set())
  const [busy, setBusy] = useState(false)
  if (!q.data) return <Loader />
  const rows = q.data.filter((r) => Number(r.recommended_qty) > 0 || r.shortage_date)
  const matMap = Object.fromEntries((materials.data?.results ?? []).map((m) => [m.id, m]))
  const create = async () => {
    setBusy(true)
    const bySupplier: Record<string, PurchaseItem[]> = {}
    const noSupplier: string[] = []
    for (const r of rows.filter((x) => picked.has(x.material_id))) {
      const m = matMap[r.material_id]
      if (!m?.supplier) { noSupplier.push(r.name); continue }
      ;(bySupplier[m.supplier] ??= []).push({ material: m.id, quantity: r.recommended_qty, price: m.price ?? '0' })
    }
    try {
      for (const [supplier, items] of Object.entries(bySupplier)) {
        await api('/purchase-orders/', { method: 'POST', body: { supplier, items } })
      }
      qc.invalidateQueries({ queryKey: ['purchase-orders'] })
      const n = Object.keys(bySupplier).length
      notifications.show({ color: 'green', message: `Создано черновиков заказов: ${n}` })
      if (noSupplier.length) notifications.show({ color: 'orange', message: `Нет основного поставщика: ${noSupplier.join(', ')}` })
      setPicked(new Set())
      if (n) onCreated()
    } catch (e) { showError(e) } finally { setBusy(false) }
  }
  return (
    <Stack>
      <Text size="sm" c="dimmed">Рекомендация = целевой запас − прогнозный остаток на дату прихода, округлено до кратности. «Заказать до» = дата дефицита − срок поставки − страховой буфер.</Text>
      {rows.length === 0 && <Alert color="green">Дефицита в ближайшие 60 дней не ожидается.</Alert>}
      {rows.length > 0 && (
        <ScrollArea>
          <Table miw={900}>
            <Table.Thead><Table.Tr><Table.Th /><Table.Th>Материал</Table.Th><Table.Th>Доступно</Table.Th><Table.Th>Ожидается</Table.Th>
              <Table.Th>Плановый расход</Table.Th><Table.Th>Ниже минимума</Table.Th><Table.Th>Заказать до</Table.Th><Table.Th>Рекомендуем</Table.Th></Table.Tr></Table.Thead>
            <Table.Tbody>
              {rows.map((r) => (
                <Table.Tr key={r.material_id}>
                  <Table.Td><Checkbox checked={picked.has(r.material_id)} aria-label="Выбрать" onChange={(e) => {
                    const s = new Set(picked); if (e.currentTarget.checked) s.add(r.material_id); else s.delete(r.material_id); setPicked(s)
                  }} /></Table.Td>
                  <Table.Td><Text fw={600} size="sm">{r.name}</Text><Text size="xs" c="dimmed">{r.sku}</Text></Table.Td>
                  <Table.Td>{qty(r.available, r.unit)}</Table.Td><Table.Td>{qty(r.expected)}</Table.Td><Table.Td>{qty(r.planned_use)}</Table.Td>
                  <Table.Td>{fmtDate(r.shortage_date)}</Table.Td>
                  <Table.Td>{r.order_by ? <Badge color={r.order_overdue ? 'red' : 'orange'}>{r.order_overdue ? 'срочно' : fmtDate(r.order_by)}</Badge> : '—'}</Table.Td>
                  <Table.Td fw={600}>{qty(r.recommended_qty, r.unit)}</Table.Td>
                </Table.Tr>
              ))}
            </Table.Tbody>
          </Table>
        </ScrollArea>
      )}
      {can('procurement.edit') && rows.length > 0 && (
        <Button w="fit-content" disabled={!picked.size} loading={busy} onClick={create}>Создать заказы поставщикам ({picked.size})</Button>
      )}
    </Stack>
  )
}

function PoEditor({ po, onDone }: { po?: PurchaseOrder; onDone: () => void }) {
  const qc = useQueryClient()
  const suppliers = useSuppliers()
  const materials = useMaterials()
  const [v, setV] = useState({ supplier: po?.supplier ?? null as string | null, expected_date: po?.expected_date ?? null as string | null,
    payment_date: po?.payment_date ?? null as string | null, comment: po?.comment ?? '' })
  const [items, setItems] = useState<PurchaseItem[]>(po?.items ?? [])
  const set = (i: number, p: Partial<PurchaseItem>) => setItems(items.map((x, k) => (k === i ? { ...x, ...p } : x)))
  const save = async () => {
    try {
      await api(po ? `/purchase-orders/${po.id}/` : '/purchase-orders/', { method: po ? 'PATCH' : 'POST',
        body: { ...v, items: items.map((i) => ({ material: i.material, quantity: String(i.quantity), price: String(i.price ?? 0) })), ...(po ? { version: po.version } : {}) } })
      qc.invalidateQueries({ queryKey: ['purchase-orders'] })
      notifications.show({ color: 'green', message: 'Заказ поставщику сохранён' })
      onDone()
    } catch (e) { showError(e) }
  }
  return (
    <Stack>
      <SimpleGrid cols={3}>
        <Stack gap={2}>
          <Group gap="xs" align="end" wrap="nowrap">
            <Select label="Поставщик" required searchable nothingFoundMessage="Нет поставщиков" style={{ flex: 1 }}
              data={(suppliers.data?.results ?? []).map((s) => ({ value: s.id, label: s.name }))} value={v.supplier} onChange={(supplier) => setV({ ...v, supplier })} />
            <QuickAdd dictKey="suppliers" onCreated={(r) => setV((s) => ({ ...s, supplier: r.id }))} />
          </Group>
          <EmptyDictHint dictKey="suppliers" show={!!suppliers.data && suppliers.data.results.length === 0} />
        </Stack>
        <DatePickerInput label="Ожидаемый приход" valueFormat="DD.MM.YYYY" value={v.expected_date} clearable onChange={(d) => setV({ ...v, expected_date: toIsoDate(d) })} />
        <DatePickerInput label="Плановая оплата" valueFormat="DD.MM.YYYY" value={v.payment_date} clearable onChange={(d) => setV({ ...v, payment_date: toIsoDate(d) })} />
      </SimpleGrid>
      <Table>
        <Table.Thead><Table.Tr><Table.Th>Материал</Table.Th><Table.Th>Количество</Table.Th><Table.Th>Цена</Table.Th><Table.Th /></Table.Tr></Table.Thead>
        <Table.Tbody>
          {items.map((it, i) => (
            <Table.Tr key={i}>
              <Table.Td><Select searchable nothingFoundMessage="Нет материалов" placeholder="Выберите" value={it.material || null} onChange={(m) => set(i, { material: m ?? '' })}
                data={(materials.data?.results ?? []).map((m) => ({ value: m.id, label: `${m.name} (${m.unit_label})` }))} /></Table.Td>
              <Table.Td><NumberInput value={it.quantity ?? ''} min={0} onChange={(x) => set(i, { quantity: String(x) })} /></Table.Td>
              <Table.Td><NumberInput value={it.price ?? ''} min={0} onChange={(x) => set(i, { price: String(x) })} /></Table.Td>
              <Table.Td><ActionIcon color="red" variant="subtle" onClick={() => setItems(items.filter((_, k) => k !== i))} aria-label="Удалить"><IconTrash size={16} /></ActionIcon></Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      <EmptyDictHint dictKey="materials" show={!!materials.data && materials.data.results.length === 0} />
      <Group gap="sm">
        <Button variant="light" w="fit-content" leftSection={<IconPlus size={16} />} onClick={() => setItems([...items, { material: '', quantity: '', price: '' }])}>Позиция</Button>
        <QuickAdd dictKey="materials" label="Новый материал" onCreated={(r) => {
          const row = { material: r.id, quantity: '', price: (r.price as string | null) ?? '' }
          setItems((cur) => { const k = cur.findIndex((x) => !x.material); return k >= 0 ? cur.map((x, j) => (j === k ? { ...x, ...row } : x)) : [...cur, row] })
        }} />
      </Group>
      <Textarea label="Комментарий" value={v.comment} onChange={(e) => setV({ ...v, comment: e.currentTarget.value })} />
      <Button onClick={save} disabled={!v.supplier || !items.length || items.some((i) => !i.material)}>Сохранить</Button>
    </Stack>
  )
}

function ReceiveModal({ po, onClose }: { po: PurchaseOrder; onClose: () => void }) {
  const cmd = useCommand([['purchase-orders'], ['stock-balances'], ['stock-movements']], 'Приход проведён')
  const [lines, setLines] = useState<Record<string, number | string>>(Object.fromEntries(po.items.map((i) => [String(i.id), Number(i.remaining)])))
  return (
    <Modal opened onClose={onClose} title={`Приход по закупке №${po.number}`} size="lg">
      <Stack>
        <Text size="sm" c="dimmed">Укажите фактически принятое количество. Остаток поставки останется в ожидании.</Text>
        {po.items.map((i) => (
          <Group key={i.id} justify="space-between">
            <Text size="sm" style={{ flex: 1 }}>{i.material_name} <Text span c="dimmed">осталось {qty(i.remaining, i.unit)}</Text></Text>
            <NumberInput w={160} min={0} value={lines[String(i.id)]} onChange={(x) => setLines({ ...lines, [String(i.id)]: x })} />
          </Group>
        ))}
        <Button loading={cmd.isPending} onClick={() => cmd.mutate({ path: `/purchase-orders/${po.id}/receive/`, body: { lines }, idem: true }, { onSuccess: onClose })}>Провести приход</Button>
      </Stack>
    </Modal>
  )
}

function PoDrawer({ id, onClose }: { id: string | null; onClose: () => void }) {
  const { can } = useAuth()
  const q = useQuery({ queryKey: ['purchase-orders', id], queryFn: () => api<PurchaseOrder>(`/purchase-orders/${id}/`), enabled: !!id && id !== 'new' })
  const cmd = useCommand([['purchase-orders'], ['stock-balances']])
  const [receive, setReceive] = useState(false)
  const [cancel, setCancel] = useState(false)
  const [reason, setReason] = useState('')
  const po = q.data
  const act = (a: string, body?: Record<string, unknown>) => cmd.mutate({ path: `/purchase-orders/${id}/${a}/`, body })
  return (
    <Drawer opened={!!id} onClose={onClose} position="right" size="xl"
      title={id === 'new' ? <Text fw={700} size="lg" component="span">Новый заказ поставщику</Text> : po && <Group gap="sm"><Text fw={700} size="lg" component="span">Закупка №{po.number}</Text><StatusPill map={PO_STATUS} status={po.status} label={po.status_label} /></Group>}>
      {id === 'new' && <PoEditor onDone={onClose} />}
      {id !== 'new' && !po && <Loader />}
      {po && (
        <Stack>
          {can('procurement.edit') && (
            <Group gap="xs">
              {po.status === 'draft' && <Button onClick={() => act('approve')}>Согласовать</Button>}
              {po.status === 'approved' && <Button onClick={() => act('mark-ordered')}>Отправлен поставщику</Button>}
              {['approved', 'ordered', 'partially_received'].includes(po.status) && <Button color="green" onClick={() => setReceive(true)}>Принять на склад</Button>}
              {po.status === 'partially_received' && <Button variant="light" onClick={() => act('close')}>Закрыть (остаток не придёт)</Button>}
              {!['received', 'closed', 'cancelled'].includes(po.status) && <Button variant="subtle" color="red" onClick={() => setCancel(true)}>Отменить</Button>}
            </Group>
          )}
          {po.is_overdue && <Alert color="red">Поставка просрочена (ожидалась {fmtDate(po.expected_date)}). В прогнозе запаса она не учитывается.</Alert>}
          {po.cancel_reason && <Alert color="red" title="Отменён">{po.cancel_reason}</Alert>}
          <Stack gap={4}>
            <KeyValue label="Поставщик">{po.supplier_name}</KeyValue>
            <KeyValue label="Дата заказа">{fmtDate(po.order_date)}</KeyValue>
            <KeyValue label="Ожидаемый приход">{fmtDate(po.expected_date)}</KeyValue>
            <KeyValue label="Плановая оплата">{fmtDate(po.payment_date)}</KeyValue>
            <KeyValue label="Сумма">{money(po.total)}</KeyValue>
          </Stack>
          {po.status === 'draft' ? <PoEditor key={po.version} po={po} onDone={() => q.refetch()} /> : (
            <Table>
              <Table.Thead><Table.Tr><Table.Th>Материал</Table.Th><Table.Th>Заказано</Table.Th><Table.Th>Принято</Table.Th><Table.Th>Цена</Table.Th></Table.Tr></Table.Thead>
              <Table.Tbody>
                {po.items.map((i) => (
                  <Table.Tr key={i.id}><Table.Td>{i.material_name}</Table.Td><Table.Td>{qty(i.quantity, i.unit)}</Table.Td>
                    <Table.Td>{qty(i.received_quantity)}</Table.Td><Table.Td>{money(i.price)}</Table.Td></Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          )}
          {receive && <ReceiveModal po={po} onClose={() => setReceive(false)} />}
          <Modal opened={cancel} onClose={() => setCancel(false)} title="Отмена закупки">
            <Stack>
              <Text size="sm">Уже принятые материалы останутся на складе, ожидаемый приход уберётся из прогноза.</Text>
              <Textarea label="Причина" value={reason} onChange={(e) => setReason(e.currentTarget.value)} />
              <Button color="red" disabled={!reason.trim()} onClick={() => { act('cancel', { reason }); setCancel(false) }}>Отменить закупку</Button>
            </Stack>
          </Modal>
        </Stack>
      )}
    </Drawer>
  )
}

function Orders({ open }: { open: (id: string) => void }) {
  const q = useQuery({ queryKey: ['purchase-orders'], queryFn: () => api<Paginated<PurchaseOrder>>('/purchase-orders/', { params: { page_size: 200 } }) })
  return (
    <Stack>
      <Button w="fit-content" leftSection={<IconPlus size={16} />} onClick={() => open('new')}>Заказ поставщику</Button>
      <Table highlightOnHover>
        <Table.Thead><Table.Tr><Table.Th>№</Table.Th><Table.Th>Поставщик</Table.Th><Table.Th>Статус</Table.Th><Table.Th>Ожидается</Table.Th><Table.Th>Сумма</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {q.data?.results.map((po) => (
            <Table.Tr key={po.id} style={{ cursor: 'pointer' }} onClick={() => open(po.id)}>
              <Table.Td fw={600}>{po.number}</Table.Td><Table.Td>{po.supplier_name}</Table.Td>
              <Table.Td><StatusPill map={PO_STATUS} status={po.status} label={po.status_label} /></Table.Td>
              <Table.Td c={po.is_overdue ? 'red' : undefined}>{fmtDate(po.expected_date)}</Table.Td><Table.Td>{money(po.total)}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Stack>
  )
}

function Suppliers() {
  const qc = useQueryClient()
  const q = useSuppliers()
  const [edit, setEdit] = useState<Partial<Supplier> | null>(null)
  const save = async () => {
    try {
      await api(edit!.id ? `/suppliers/${edit!.id}/` : '/suppliers/', { method: edit!.id ? 'PATCH' : 'POST', body: edit })
      qc.invalidateQueries({ queryKey: ['suppliers'] })
      setEdit(null)
    } catch (e) { showError(e) }
  }
  const field = (k: keyof Supplier, label: string) => (
    <TextInput label={label} value={String(edit?.[k] ?? '')} onChange={(e) => setEdit({ ...edit, [k]: e.currentTarget.value })} />
  )
  return (
    <Stack>
      <Button w="fit-content" leftSection={<IconPlus size={16} />} onClick={() => setEdit({ lead_time_days: 7 })}>Поставщик</Button>
      <Table highlightOnHover>
        <Table.Thead><Table.Tr><Table.Th>Поставщик</Table.Th><Table.Th>Контакт</Table.Th><Table.Th>Телефон</Table.Th><Table.Th>Срок поставки</Table.Th><Table.Th>Условия</Table.Th></Table.Tr></Table.Thead>
        <Table.Tbody>
          {q.data?.results.map((s) => (
            <Table.Tr key={s.id} style={{ cursor: 'pointer' }} onClick={() => setEdit(s)}>
              <Table.Td fw={600}>{s.name}</Table.Td><Table.Td>{s.contact_person}</Table.Td><Table.Td>{s.phone}</Table.Td>
              <Table.Td>{s.lead_time_days} дн.</Table.Td><Table.Td>{s.terms}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
      <Modal opened={!!edit} onClose={() => setEdit(null)} title={edit?.id ? edit.name : 'Новый поставщик'}>
        <Stack>
          {field('name', 'Название')}{field('inn', 'ИНН')}{field('contact_person', 'Контактное лицо')}{field('phone', 'Телефон')}{field('email', 'E-mail')}
          <NumberInput label="Срок поставки, дней" value={edit?.lead_time_days ?? 7} onChange={(x) => setEdit({ ...edit, lead_time_days: Number(x) })} />
          {field('terms', 'Условия оплаты')}
          <Button onClick={save} disabled={!edit?.name}>Сохранить</Button>
        </Stack>
      </Modal>
    </Stack>
  )
}

export function ProcurementPage() {
  const [tab, setTab] = useState<string | null>('needs')
  const [po, setPo] = useState<string | null>(null)
  return (
    <Stack>
      <Title order={2}>Закупки</Title>
      <Tabs value={tab} onChange={setTab}>
        <Tabs.List>
          <Tabs.Tab value="needs">Потребность</Tabs.Tab><Tabs.Tab value="orders">Заказы поставщикам</Tabs.Tab><Tabs.Tab value="suppliers">Поставщики</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="needs" pt="md"><Needs onCreated={() => setTab('orders')} /></Tabs.Panel>
        <Tabs.Panel value="orders" pt="md"><Orders open={setPo} /></Tabs.Panel>
        <Tabs.Panel value="suppliers" pt="md"><Suppliers /></Tabs.Panel>
      </Tabs>
      <PoDrawer id={po} onClose={() => setPo(null)} />
    </Stack>
  )
}
