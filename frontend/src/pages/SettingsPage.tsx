import { useState } from 'react'
import {
  ActionIcon, Alert, Anchor, Badge, Box, Button, Card, CopyButton, Group, List, Menu, Modal, MultiSelect, Select, Stack,
  Table, Tabs, Text, TextInput, Title,
} from '@mantine/core'
import { useForm } from '@mantine/form'
import { notifications } from '@mantine/notifications'
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { IconDots, IconUserPlus } from '@tabler/icons-react'
import { useSearchParams } from 'react-router-dom'
import { api, ApiError, type Paginated } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { NotifySettingsCard, OrgRulesCard } from '../features/SettingsExtra'
import { DataImportPanel } from '../features/DataImport'
import { canEditAnyDict, DictionariesPanel } from '../features/Dictionaries'
import { useUsers } from '../components/useUsers'
import { fmtDateTime } from '../lib/format'

interface Staff {
  id: string; username: string; display_name: string; email: string; position: string; department_name: string | null
  roles: string[]; is_active: boolean; mfa_enabled: boolean; last_login: string | null
}

function LinkResult({ link, title, onClose }: { link: string | null; title: string; onClose: () => void }) {
  return (
    <Modal opened={!!link} onClose={onClose} title={title} size="lg">
      <Stack>
        <Text size="sm">Отправьте ссылку сотруднику в мессенджере или по почте. Ссылка одноразовая.</Text>
        <TextInput value={link ?? ''} readOnly />
        <Group justify="flex-end">
          <CopyButton value={link ?? ''}>{({ copied, copy }) => <Button onClick={copy} color={copied ? 'green' : undefined}>{copied ? 'Скопировано' : 'Скопировать ссылку'}</Button>}</CopyButton>
        </Group>
      </Stack>
    </Modal>
  )
}

function InviteModal({ opened, onClose, onLink }: { opened: boolean; onClose: () => void; onLink: (l: string) => void }) {
  const roles = useQuery({ queryKey: ['staff', 'roles'], queryFn: () => api<{ code: string; name: string }[]>('/staff/roles/') })
  const depts = useQuery({ queryKey: ['departments'], queryFn: () => api<{ id: string; name: string }[]>('/departments/') })
  const qc = useQueryClient()
  const form = useForm({
    initialValues: { first_name: '', last_name: '', email: '', position: '', department: null as string | null, roles: [] as string[] },
    validate: { first_name: (v) => (v.trim() ? null : 'Введите имя'), roles: (v) => (v.length ? null : 'Выберите хотя бы одну роль') },
  })
  const submit = form.onSubmit(async (v) => {
    try {
      const r = await api<{ link: string }>('/staff/invite/', { method: 'POST', body: v })
      qc.invalidateQueries({ queryKey: ['staff'] })
      form.reset()
      onClose()
      onLink(r.link)
    } catch (e) {
      if (e instanceof ApiError) form.setErrors(Object.fromEntries(Object.entries(e.fieldErrors).map(([k, m]) => [k, m.join(' ')])))
    }
  })
  return (
    <Modal opened={opened} onClose={onClose} title="Пригласить сотрудника" size="lg">
      <form onSubmit={submit}>
        <Stack>
          <Group grow>
            <TextInput label="Имя" {...form.getInputProps('first_name')} />
            <TextInput label="Фамилия" {...form.getInputProps('last_name')} />
          </Group>
          <Group grow>
            <TextInput label="Должность" {...form.getInputProps('position')} />
            <Select label="Отдел" clearable data={(depts.data ?? []).map((d) => ({ value: d.id, label: d.name }))} {...form.getInputProps('department')} />
          </Group>
          <MultiSelect label="Роли" description="Роли можно совмещать" data={(roles.data ?? []).map((r) => ({ value: r.code, label: r.name }))} {...form.getInputProps('roles')} />
          <TextInput label="Email (необязательно)" description="Если указать, приглашение уйдёт письмом" {...form.getInputProps('email')} />
          <Group justify="flex-end">
            <Button variant="default" onClick={onClose}>Отмена</Button>
            <Button type="submit" loading={form.submitting}>Создать приглашение</Button>
          </Group>
        </Stack>
      </form>
    </Modal>
  )
}

