/** Настройки уведомлений и Telegram (профиль) и правила организации (администратор). */
import { useState } from 'react'
import { Alert, Anchor, Button, Card, Code, Group, Loader, NumberInput, PasswordInput, Select, Stack, Switch, Text, TextInput } from '@mantine/core'
import { notifications } from '@mantine/notifications'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { api } from '../api/client'
import { showError } from './common'

interface NotifySettings {
  morning_hour: number; evening: boolean; evening_hour: number; weekly: boolean; quiet_start: number; quiet_end: number
  telegram_finance_details: boolean; telegram_events: boolean; telegram_linked: boolean; telegram_configured: boolean
}

const HOURS = Array.from({ length: 24 }, (_, h) => ({ value: String(h), label: `${String(h).padStart(2, '0')}:00` }))

export function NotifySettingsCard() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['notify-settings'], queryFn: () => api<NotifySettings>('/auth/notify-settings/') })
  const [code, setCode] = useState<{ code: string; deep_link: string | null; bot: string; configured: boolean } | null>(null)
  const save = async (patch: Partial<NotifySettings>) => {
    try {
      const d = await api<NotifySettings>('/auth/notify-settings/', { method: 'PUT', body: patch })
      qc.setQueryData(['notify-settings'], d)
    } catch (e) { showError(e) }
  }
  const s = q.data
  if (!s) return <Loader />
  const hour = (label: string, key: keyof NotifySettings, disabled = false) => (
    <Select label={label} data={HOURS} value={String(s[key])} disabled={disabled} w={140} onChange={(v) => v && save({ [key]: Number(v) })} />
  )
  return (
    <Card withBorder>
      <Text fw={600} mb="xs">Уведомления</Text>
      <Stack gap="sm">
        <Group align="end">
          {hour('Утренний дайджест', 'morning_hour')}
          <Switch label="Вечерний отчёт" checked={s.evening} onChange={(e) => save({ evening: e.currentTarget.checked })} />
          {hour('Время вечернего', 'evening_hour', !s.evening)}
          <Switch label="Сводка по понедельникам" checked={s.weekly} onChange={(e) => save({ weekly: e.currentTarget.checked })} />
        </Group>
        <Group align="end">
          {hour('Тихие часы с', 'quiet_start')}
          {hour('до', 'quiet_end')}
          <Text size="xs" c="dimmed" maw={360}>В тихие часы обычные события не приходят в Telegram. Критичные риски приходят всегда и всегда видны в приложении.</Text>
        </Group>
        <Text fw={600} mt="sm">Telegram</Text>
        {!s.telegram_configured && <Alert color="gray">Бот Telegram ещё не подключён на сервере. Уведомления работают внутри приложения.</Alert>}
        {s.telegram_linked ? (
          <Group>
            <Text size="sm" c="green">Telegram привязан.</Text>
            <Button size="xs" variant="light" onClick={() => api('/auth/telegram/test/', { method: 'POST' }).then(() => notifications.show({ color: 'green', message: 'Тестовое сообщение отправлено' })).catch(showError)}>Проверить</Button>
            <Button size="xs" variant="subtle" color="red" onClick={() => api('/auth/telegram/', { method: 'DELETE' }).then(() => qc.invalidateQueries({ queryKey: ['notify-settings'] })).catch(showError)}>Отвязать</Button>
          </Group>
        ) : (
          <Group>
            <Button size="xs" disabled={!s.telegram_configured} onClick={() => api<typeof code>('/auth/telegram/', { method: 'POST' }).then(setCode).catch(showError)}>Привязать Telegram</Button>
            {code && <Text size="sm">Откройте {code.deep_link ? <Anchor href={code.deep_link} target="_blank">бота @{code.bot}</Anchor> : 'бота'} и отправьте <Code>/start {code.code}</Code>. Код действует 15 минут.</Text>}
          </Group>
        )}
        <Switch label="Присылать события в Telegram" checked={s.telegram_events} onChange={(e) => save({ telegram_events: e.currentTarget.checked })} />
        <Switch label="Показывать финансовые суммы в Telegram" description="По умолчанию скрыты: в сообщении только ссылка, которая требует входа"
          checked={s.telegram_finance_details} onChange={(e) => save({ telegram_finance_details: e.currentTarget.checked })} />
      </Stack>
    </Card>
  )
}

