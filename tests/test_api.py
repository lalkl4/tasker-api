"""Тесты API: дискавери, учётные записи, изоляция данных, синхронизация."""

from tests.conftest import auth, register

# ---------- дискавери ----------


def test_discovery_describes_server(client):
    body = client.get("/.well-known/tasker").json()
    assert body["product"] == "tasker"
    assert "v1" in body["api_versions"]
    # Клиент включает функции по этому списку, поэтому он часть контракта
    assert {"auth.password", "projects", "tasks", "sync.updated_at"} <= set(body["capabilities"])


def test_health_probes(client):
    assert client.get("/healthz").json()["status"] == "ok"
    assert client.get("/readyz").json()["status"] == "ready"


def test_unversioned_api_is_gone(client):
    res = client.get("/api/tasks")
    assert res.status_code == 410
    assert res.json()["moved_to"] == "/api/v1/tasks"


# ---------- учётные записи ----------


def test_register_returns_token_and_user(client):
    res = client.post(
        "/api/v1/auth/register",
        json={"email": "anna@example.com", "password": "parol-dlinnyi-1", "display_name": "Аня"},
    )
    assert res.status_code == 201
    body = res.json()
    assert body["token_type"] == "bearer"
    assert body["user"]["display_name"] == "Аня"


def test_email_is_case_insensitive(client):
    register(client, "anna@example.com")
    res = client.post(
        "/api/v1/auth/register",
        json={"email": "ANNA@example.com", "password": "parol-dlinnyi-1"},
    )
    assert res.status_code == 409


def test_short_password_rejected(client):
    res = client.post(
        "/api/v1/auth/register", json={"email": "a@example.com", "password": "korotk"}
    )
    assert res.status_code == 422


def test_login_wrong_password(client):
    register(client, "anna@example.com")
    res = client.post(
        "/api/v1/auth/login", json={"email": "anna@example.com", "password": "ne-tot"}
    )
    assert res.status_code == 401


def test_unknown_email_and_wrong_password_are_indistinguishable(client):
    """Иначе перебором можно выяснить, кто зарегистрирован на сервере."""
    register(client, "anna@example.com")
    missing = client.post(
        "/api/v1/auth/login", json={"email": "net@example.com", "password": "parol-dlinnyi-1"}
    )
    wrong = client.post(
        "/api/v1/auth/login", json={"email": "anna@example.com", "password": "ne-tot"}
    )
    assert missing.status_code == wrong.status_code == 401
    assert missing.json() == wrong.json()


def test_me_requires_valid_token(client):
    token = register(client, "anna@example.com")
    assert client.get("/api/v1/auth/me", headers=auth(token)).status_code == 200
    assert client.get("/api/v1/auth/me").status_code == 401
    assert client.get("/api/v1/auth/me", headers=auth("musor")).status_code == 401


# ---------- проекты и задачи ----------


def test_project_and_task_lifecycle(client):
    token = register(client, "anna@example.com")
    project = client.post("/api/v1/projects", json={"name": "Работа"}, headers=auth(token)).json()

    task = client.post(
        "/api/v1/tasks",
        json={"project_id": project["id"], "title": "Задача", "priority": 3},
        headers=auth(token),
    ).json()
    assert task["status"] == "todo" and task["done_at"] is None

    done = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"status": "done"}, headers=auth(token)
    ).json()
    assert done["done_at"] is not None
    assert done["updated_at"] >= task["updated_at"]

    # Возврат из done должен обнулять отметку о завершении
    back = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"status": "todo"}, headers=auth(token)
    ).json()
    assert back["done_at"] is None

    assert client.delete(f"/api/v1/tasks/{task['id']}", headers=auth(token)).status_code == 204


def test_duplicate_project_name_rejected_per_user(client):
    a = register(client, "anna@example.com")
    b = register(client, "boris@example.com")
    assert (
        client.post("/api/v1/projects", json={"name": "Работа"}, headers=auth(a)).status_code == 201
    )
    assert (
        client.post("/api/v1/projects", json={"name": "Работа"}, headers=auth(a)).status_code == 409
    )
    # Но у другого пользователя проект с тем же именем создаваться должен
    assert (
        client.post("/api/v1/projects", json={"name": "Работа"}, headers=auth(b)).status_code == 201
    )


def test_deleting_project_removes_its_tasks(client):
    token = register(client, "anna@example.com")
    project = client.post("/api/v1/projects", json={"name": "Работа"}, headers=auth(token)).json()
    client.post(
        "/api/v1/tasks",
        json={"project_id": project["id"], "title": "Задача"},
        headers=auth(token),
    )
    client.delete(f"/api/v1/projects/{project['id']}", headers=auth(token))
    assert client.get("/api/v1/tasks", headers=auth(token)).json() == []


# ---------- изоляция ----------


