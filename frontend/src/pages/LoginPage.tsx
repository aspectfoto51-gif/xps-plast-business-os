import { useState } from 'react'
import { Alert, Anchor, Button, Center, Paper, PasswordInput, PinInput, Stack, Text, TextInput, Title } from '@mantine/core'
import { useForm } from '@mantine/form'
import { Link, useNavigate } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import { useAuth } from '../auth/AuthContext'

export function AuthCard({ title, subtitle, children }: { title: string; subtitle?: string; children: React.ReactNode }) {
  return (
    <Center mih="100vh" bg="gray.0" p="md">
      <Paper withBorder shadow="sm" p="xl" radius="md" w={400} maw="100%">
        <Stack>
          <div>
            <Title order={2}>{title}</Title>
            {subtitle && <Text c="dimmed" size="sm">{subtitle}</Text>}
          </div>
          {children}
        </Stack>
      </Paper>
    </Center>
  )
}

export function LoginPage() {
  const { refresh } = useAuth()
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const [mfaToken, setMfaToken] = useState<string | null>(null)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const form = useForm({
    initialValues: { username: '', password: '' },
    validate: {
      username: (v) => (v.trim() ? null : 'Введите логин'),
      password: (v) => (v ? null : 'Введите пароль'),
    },
  })

  const done = async () => {
    await refresh()
    navigate('/')
  }

  const submit = form.onSubmit(async (values) => {
    setError(null)
    try {
      const r = await api<{ mfa_required?: boolean; mfa_token?: string }>('/auth/login/', { method: 'POST', body: values })
      if (r.mfa_required) setMfaToken(r.mfa_token!)
      else await done()
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Сервер недоступен')
    }
  })

  const verify = async (value: string) => {
    setBusy(true)
    setError(null)
    try {
      await api('/auth/mfa/verify/', { method: 'POST', body: { mfa_token: mfaToken, code: value } })
      await done()
    } catch (e) {
      setCode('')
      setError(e instanceof ApiError ? e.message : 'Ошибка')
      if (e instanceof ApiError && e.code === 'mfa_token_invalid') setMfaToken(null)
    } finally {
      setBusy(false)
    }
  }

  if (mfaToken) {
    return (
      <AuthCard title="Код подтверждения" subtitle="Откройте приложение-аутентификатор и введите 6 цифр">
        {error && <Alert color="red">{error}</Alert>}
        <Center><PinInput length={6} type="number" oneTimeCode autoFocus size="lg" value={code} onChange={setCode} onComplete={verify} disabled={busy} /></Center>
        <Text size="xs" c="dimmed" ta="center">Нет доступа к телефону с кодами? Попросите руководителя сбросить двухфакторный вход.</Text>
        <Button variant="subtle" onClick={() => setMfaToken(null)}>Назад</Button>
      </AuthCard>
    )
  }

  return (
    <AuthCard title="XPS-PLAST" subtitle="Система управления заводом">
      <form onSubmit={submit}>
        <Stack>
          {error && <Alert color="red">{error}</Alert>}
          <TextInput label="Логин" autoComplete="username" autoFocus {...form.getInputProps('username')} />
          <PasswordInput label="Пароль" autoComplete="current-password" {...form.getInputProps('password')} />
          <Button type="submit" size="md" loading={form.submitting}>Войти</Button>
          <Anchor component={Link} to="/forgot-password" size="sm" ta="center">Забыли пароль?</Anchor>
        </Stack>
      </form>
    </AuthCard>
  )
}

export function ForgotPasswordPage() {
  const [sent, setSent] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const form = useForm({
    initialValues: { login: '' },
    validate: { login: (v) => (v.trim() ? null : 'Введите логин или почту') },
  })
  const submit = form.onSubmit(async (values) => {
    setError(null)
    try {
      await api('/auth/password-reset/', { method: 'POST', body: { login: values.login.trim() } })
      setSent(true)
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Сервер недоступен')
    }
  })
  return (
    <AuthCard title="Забыли пароль?" subtitle="Пришлём одноразовую ссылку для смены пароля">
      {sent ? (
        <>
          <Alert color="green">
            Если такой сотрудник есть, ссылка уже отправлена на его почту и в Telegram (туда, что указано в профиле).
            Проверьте почту, включая «Спам», и чат с ботом. Ссылка действует сутки.
          </Alert>
          <Text size="sm" c="dimmed">Ничего не пришло за 5 минут? Значит, в профиле не указаны ни почта, ни Telegram — попросите руководителя выдать ссылку в «Настройки → Сотрудники».</Text>
          <Anchor component={Link} to="/login" size="sm" ta="center">Вернуться ко входу</Anchor>
        </>
      ) : (
        <form onSubmit={submit}>
          <Stack>
            {error && <Alert color="red">{error}</Alert>}
            <TextInput label="Логин или почта" autoComplete="username" autoFocus {...form.getInputProps('login')} />
            <Button type="submit" size="md" loading={form.submitting}>Отправить ссылку</Button>
            <Anchor component={Link} to="/login" size="sm" ta="center">Я вспомнил пароль</Anchor>
          </Stack>
        </form>
      )}
    </AuthCard>
  )
}