interface Rules { block_start_on_shortage: boolean; require_prepayment_to_submit: boolean; prepayment_min_pct: number; cash_buffer: number; load_warning_pct: number; kpi_lag_warning_pct: number }

export function OrgRulesCard() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['org-settings'], queryFn: () => api<Rules>('/org-settings/') })
  const [v, setV] = useState<Rules | null>(null)
  const r = v ?? q.data
  if (!r) return <Loader />
  const save = async () => {
    try {
      qc.setQueryData(['org-settings'], await api<Rules>('/org-settings/', { method: 'PUT', body: r }))
      setV(null)
      notifications.show({ color: 'green', message: 'Правила сохранены' })
    } catch (e) { showError(e) }
  }
  return (
    <Card withBorder>
      <Text fw={600} mb="xs">Правила компании</Text>
      <Stack gap="sm" maw={520}>
        <Switch label="Запрещать старт производства без сырья (кроме руководителя с причиной)" checked={r.block_start_on_shortage} onChange={(e) => setV({ ...r, block_start_on_shortage: e.currentTarget.checked })} />
        <Switch label="Передавать заказ в производство только после аванса" checked={r.require_prepayment_to_submit} onChange={(e) => setV({ ...r, require_prepayment_to_submit: e.currentTarget.checked })} />
        <NumberInput label="Минимальный аванс, %" value={r.prepayment_min_pct} min={0} max={100} disabled={!r.require_prepayment_to_submit} onChange={(x) => setV({ ...r, prepayment_min_pct: Number(x) })} />
        <NumberInput label="Денежный буфер, ₽ (порог раннего предупреждения)" value={r.cash_buffer} min={0} thousandSeparator=" " onChange={(x) => setV({ ...r, cash_buffer: Number(x) })} />
        <NumberInput label="Порог перегрузки цеха, %" value={r.load_warning_pct} min={50} max={200} onChange={(x) => setV({ ...r, load_warning_pct: Number(x) })} />
        <NumberInput label="Отставание KPI от плана для сигнала, п.п." value={r.kpi_lag_warning_pct} min={0} max={100} onChange={(x) => setV({ ...r, kpi_lag_warning_pct: Number(x) })} />
        <Button w="fit-content" disabled={!v} onClick={save}>Сохранить</Button>
      </Stack>
    </Card>
  )
}

interface Recovery { email: string; telegram_linked: boolean; channels: string[] }

/** Куда придёт ссылка «Забыл пароль». Почту можно сменить только с текущим паролем. */
export function RecoveryCard() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['recovery'], queryFn: () => api<Recovery>('/auth/recovery/') })
  const [email, setEmail] = useState<string | null>(null)
  const [password, setPassword] = useState('')
  const [busy, setBusy] = useState(false)
  const r = q.data
  if (!r) return <Loader />
  const value = email ?? r.email
  const save = async () => {
    setBusy(true)
    try {
      const d = await api<Recovery>('/auth/recovery/', { method: 'PUT', body: { email: value, password } })
      qc.setQueryData(['recovery'], d)
      setEmail(null)
      setPassword('')
      notifications.show({ color: 'green', message: 'Почта сохранена' })
    } catch (e) { showError(e) } finally { setBusy(false) }
  }
  const where = [r.channels.includes('email') && `почту ${r.email}`, r.channels.includes('telegram') && 'Telegram'].filter(Boolean).join(' и ')
  return (
    <Card withBorder>
      <Text fw={600} mb="xs">Восстановление пароля</Text>
      <Stack gap="sm">
        {where
          ? <Text size="sm">Если забудете пароль, нажмите «Забыли пароль?» на странице входа — ссылка придёт на {where}.</Text>
          : <Alert color="orange">Укажите почту или привяжите Telegram, иначе восстановить пароль самостоятельно не получится.</Alert>}
        <Group align="end">
          <TextInput label="Почта" type="email" value={value} onChange={(e) => setEmail(e.currentTarget.value)} w={260} />
          {email !== null && email !== r.email && (
            <>
              <PasswordInput label="Текущий пароль" value={password} onChange={(e) => setPassword(e.currentTarget.value)} w={200} autoComplete="current-password" />
              <Button onClick={save} loading={busy} disabled={!password}>Сохранить</Button>
            </>
          )}
        </Group>
      </Stack>
    </Card>
  )
}
