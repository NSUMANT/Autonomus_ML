import io

import pandas as pd
from fastapi.testclient import TestClient


def _auth(client: TestClient, username: str, email: str):
    reg = client.post('/auth/register', json={'username': username, 'email': email, 'password': 'strong-pass-123'})
    assert reg.status_code == 201, reg.text
    login = client.post('/auth/login', json={'email': email, 'password': 'strong-pass-123'})
    assert login.status_code == 200, login.text
    token = login.json()['access_token']
    return {'Authorization': f'Bearer {token}'}


def _upload_csv(client: TestClient, headers: dict, name='data.csv', content='a,b,c\n1,x,10\n, y,20\n3,x,30\n3,x,30\n'):
    files = {'file': (name, io.BytesIO(content.encode('utf-8')), 'text/csv')}
    res = client.post('/datasets/upload', files=files, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


def _session(client: TestClient, headers: dict, dataset_id: str):
    r = client.get(f"/preprocessing/sessions/{dataset_id}", headers=headers)
    assert r.status_code == 200, r.text
    return r.json()


def test_apply_single_operation_updates_working_state(client: TestClient):
    headers = _auth(client, 'au1', 'au1@example.com')
    ds = _upload_csv(client, headers)

    sess = _session(client, headers, ds['id'])
    assert sess['current_cursor_index'] == -1

    res = client.post(
        f"/preprocessing/sessions/{ds['id']}/apply",
        json={'dataset_id': ds['id'], 'step_id': 's1', 'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'median'}},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body['operation'] == 'impute_missing'
    assert body['status'] == 'applied'
    assert body['order_index'] == 0
    assert body['cursor_index'] == 0
    assert body['rows_after'] == 4  # impute keeps all rows
    assert body['working_row_count'] == 4

    sess2 = _session(client, headers, ds['id'])
    assert sess2['current_cursor_index'] == 0
    assert len(sess2['operations']) == 1
    assert sess2['operations'][0]['status'] == 'applied'


def test_apply_operations_in_order_and_cursor(client: TestClient):
    headers = _auth(client, 'au2', 'au2@example.com')
    ds = _upload_csv(client, headers)

    r1 = client.post(f"/preprocessing/sessions/{ds['id']}/apply", json={
        'dataset_id': ds['id'], 'step_id': 's1', 'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'median'}}, headers=headers)
    r2 = client.post(f"/preprocessing/sessions/{ds['id']}/apply", json={
        'dataset_id': ds['id'], 'step_id': 's2', 'operation': 'remove_duplicates', 'parameters': {'keep': 'first'}}, headers=headers)
    assert r1.status_code == 201 and r2.status_code == 201
    assert r1.json()['order_index'] == 0
    assert r2.json()['order_index'] == 1
    assert r2.json()['cursor_index'] == 1

    sess = _session(client, headers, ds['id'])
    applied = [o for o in sess['operations'] if o['status'] == 'applied']
    assert [o['order_index'] for o in applied] == [0, 1]


def test_undo_then_redo_restores_cursor(client: TestClient):
    headers = _auth(client, 'au3', 'au3@example.com')
    ds = _upload_csv(client, headers)

    client.post(f"/preprocessing/sessions/{ds['id']}/apply", json={
        'dataset_id': ds['id'], 'step_id': 's1', 'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'median'}}, headers=headers)
    client.post(f"/preprocessing/sessions/{ds['id']}/apply", json={
        'dataset_id': ds['id'], 'step_id': 's2', 'operation': 'trim_whitespace', 'column': 'b', 'parameters': {}}, headers=headers)

    # cursor at 1
    sess = _session(client, headers, ds['id'])
    assert sess['current_cursor_index'] == 1

    u = client.post(f"/preprocessing/sessions/{ds['id']}/undo", headers=headers)
    assert u.status_code == 200, u.text
    assert u.json()['status'] == 'undone'
    assert u.json()['cursor_index'] == 0

    sess = _session(client, headers, ds['id'])
    statuses = [o['status'] for o in sess['operations']]
    assert 'undone' in statuses
    assert sess['current_cursor_index'] == 0

    r = client.post(f"/preprocessing/sessions/{ds['id']}/redo", headers=headers)
    assert r.status_code == 200, r.text
    assert r.json()['status'] == 'reapplied'
    assert r.json()['cursor_index'] == 1

    sess = _session(client, headers, ds['id'])
    assert sess['current_cursor_index'] == 1
    statuses = [o['status'] for o in sess['operations']]
    assert statuses == ['applied', 'reapplied']


def test_undo_then_new_operation_truncates_redo(client: TestClient):
    headers = _auth(client, 'au4', 'au4@example.com')
    ds = _upload_csv(client, headers)

    client.post(f"/preprocessing/sessions/{ds['id']}/apply", json={
        'dataset_id': ds['id'], 'step_id': 's1', 'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'median'}}, headers=headers)
    client.post(f"/preprocessing/sessions/{ds['id']}/apply", json={
        'dataset_id': ds['id'], 'step_id': 's2', 'operation': 'trim_whitespace', 'column': 'b', 'parameters': {}}, headers=headers)

    client.post(f"/preprocessing/sessions/{ds['id']}/undo", headers=headers)  # cursor -> 0, s2 undone
    # new operation should replace the undone s2 (redo buffer truncated)
    client.post(f"/preprocessing/sessions/{ds['id']}/apply", json={
        'dataset_id': ds['id'], 'step_id': 's3', 'operation': 'drop_column', 'column': 'c', 'parameters': {}}, headers=headers)

    sess = _session(client, headers, ds['id'])
    applied = [o for o in sess['operations'] if o['status'] in ('applied', 'reapplied')]
    ops = [(o['operation'], o['column']) for o in applied]
    assert ('impute_missing', 'a') in ops
    assert ('drop_column', 'c') in ops
    # Applying a new op after undo truncates the redo buffer: s2 is discarded.
    assert not any(o['operation'] == 'trim_whitespace' for o in sess['operations'])
    assert sess['current_cursor_index'] == 1


def test_session_preview_returns_working_state(client: TestClient):
    headers = _auth(client, 'au5', 'au5@example.com')
    ds = _upload_csv(client, headers)

    prev = client.get(f"/preprocessing/sessions/{ds['id']}/preview", headers=headers)
    assert prev.status_code == 200
    assert prev.json()['cursor_index'] == -1
    assert prev.json()['applied_count'] == 0

    client.post(f"/preprocessing/sessions/{ds['id']}/apply", json={
        'dataset_id': ds['id'], 'step_id': 's1', 'operation': 'remove_duplicates', 'parameters': {'keep': 'first'}}, headers=headers)

    prev = client.get(f"/preprocessing/sessions/{ds['id']}/preview", headers=headers)
    assert prev.status_code == 200
    body = prev.json()
    assert body['cursor_index'] == 0
    assert body['applied_count'] == 1
    assert body['working_row_count'] == 3  # one duplicate removed
    assert body['working_column_count'] == 3
    assert len(body['columns']) == 3


def test_reset_session_clears_cursor_and_operations(client: TestClient):
    headers = _auth(client, 'au6', 'au6@example.com')
    ds = _upload_csv(client, headers)

    client.post(f"/preprocessing/sessions/{ds['id']}/apply", json={
        'dataset_id': ds['id'], 'step_id': 's1', 'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'median'}}, headers=headers)

    r = client.post(f"/preprocessing/sessions/{ds['id']}/reset", headers=headers)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body['current_cursor_index'] == -1
    assert all(o['status'] not in ('applied', 'reapplied') for o in body['operations'])

    # original dataset unchanged
    orig = client.get(f"/datasets/{ds['id']}", headers=headers)
    assert orig.status_code == 200
    assert orig.json()['row_count'] == 4


def test_apply_ownership_isolation(client: TestClient):
    headers_a = _auth(client, 'ownera', 'ownera@example.com')
    headers_b = _auth(client, 'ownerb', 'ownerb@example.com')
    ds = _upload_csv(client, headers_a, content='a,b\n1,x\n, y\n')

    denied = client.post(f"/preprocessing/sessions/{ds['id']}/apply", json={
        'dataset_id': ds['id'], 'step_id': 's1', 'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'mean'}}, headers=headers_b)
    assert denied.status_code == 404

    denied_undo = client.post(f"/preprocessing/sessions/{ds['id']}/undo", headers=headers_b)
    assert denied_undo.status_code == 404


def test_apply_invalid_column_rejected(client: TestClient):
    headers = _auth(client, 'au7', 'au7@example.com')
    ds = _upload_csv(client, headers)

    r = client.post(f"/preprocessing/sessions/{ds['id']}/apply", json={
        'dataset_id': ds['id'], 'step_id': 's1', 'operation': 'impute_missing', 'column': 'nonexistent', 'parameters': {'strategy': 'mean'}}, headers=headers)
    assert r.status_code == 400, r.text

    # no operation persisted
    sess = _session(client, headers, ds['id'])
    assert sess['current_cursor_index'] == -1


def test_undo_redo_cursor_bounds(client: TestClient):
    headers = _auth(client, 'au8', 'au8@example.com')
    ds = _upload_csv(client, headers)

    # nothing to undo
    u = client.post(f"/preprocessing/sessions/{ds['id']}/undo", headers=headers)
    assert u.status_code == 400

    client.post(f"/preprocessing/sessions/{ds['id']}/apply", json={
        'dataset_id': ds['id'], 'step_id': 's1', 'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'median'}}, headers=headers)
    # nothing to redo
    r = client.post(f"/preprocessing/sessions/{ds['id']}/redo", headers=headers)
    assert r.status_code == 400

    # undo twice -> second should fail (nothing left)
    u1 = client.post(f"/preprocessing/sessions/{ds['id']}/undo", headers=headers)
    assert u1.status_code == 200
    u2 = client.post(f"/preprocessing/sessions/{ds['id']}/undo", headers=headers)
    assert u2.status_code == 400
