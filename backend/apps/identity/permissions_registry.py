"""Реестр разрешений и роли по умолчанию (раздел 03 ТЗ). Роли редактируются в админке."""

PERMISSIONS: dict[str, str] = {
    "strategy.view": "Видеть стратегию, цели и KPI",
    "strategy.edit": "Изменять цели и версии плана",
    "tasks.view_all": "Видеть задачи всех отделов",
    "tasks.edit_all": "Изменять любые операционные задачи",
    "sales.view": "Видеть клиентов, сделки и заказы",
    "sales.edit": "Изменять клиентов, сделки и заказы",
    "production.view": "Видеть производственные задания",
    "production.edit": "Начинать и завершать производственные задания",
    "production.override": "Старт задания без сырья (с причиной)",
    "sales.approve_exceptions": "Подтверждать нестандартные габариты",
    "procurement.view": "Видеть закупки и поставщиков",
    "procurement.edit": "Изменять закупки",
    "procurement.prices": "Видеть закупочные цены",
    "inventory.view": "Видеть склад",
    "inventory.edit": "Проводить складские движения",
    "finance.view": "Видеть финансы",
    "finance.edit": "Проводить платежи",
    "finance.balances": "Видеть остатки на счетах и чистую прибыль",
    "audit.view": "Видеть журнал аудита",
    "admin.users": "Приглашать сотрудников и назначать роли",
    "admin.settings": "Настройки компании",
}

ALL = "*"

DEFAULT_ROLES: dict[str, dict] = {
    "owner": {"name": "Собственник", "permissions": [ALL]},
    "sales": {"name": "Продажи", "permissions": ["sales.view", "sales.edit", "production.view", "tasks.view_all"]},
    "production": {
        "name": "Производство",
        "permissions": ["production.view", "production.edit", "sales.view", "inventory.view", "tasks.view_all"],
    },
    "procurement": {
        "name": "Закупки",
        "permissions": [
            "procurement.view",
            "procurement.edit",
            "procurement.prices",
            "inventory.view",
            "tasks.view_all",
        ],
    },
    "warehouse": {
        "name": "Склад",
        "permissions": ["inventory.view", "inventory.edit", "production.view", "tasks.view_all"],
    },
    "finance": {"name": "Финансы", "permissions": ["finance.view", "finance.edit", "finance.balances", "sales.view"]},
}