def test_users_cannot_see_or_touch_each_others_data(client):
    a = register(client, "anna@example.com")
    b = register(client, "boris@example.com")
    project = client.post("/api/v1/projects", json={"name": "Работа"}, headers=auth(a)).json()
    task = client.post(
        "/api/v1/tasks", json={"project_id": project["id"], "title": "Задача"}, headers=auth(a)
    ).json()

    assert client.get("/api/v1/projects", headers=auth(b)).json() == []
    assert client.get("/api/v1/tasks", headers=auth(b)).json() == []

    # Именно 404, а не 403: по коду ответа не должно быть видно, что объект есть
    assert (
        client.patch(
            f"/api/v1/tasks/{task['id']}", json={"title": "x"}, headers=auth(b)
        ).status_code
        == 404
    )
    assert client.delete(f"/api/v1/tasks/{task['id']}", headers=auth(b)).status_code == 404
    assert client.delete(f"/api/v1/projects/{project['id']}", headers=auth(b)).status_code == 404
    assert (
        client.post(
            "/api/v1/tasks", json={"project_id": project["id"], "title": "чужой"}, headers=auth(b)
        ).status_code
        == 404
    )


def test_cannot_move_task_into_someone_elses_project(client):
    a = register(client, "anna@example.com")
    b = register(client, "boris@example.com")
    pa = client.post("/api/v1/projects", json={"name": "Аня"}, headers=auth(a)).json()
    pb = client.post("/api/v1/projects", json={"name": "Борис"}, headers=auth(b)).json()
    task = client.post(
        "/api/v1/tasks", json={"project_id": pb["id"], "title": "Задача"}, headers=auth(b)
    ).json()

    res = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"project_id": pa["id"]}, headers=auth(b)
    )
    assert res.status_code == 404


# ---------- фильтры и синхронизация ----------


def test_filters(client):
    token = register(client, "anna@example.com")
    project = client.post("/api/v1/projects", json={"name": "Работа"}, headers=auth(token)).json()
    for title, status in [("альфа", "todo"), ("бета", "doing")]:
        client.post(
            "/api/v1/tasks",
            json={"project_id": project["id"], "title": title, "status": status},
            headers=auth(token),
        )

    assert len(client.get("/api/v1/tasks?status=doing", headers=auth(token)).json()) == 1
    assert len(client.get("/api/v1/tasks?q=альф", headers=auth(token)).json()) == 1
    assert (
        len(client.get(f"/api/v1/tasks?project_id={project['id']}", headers=auth(token)).json())
        == 2
    )


def test_since_returns_only_changed_tasks(client):
    token = register(client, "anna@example.com")
    project = client.post("/api/v1/projects", json={"name": "Работа"}, headers=auth(token)).json()
    task = client.post(
        "/api/v1/tasks", json={"project_id": project["id"], "title": "Задача"}, headers=auth(token)
    ).json()

    # Всё, что изменилось после «сейчас», — пусто; после эпохи — вся задача
    assert client.get("/api/v1/tasks?since=2999-01-01T00:00:00Z", headers=auth(token)).json() == []
    fetched = client.get("/api/v1/tasks?since=2000-01-01T00:00:00Z", headers=auth(token)).json()
    assert [t["id"] for t in fetched] == [task["id"]]


def test_stats_counts_only_own_tasks(client):
    a = register(client, "anna@example.com")
    b = register(client, "boris@example.com")
    project = client.post("/api/v1/projects", json={"name": "Работа"}, headers=auth(a)).json()
    client.post(
        "/api/v1/tasks", json={"project_id": project["id"], "title": "Задача"}, headers=auth(a)
    )

    assert client.get("/api/v1/stats", headers=auth(a)).json()["total"] == 1
    assert client.get("/api/v1/stats", headers=auth(b)).json()["total"] == 0


# ---------- метрики ----------


def test_metrics_endpoint_speaks_prometheus(client):
    res = client.get("/metrics")
    assert res.status_code == 200
    body = res.text
    # Формат Prometheus: строки HELP и TYPE перед каждой метрикой
    assert "# HELP" in body and "# TYPE" in body
    assert "http_requests_total" in body


def test_metrics_count_requests(client):
    """Метрика обязана расти от реальных запросов, иначе она бесполезна."""
    token = register(client, "anna@example.com")
    for _ in range(3):
        client.get("/api/v1/projects", headers=auth(token))

    body = client.get("/metrics").text
    lines = [
        line
        for line in body.splitlines()
        if line.startswith("http_requests_total") and "/api/v1/projects" in line
    ]
    assert lines, "запросы к /api/v1/projects не попали в метрики"


def test_probes_excluded_from_metrics(client):
    """Пробы дёргает инфраструктура каждые несколько секунд — в метриках это шум."""
    client.get("/healthz")
    client.get("/readyz")
    body = client.get("/metrics").text
    assert "/healthz" not in body
    assert "/readyz" not in body
