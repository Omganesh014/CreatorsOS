"""Pagination and soft-delete on projects and runs."""

from conftest import make_project


def test_list_projects_paginated(client, auth_headers):
    for index in range(5):
        make_project(client, auth_headers, name=f"P{index}")

    body = client.get("/projects?limit=2&offset=1", headers=auth_headers).json()
    assert body["total"] == 5
    assert len(body["items"]) == 2
    assert body["limit"] == 2
    assert body["offset"] == 1
    # newest first
    items = client.get("/projects?limit=2", headers=auth_headers).json()["items"]
    names = [p["name"] for p in items]
    assert names == ["P4", "P3"]


def test_list_projects_limits_validation(client):
    assert client.get("/projects?limit=0").status_code == 422
    assert client.get("/projects?limit=101").status_code == 422


def test_list_project_runs_paginated(client, auth_headers):
    project = make_project(client, auth_headers)
    run_ids = set()
    for _ in range(3):
        run = client.post(f"/projects/{project['id']}/runs", headers=auth_headers).json()
        run_ids.add(run["id"])

    body = client.get(f"/projects/{project['id']}/runs?limit=2", headers=auth_headers).json()
    assert body["total"] == 3
    assert len(body["items"]) == 2
    assert {item["id"] for item in body["items"]} <= run_ids


def test_soft_delete_hides_project(client, auth_headers):
    gone = make_project(client, auth_headers, name="gone")
    make_project(client, auth_headers, name="kept")

    assert client.delete(f"/projects/{gone['id']}", headers=auth_headers).status_code == 204
    assert client.get("/projects", headers=auth_headers).json()["total"] == 1
    assert client.get(f"/projects/{gone['id']}", headers=auth_headers).status_code == 404
    assert client.get(f"/projects/{gone['id']}/runs", headers=auth_headers).status_code == 404
    # run creation on a deleted project fails too
    assert (
        client.post(f"/projects/{gone['id']}/runs", headers=auth_headers).status_code
        == 404
    )
    # deleting again is a 404 (not idempotent on a missing row)
    assert client.delete(f"/projects/{gone['id']}", headers=auth_headers).status_code == 404
    # delete without auth is rejected
    assert client.delete(f"/projects/{gone['id']}").status_code == 401
