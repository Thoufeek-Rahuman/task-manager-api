from datetime import datetime, timedelta

import pytest

pytestmark = pytest.mark.anyio

URL = "/api/v1/tasks"


@pytest.fixture
def client(auth_client):
    # Task routes need a token, so every test in this file uses the logged-in client.
    return auth_client


async def create_task(client, title="Task", completed=False):
    """Helper: create a task through the API and return its JSON."""
    response = await client.post(URL, json={"title": title, "completed": completed})
    assert response.status_code == 201
    return response.json()


# ---------- POST /tasks (create) ----------


async def test_create_task(client):
    response = await client.post(URL, json={"title": "Milk"})

    assert response.status_code == 201
    data = response.json()
    assert data["title"] == "Milk"
    assert data["completed"] is False
    assert isinstance(data["id"], int)


async def test_create_completed_task(client):
    response = await client.post(URL, json={"title": "Done already", "completed": True})

    assert response.status_code == 201
    assert response.json()["completed"] is True


async def test_create_ignores_client_id(client):
    response = await client.post(URL, json={"id": 12345, "title": "Sneaky"})

    assert response.status_code == 201
    assert response.json()["id"] != 12345


async def test_create_title_with_200_characters_is_allowed(client):
    response = await client.post(URL, json={"title": "x" * 200})

    assert response.status_code == 201


@pytest.mark.parametrize(
    "body",
    [
        {},  # title missing
        {"title": ""},  # empty title
        {"title": "x" * 201},  # title too long
        {"title": None},  # title is null
        {"title": "Ok", "completed": "maybe"},  # completed is not a bool
    ],
)
async def test_create_invalid_body_returns_422(client, body):
    response = await client.post(URL, json=body)

    assert response.status_code == 422


# ---------- GET /tasks (list) ----------


async def test_list_tasks_empty(client):
    response = await client.get(URL)

    assert response.status_code == 200
    assert response.json() == {"items": [], "total": 0, "limit": 5, "offset": 0}


async def test_list_tasks_ordered_by_id(client):
    first = await create_task(client, "First")
    second = await create_task(client, "Second")

    response = await client.get(URL)

    ids = [task["id"] for task in response.json()["items"]]
    assert ids == [first["id"], second["id"]]


async def test_list_tasks_filter_completed_true(client):
    await create_task(client, "Open", completed=False)
    done = await create_task(client, "Done", completed=True)

    response = await client.get(URL, params={"completed": True})

    data = response.json()
    assert data["items"] == [done]
    assert data["total"] == 1


async def test_list_tasks_filter_completed_false(client):
    open_task = await create_task(client, "Open", completed=False)
    await create_task(client, "Done", completed=True)

    response = await client.get(URL, params={"completed": False})

    data = response.json()
    assert data["items"] == [open_task]
    assert data["total"] == 1


async def test_list_tasks_default_limit_is_5(client):
    for i in range(7):
        await create_task(client, f"Task {i}")

    response = await client.get(URL)

    assert len(response.json()["items"]) == 5


async def test_list_tasks_custom_limit(client):
    for i in range(3):
        await create_task(client, f"Task {i}")

    response = await client.get(URL, params={"limit": 2})

    assert len(response.json()["items"]) == 2


@pytest.mark.parametrize("limit", [0, -1, 101, "abc"])
async def test_list_tasks_invalid_limit_returns_422(client, limit):
    response = await client.get(URL, params={"limit": limit})

    assert response.status_code == 422


# ---------- Pagination ----------


async def test_pagination_second_page(client):
    tasks = [await create_task(client, f"Task {i}") for i in range(7)]

    response = await client.get(URL, params={"limit": 5, "offset": 5})

    data = response.json()
    assert [t["id"] for t in data["items"]] == [tasks[5]["id"], tasks[6]["id"]]
    assert data["total"] == 7
    assert data["limit"] == 5
    assert data["offset"] == 5


async def test_pagination_pages_do_not_overlap(client):
    for i in range(7):
        await create_task(client, f"Task {i}")

    page1 = (await client.get(URL, params={"limit": 5, "offset": 0})).json()["items"]
    page2 = (await client.get(URL, params={"limit": 5, "offset": 5})).json()["items"]

    ids1 = {t["id"] for t in page1}
    ids2 = {t["id"] for t in page2}
    assert ids1.isdisjoint(ids2)
    assert len(ids1 | ids2) == 7


async def test_pagination_offset_past_the_end(client):
    for i in range(3):
        await create_task(client, f"Task {i}")

    response = await client.get(URL, params={"offset": 10})

    data = response.json()
    assert response.status_code == 200
    assert data["items"] == []
    assert data["total"] == 3


async def test_total_ignores_limit_and_offset(client):
    for i in range(7):
        await create_task(client, f"Task {i}")

    response = await client.get(URL, params={"limit": 2, "offset": 3})

    assert response.json()["total"] == 7


async def test_total_uses_completed_filter(client):
    for i in range(3):
        await create_task(client, f"Done {i}", completed=True)
    await create_task(client, "Open", completed=False)

    response = await client.get(URL, params={"completed": True, "limit": 1})

    data = response.json()
    assert len(data["items"]) == 1
    assert data["total"] == 3


@pytest.mark.parametrize("offset", [-1, "abc"])
async def test_invalid_offset_returns_422(client, offset):
    response = await client.get(URL, params={"offset": offset})

    assert response.status_code == 422


# ---------- GET /tasks/{id} (read one) ----------


