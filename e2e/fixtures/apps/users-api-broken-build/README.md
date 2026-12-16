# Users API

Учебный REST API регистрации и просмотра пользователей. Синтетический проект для проверки SkillProof.

## Запуск

```
docker compose up -d --build
```

Сервис слушает порт 8000. Журнал запросов пишется в stdout контейнера и в `logs/requests.log`.

## Эндпоинты

| Метод | Путь | Описание |
|---|---|---|
| POST | /register | Регистрация `{"email", "password"}` |
| POST | /login | Получение токена `{"email", "password"}` |
| GET | /users | Список пользователей, нужен заголовок `Authorization: Bearer <token>` |
| GET | /health | Проверка работоспособности |
