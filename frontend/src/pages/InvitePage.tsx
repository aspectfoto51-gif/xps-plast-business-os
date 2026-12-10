import { useEffect, useState } from 'react'
import { Alert, Button, Loader, PasswordInput, Stack, TextInput } from '@mantine/core'
import { useForm } from '@mantine/form'
import { useNavigate, useParams } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { AuthCard } from './LoginPage'

const setFieldErrors = (form: { setErrors: (e: Record<string, string>) => void }, e: unknown) => {
  if (e instanceof ApiError) form.setErrors(Object.fromEntries(Object.entries(e.fieldErrors).map(([k, m]) => [k, m.join(' ')])))
}

export function InvitePage() {
  const { token } = useParams()
  const { refresh } = useAuth()
  const navigate = useNavigate()
  const [info, setInfo] = useState<{ first_name: string; organization: string } | null>(null)
  const [error, setError] = useState<string | null>(null)
  const form = useForm({
    initialValues: { username: '', password: '', password2: '' },
    validate: {
      username: (v) => (v.trim().length >= 3 ? null : 'Минимум 3 символа'),
      password: (v) => (v.length >= 10 ? null : 'Минимум 10 символов'),
      password2: (v, all) => (v === all.password ? null : 'Пароли не совпадают'),
    },
  })
  useEffect(() => {
    api<{ first_name: string; organization: string }>(`/auth/invitations/${token}/`).then(setInfo).catch((e) => setError(e.message))
  }, [token])

  const submit = form.onSubmit(async (v) => {
    try {
      await api(`/auth/invitations/${token}/`, { method: 'POST', body: { username: v.username, password: v.password } })
      await refresh()
      navigate('/')
    } catch (e) {
      setFieldErrors(form, e)
      if (e instanceof ApiError && !Object.keys(e.fieldErrors).length) setError(e.message)
    }
  })

  return (
    <AuthCard title="Добро пожаловать" subtitle={info ? `${info.first_name}, вас пригласили в ${info.organization}` : undefined}>
      {error ? <Alert color="red">{error}</Alert> : !info ? <Loader /> : (
        <form onSubmit={submit}>
          <Stack>
            <TextInput label="Придумайте логин" autoComplete="username" {...form.getInputProps('username')} />
            <PasswordInput label="Пароль" description="Не короче 10 символов" autoComplete="new-password" {...form.getInputProps('password')} />
            <PasswordInput label="Пароль ещё раз" autoComplete="new-password" {...form.getInputProps('password2')} />
            <Button type="submit" size="md" loading={form.submitting}>Начать работу</Button>
          </Stack>
        </form>
      )}
    </AuthCard>
  )
}

export function ResetPasswordPage() {
  const { uid, token } = useParams()
  const navigate = useNavigate()
  const [done, setDone] = useState(false)
  const form = useForm({
    initialValues: { password: '', password2: '' },
    validate: {
      password: (v) => (v.length >= 10 ? null : 'Минимум 10 символов'),
      password2: (v, all) => (v === all.password ? null : 'Пароли не совпадают'),
    },
  })
  const submit = form.onSubmit(async (v) => {
    try {
      await api(`/auth/password-reset/${uid}/${token}/`, { method: 'POST', body: { password: v.password } })
      setDone(true)
    } catch (e) {
      setFieldErrors(form, e)
      if (e instanceof ApiError && !Object.keys(e.fieldErrors).length) form.setErrors({ password: e.message })
    }
  })
  return (
    <AuthCard title="Новый пароль">
      {done ? (
        <><Alert color="green">Пароль изменён.</Alert><Button onClick={() => navigate('/login')}>Войти</Button></>
      ) : (
        <form onSubmit={submit}>
          <Stack>
            <PasswordInput label="Новый пароль" autoComplete="new-password" {...form.getInputProps('password')} />
            <PasswordInput label="Ещё раз" autoComplete="new-password" {...form.getInputProps('password2')} />
            <Button type="submit" loading={form.submitting}>Сохранить</Button>
          </Stack>
        </form>
      )}
    </AuthCard>
  )
}