function DeactivateModal({ user, onClose }: { user: Staff | null; onClose: () => void }) {
  const users = useUsers()
  const qc = useQueryClient()
  const [heir, setHeir] = useState<string | null>(null)
  const work = useQuery({
    queryKey: ['staff', user?.id, 'work'],
    queryFn: () => api<{ tasks: { number: number; title: string }[]; orders?: { number: string }[] }>(`/staff/${user!.id}/active-work/`),
    enabled: !!user,
  })
  const run = useMutation({
    mutationFn: () => api(`/staff/${user!.id}/deactivate/`, { method: 'POST', body: { reassign_to: heir } }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['staff'] })
      qc.invalidateQueries({ queryKey: ['users'] })
      notifications.show({ color: 'green', message: 'Сотрудник деактивирован, сессии завершены' })
      setHeir(null)
      onClose()
    },
    onError: (e) => notifications.show({ color: 'red', message: e.message }),
  })
  const tasks = work.data?.tasks ?? []
  const orders = work.data?.orders ?? []
  const hasWork = tasks.length + orders.length > 0
  return (
    <Modal opened={!!user} onClose={onClose} title={`Деактивировать: ${user?.display_name}`} size="lg">
      <Stack>
        {hasWork ? (
          <Alert color="yellow" title={`Активные дела: задач ${tasks.length}, заказов ${orders.length}`}>
            <List size="sm">{tasks.slice(0, 10).map((t) => <List.Item key={t.number}>#{t.number} {t.title}</List.Item>)}</List>
          </Alert>
        ) : <Text size="sm">Активных задач и заказов нет.</Text>}
        {hasWork && <Select label="Кому передать" data={(users.data ?? []).filter((u) => u.value !== user?.id)} value={heir} onChange={setHeir} searchable />}
        <Text size="sm" c="dimmed">Сотрудник не сможет войти, его сессии завершатся. Авторство прошлых действий сохранится.</Text>
        <Group justify="flex-end">
          <Button variant="default" onClick={onClose}>Отмена</Button>
          <Button color="red" disabled={hasWork && !heir} loading={run.isPending} onClick={() => run.mutate()}>Деактивировать</Button>
        </Group>
      </Stack>
    </Modal>
  )
}

export function SettingsPage() {
  const { me, can } = useAuth()
  const qc = useQueryClient()
  const [inviteOpen, setInviteOpen] = useState(false)
  const [link, setLink] = useState<{ link: string; title: string } | null>(null)
  const [deactivating, setDeactivating] = useState<Staff | null>(null)
  const [params, setParams] = useSearchParams()
  const tab = params.get('tab') || (can('admin.users') ? 'staff' : 'profile')
  const staff = useQuery({ queryKey: ['staff'], queryFn: () => api<Paginated<Staff>>('/staff/', { params: { page_size: 500 } }), enabled: can('admin.users') })
  const roles = useQuery({ queryKey: ['staff', 'roles'], queryFn: () => api<{ code: string; name: string }[]>('/staff/roles/'), enabled: can('admin.users') })
  const roleName = (c: string) => roles.data?.find((r) => r.code === c)?.name ?? c

  const post = async (path: string, title?: string) => {
    try {
      const r = await api<{ link?: string }>(path, { method: 'POST' })
      qc.invalidateQueries({ queryKey: ['staff'] })
      if (r.link && title) setLink({ link: r.link, title })
      else notifications.show({ color: 'green', message: 'Готово' })
    } catch (e) {
      notifications.show({ color: 'red', message: e instanceof Error ? e.message : 'Ошибка' })
    }
  }

  return (
    <Stack>
      <Title order={2}>Настройки</Title>
      <Tabs value={tab} onChange={(t) => t && setParams({ tab: t }, { replace: true })}>
        <Tabs.List>
          {can('admin.users') && <Tabs.Tab value="staff">Сотрудники</Tabs.Tab>}
          <Tabs.Tab value="profile">Мой профиль</Tabs.Tab>
          {canEditAnyDict(can) && <Tabs.Tab value="dicts">Справочники</Tabs.Tab>}
          {can('admin.settings') && <Tabs.Tab value="refs">Правила</Tabs.Tab>}
          {can('admin.settings') && <Tabs.Tab value="import">Перенос данных</Tabs.Tab>}
        </Tabs.List>
        <Tabs.Panel value="staff" pt="md">
          <Card withBorder padding={0}>
            <Group justify="space-between" p="sm">
              <Text fw={600}>Сотрудники · {staff.data?.count ?? 0}</Text>
              <Button leftSection={<IconUserPlus size={16} />} onClick={() => setInviteOpen(true)}>Пригласить</Button>
            </Group>
            <Table.ScrollContainer minWidth={800}>
              <Table verticalSpacing="sm">
                <Table.Thead><Table.Tr><Table.Th>Сотрудник</Table.Th><Table.Th>Роли</Table.Th><Table.Th>Отдел</Table.Th><Table.Th>Последний вход</Table.Th><Table.Th /></Table.Tr></Table.Thead>
                <Table.Tbody>
                  {staff.data?.results.map((u) => (
                    <Table.Tr key={u.id} opacity={u.is_active ? 1 : 0.5}>
                      <Table.Td>
                        <Text size="sm" fw={500}>{u.display_name}</Text>
                        <Text size="xs" c="dimmed">{u.username} · {u.position || 'должность не указана'}</Text>
                      </Table.Td>
                      <Table.Td><Group gap={4}>{u.roles.map((r) => <Badge key={r} variant="light" size="sm">{roleName(r)}</Badge>)}{!u.is_active && <Badge color="gray">неактивен</Badge>}</Group></Table.Td>
                      <Table.Td>{u.department_name || '—'}</Table.Td>
                      <Table.Td>{fmtDateTime(u.last_login)}</Table.Td>
                      <Table.Td>
                        {u.id !== me?.id && (
                          <Menu position="bottom-end">
                            <Menu.Target><ActionIcon variant="subtle" aria-label="Действия"><IconDots size={18} /></ActionIcon></Menu.Target>
                            <Menu.Dropdown>
                              <Menu.Item onClick={() => post(`/staff/${u.id}/reset-password-link/`, 'Ссылка для смены пароля')}>Ссылка для смены пароля</Menu.Item>
                              {u.mfa_enabled && <Menu.Item onClick={() => post(`/staff/${u.id}/reset-mfa/`)}>Сбросить двухфакторный вход</Menu.Item>}
                              {u.is_active
                                ? <Menu.Item color="red" onClick={() => setDeactivating(u)}>Деактивировать</Menu.Item>
                                : <Menu.Item onClick={() => post(`/staff/${u.id}/activate/`)}>Вернуть доступ</Menu.Item>}
                            </Menu.Dropdown>
                          </Menu>
                        )}
                      </Table.Td>
                    </Table.Tr>
                  ))}
                </Table.Tbody>
              </Table>
            </Table.ScrollContainer>
          </Card>
        </Tabs.Panel>
        <Tabs.Panel value="profile" pt="md">
          <Card withBorder>
            <Stack gap="xs">
              <Text><b>{me?.display_name}</b> ({me?.username})</Text>
              <Text size="sm">Роли: {me?.roles.map((r) => r.name).join(', ')}</Text>
              <Text size="sm">Двухфакторный вход: {me?.mfa_enabled ? 'включён' : 'выключен'}</Text>
            </Stack>
          </Card>
          <Box mt="md"><NotifySettingsCard /></Box>
        </Tabs.Panel>
        <Tabs.Panel value="dicts" pt="md">
          {canEditAnyDict(can) && <DictionariesPanel />}
        </Tabs.Panel>
        <Tabs.Panel value="refs" pt="md">
          <OrgRulesCard />
          <Card withBorder mt="md">
            <Text size="sm">Роли и их разрешения, отделы и производственный календарь настраиваются в административной панели. Типы панелей, материалы, поставщики, счета и участки — на вкладке «Справочники».</Text>
            <Anchor href="/admin/" mt="sm" display="block">Открыть административную панель</Anchor>
          </Card>
        </Tabs.Panel>
        <Tabs.Panel value="import" pt="md">
          {can('admin.settings') && <DataImportPanel />}
        </Tabs.Panel>
      </Tabs>
      <InviteModal opened={inviteOpen} onClose={() => setInviteOpen(false)} onLink={(l) => setLink({ link: l, title: 'Приглашение создано' })} />
      <LinkResult link={link?.link ?? null} title={link?.title ?? ''} onClose={() => setLink(null)} />
      <DeactivateModal user={deactivating} onClose={() => setDeactivating(null)} />
    </Stack>
  )
}
