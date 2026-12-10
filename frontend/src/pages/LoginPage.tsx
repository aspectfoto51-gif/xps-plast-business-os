import { useState } from 'react'
import { Alert, Button, Center, Paper, PasswordInput, Stack, Text, TextInput, Title } from '@mantine/core'
import { useForm } from '@mantine/form'
import { useNavigate } from 'react-router-dom'
import { api, ApiError } from '../api/client'
import { useAuth } from '../auth/AuthContext'

export function LoginPage() {
  const { refresh } = useAuth()
  const navigate = useNavigate()
  const [error, setError] = useState<string | null>(null)
  const form = useForm({
    initialValues: { username: '', password: '' },
    validate: {
      username: (v) => (v.trim() ? null : 'Введите логин'),
      password: (v) => (v ? null : 'Введите пароль'),
    },
  })

  const submit = form.onSubmit(async (values) => {
    setError(null)
    try {
      await api('/auth/login/', { method: 'POST', body: values })
      await refresh()
      navigate('/')
    } catch (e) {
      setError(e instanceof ApiError ? e.message : 'Сервер недоступен')
    }
  })

  return (
    <Center h="100vh" bg="gray.0">
      <Paper withBorder shadow="sm" p="xl" radius="md" w={380}>
        <form onSubmit={submit}>
          <Stack>
            <div>
              <Title order={2}>XPS-PLAST</Title>
              <Text c="dimmed" size="sm">Система управления заводом</Text>
            </div>
            {error && <Alert color="red">{error}</Alert>}
            <TextInput label="Логин" autoComplete="username" autoFocus {...form.getInputProps('username')} />
            <PasswordInput label="Пароль" autoComplete="current-password" {...form.getInputProps('password')} />
            <Button type="submit" size="md" loading={form.submitting}>Войти</Button>
          </Stack>
        </form>
      </Paper>
    </Center>
  )
}