async def test_get_existing_task(client):
    task = await create_task(client, "Bread")

    response = await client.get(f"{URL}/{task['id']}")

    assert response.status_code == 200
    assert response.json() == task


async def test_get_missing_task_returns_404(client):
    response = await client.get(f"{URL}/98898")

    assert response.status_code == 404
    assert response.json() == {
        "error": {"code": "not_found", "message": "Task not Found"}
    }


async def test_get_task_with_non_integer_id_returns_422(client):
    response = await client.get(f"{URL}/abc")

    assert response.status_code == 422


# ---------- PUT /tasks/{id} (update) ----------


async def test_update_task(client):
    task = await create_task(client, "Old title")

    response = await client.put(
        f"{URL}/{task['id']}", json={"title": "New title", "completed": True}
    )

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == task["id"]
    assert data["title"] == "New title"
    assert data["completed"] is True


async def test_update_task_is_saved(client):
    task = await create_task(client, "Old title")
    await client.put(f"{URL}/{task['id']}", json={"title": "New title", "completed": True})

    response = await client.get(f"{URL}/{task['id']}")

    assert response.json()["title"] == "New title"
    assert response.json()["completed"] is True


async def test_update_replaces_completed_with_default(client):
    task = await create_task(client, "Task", completed=True)

    response = await client.put(f"{URL}/{task['id']}", json={"title": "Only title"})

    assert response.json()["completed"] is False


async def test_update_missing_task_returns_404(client):
    response = await client.put(f"{URL}/98898", json={"title": "x"})

    assert response.status_code == 404


async def test_update_invalid_body_returns_422(client):
    task = await create_task(client, "Task")

    response = await client.put(f"{URL}/{task['id']}", json={"title": ""})

    assert response.status_code == 422


# ---------- PATCH /tasks/{id} (partial update) ----------


async def test_patch_only_title_keeps_completed(client):
    task = await create_task(client, "Old title", completed=True)

    response = await client.patch(f"{URL}/{task['id']}", json={"title": "New title"})

    assert response.status_code == 200
    data = response.json()
    assert data["id"] == task["id"]
    assert data["title"] == "New title"
    assert data["completed"] is True


async def test_patch_only_completed_keeps_title(client):
    task = await create_task(client, "Keep me", completed=False)

    response = await client.patch(f"{URL}/{task['id']}", json={"completed": True})

    assert response.json()["title"] == "Keep me"
    assert response.json()["completed"] is True


@pytest.mark.parametrize("body", [{"title": None}, {"completed": None}])
async def test_patch_null_value_is_ignored(client, body):
    # Regression: an explicit null must not reach the NOT NULL column (was a 500).
    task = await create_task(client, "Keep me", completed=True)

    response = await client.patch(f"{URL}/{task['id']}", json=body)

    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Keep me"
    assert data["completed"] is True


async def test_patch_empty_body_changes_nothing(client):
    task = await create_task(client, "Keep me", completed=True)

    response = await client.patch(f"{URL}/{task['id']}", json={})

    assert response.status_code == 200
    data = response.json()
    assert data["title"] == "Keep me"
    assert data["completed"] is True


async def test_patch_empty_title_returns_422(client):
    task = await create_task(client, "Keep me")

    response = await client.patch(f"{URL}/{task['id']}", json={"title": ""})

    assert response.status_code == 422


async def test_patch_missing_task_returns_404(client):
    response = await client.patch(f"{URL}/98898", json={"title": "x"})

    assert response.status_code == 404


# ---------- DELETE /tasks/{id} ----------


async def test_delete_task(client):
    task = await create_task(client, "To delete")

    response = await client.delete(f"{URL}/{task['id']}")

    assert response.status_code == 204
    assert response.content == b""


async def test_deleted_task_is_gone(client):
    task = await create_task(client, "To delete")
    await client.delete(f"{URL}/{task['id']}")

    response = await client.get(f"{URL}/{task['id']}")

    assert response.status_code == 404


async def test_delete_missing_task_returns_404(client):
    response = await client.delete(f"{URL}/98898")

    assert response.status_code == 404


async def test_delete_twice_returns_404_second_time(client):
    task = await create_task(client, "To delete")
    await client.delete(f"{URL}/{task['id']}")

    response = await client.delete(f"{URL}/{task['id']}")

    assert response.status_code == 404


async def test_ids_are_not_reused_after_delete(client):
    task = await create_task(client, "Will be deleted")
    await client.delete(f"{URL}/{task['id']}")

    new_task = await create_task(client, "New")

    assert new_task["id"] > task["id"]


# ---------- Timestamps ----------


async def test_created_task_has_timestamps(client):
    before = datetime.now().astimezone()

    task = await create_task(client, "With timestamps")

    created_at = datetime.fromisoformat(task["created_at"])
    updated_at = datetime.fromisoformat(task["updated_at"])
    assert created_at.tzinfo is not None
    assert updated_at.tzinfo is not None
    assert abs(created_at - before) < timedelta(minutes=1)
    assert updated_at == created_at


async def test_client_cannot_set_timestamps(client):
    response = await client.post(
        URL,
        json={"title": "Sneaky", "created_at": "2000-01-01T00:00:00+00:00"},
    )

    assert response.status_code == 201
    assert not response.json()["created_at"].startswith("2000-")


async def test_patch_keeps_created_at(client):
    task = await create_task(client, "Original")

    response = await client.patch(f"{URL}/{task['id']}", json={"completed": True})

    data = response.json()
    assert data["created_at"] == task["created_at"]
    assert datetime.fromisoformat(data["updated_at"]) >= datetime.fromisoformat(
        task["updated_at"]
    )
