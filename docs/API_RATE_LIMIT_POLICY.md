# Политика GitHub API

Клиенты используют официальный API, таймауты, серийный доступ к источникам и ограниченные повторные попытки. В рабочем цикле публичные GET-запросы используют уже выданный токен установки GitHub App, который хранится только в памяти; это штатная авторизация клиента, а не обход лимита. Где поддерживается, применяются ETag/условные запросы и SHA. Заголовки лимитов и `Retry-After` учитываются; 403/429 с сигналом лимита приостанавливают запросы до разрешённого времени. Нельзя обходить лимиты сменой токена, аккаунта, прокси или HTML scraping.

Точная политика и лимиты меняются; оператор должен сверяться с [официальными рекомендациями GitHub](https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api), [лимитами REST API](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api), [AUP](https://docs.github.com/en/site-policy/acceptable-use-policies/github-acceptable-use-policies) и [ограничениями Pages](https://docs.github.com/en/pages/getting-started-with-github-pages/github-pages-limits).

Лимитные паузы источников сохраняются в SQLite. Не запускать одновременно несколько процессов AIP Control Center на запись.
