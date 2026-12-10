import { useEffect, useState } from 'react'
import { Alert, Button, Center, Code, List, Loader, PinInput, Text } from '@mantine/core'
import { api, ApiError } from '../api/client'
import { useAuth } from '../auth/AuthContext'
import { AuthCard } from './LoginPage'

/** Обязательная настройка второго фактора для собственников. */
export function MfaSetupPage() {
  const { refresh, logout } = useAuth()
  const [data, setData] = useState<{ secret: string; qr_svg: string } | null>(null)
  const [code, setCode] = useState('')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api<{ secret: string; qr_svg: string }>('/auth/mfa/setup/', { method: 'POST' }).then(setData).catch((e) => setError(e.message))
  }, [])

  const enable = async (value: string) => {
    setError(null)
    try {
      await api('/auth/mfa/enable/', { method: 'POST', body: { code: value } })
      await refresh()
    } catch (e) {
      setCode('')
      setError(e instanceof ApiError ? e.message : 'Ошибка')
    }
  }

  return (
    <AuthCard title="Защита входа" subtitle="Для собственников вход подтверждается кодом с телефона">
      {!data ? <Loader /> : (
        <>
          <List type="ordered" size="sm" spacing={4}>
            <List.Item>Установите на телефон Яндекс Ключ, Google Authenticator или аналог.</List.Item>
            <List.Item>Отсканируйте QR-код в приложении.</List.Item>
            <List.Item>Введите 6 цифр, которые покажет приложение.</List.Item>
          </List>
          <Center><div style={{ width: 200 }} dangerouslySetInnerHTML={{ __html: data.qr_svg }} /></Center>
          <Text size="xs" c="dimmed" ta="center">Ключ для ручного ввода: <Code>{data.secret}</Code></Text>
          {error && <Alert color="red">{error}</Alert>}
          <Center><PinInput length={6} type="number" oneTimeCode size="lg" value={code} onChange={setCode} onComplete={enable} /></Center>
        </>
      )}
      <Button variant="subtle" color="gray" onClick={logout}>Выйти</Button>
    </AuthCard>
  )
}
