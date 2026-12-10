# XPS-PLAST Business OS

Система управления заводом сэндвич-панелей: стратегия, задачи, продажи, производство, закупки, склад и управленческие финансы. Основано на ТЗ v1.0 от 10.12.2026.

## Что готово

| Модуль | Статус |
| --- | --- |
| Вход, роли и права (RBAC), аудит изменений | готово |
| Стратегия: цели, этапы, KPI, версии плана | готово |
| Задачи: быстрое создание, канбан, список, зависимости, проверка переноса | готово |
| Главная руководителя и сотрудника, центр уведомлений | готово |
| Календарь (месяц, неделя, день) и Гант с проверкой переноса | готово |
| Двухфакторный вход собственников, приглашения, сброс пароля, деактивация с передачей дел | готово |
| Продажи: клиенты с поиском дублей, воронка сделок, заказы с расчётом м² и НДС, передача в производство | готово |
| Производство: очередь, принятие в план, загрузка цеха по дням, старт с проверкой сырья, выпуск и брак | готово |
| Режим цеха для планшета | готово |
| Склад: остатки, резервы, движения, сторно; закупки: потребность, заказы поставщикам, частичный приход | готово |
| Финансы: счета, операции, перемещения, сторно, импорт выписок CSV/XLSX, платёжный календарь, бюджеты | готово |
| Отчёты: ДДС, управленческий P&L, план/факт, прогноз кассы 7–90 дней, сценарии «что если», план достижения цели | готово |
| Сигналы о рисках с формулой «как посчитано», уведомления и сводки в Telegram | готово |
| Недельная сводка и аналитика с выгрузкой CSV | готово |
| Перенос данных из Excel/1С: поставщики, материалы с остатками, клиенты, счета, долги | готово |
| Развёртывание в Yandex Cloud (Terraform), выкладка из GitHub с подтверждением, HTTPS | готово |
| Резервные копии: Managed PostgreSQL 30 дней + ежедневные зашифрованные копии в Object Storage, проверка восстановления | готово |

## Документация

- [Руководство пользователя](docs/user-guide.md) — по ролям: продажи, цех, склад, финансы, собственник
- [Развёртывание в Yandex Cloud](docs/deploy-yandex-cloud.md)
- [Резервные копии и восстановление](docs/backup-restore.md) — RPO ≤ 24 ч, RTO ≤ 8 ч
- [Перенос данных](docs/data-import.md)
- [Реестр ролей и прав](docs/roles.md)
- [Приёмка AC-01…AC-08](docs/acceptance.md)
- [OpenAPI](docs/openapi.yaml) (на стенде — http://localhost:8000/api/v1/docs/)

## Стек

- **Backend:** Python 3.12, Django 5.2, Django REST Framework, PostgreSQL 16, Celery + Redis.
- **Frontend:** React 19, TypeScript, Vite, Mantine, TanStack Query, dnd-kit, FullCalendar, SVAR Gantt (MIT).
- **Развёртывание:** Docker Compose на VM в Yandex Cloud, Managed PostgreSQL, Object Storage, Lockbox.

## Локальный запуск для разработки

Нужны Python 3.12+, Node 22, PostgreSQL 16 и Redis.

```bash
# база
createuser -s xps && createdb -O xps xps   # пароль по умолчанию: xps

# backend
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
export DJANGO_DEBUG=1
python manage.py migrate
python manage.py seed_demo        # демо-данные
python manage.py runserver 8000

# frontend (в другом терминале)
cd frontend
npm install
npm run dev                       # http://localhost:5173
```

Демо-логины: `evgeny`, `partner` (собственники), `sales` (продажи), `master` (мастер цеха), `finance` (финансист). Пароль: `demo-pass-2026`.

Документация API: http://localhost:8000/api/v1/docs/. Справочники и роли: http://localhost:8000/admin/ (логин `evgeny`).

## Запуск в Docker

```bash
cp .env.example .env              # заполните секреты
docker compose --profile local-db up -d --build
docker compose exec backend python manage.py seed_demo
```

Приложение откроется на http://localhost:8080. Production в Yandex Cloud — [docs/deploy-yandex-cloud.md](docs/deploy-yandex-cloud.md).

## Тесты

```bash
cd backend && pytest              # формулы, права, сценарии приёмки AC-01 и AC-02
cd frontend && npm run lint && npm run build
```

## Структура

```
backend/
  config/            настройки Django, Celery, маршруты API
  apps/core/         базовые модели, outbox, формат ошибок
  apps/identity/     пользователи, роли, разрешения
  apps/audit/        журнал аудита
  apps/strategy/     цели, KPI, версии плана, формулы прогресса
  apps/tasks/        задачи, зависимости, рабочий календарь
  apps/notifications/ центр уведомлений
  apps/dashboard/    данные главной
frontend/src/        интерфейс
infra/               конфигурация Yandex Cloud (в работе)
```
