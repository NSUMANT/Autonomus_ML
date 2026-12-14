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


def test_preview_endpoint_returns_transformed_preview_without_persisting(client: TestClient):
    headers = _auth(client, 'undo1', 'undo1@example.com')
    ds = _upload_csv(client, headers)

    preview_payload = {
        'dataset_id': ds['id'],
        'steps': [
            {'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'median'}},
            {'operation': 'remove_duplicates', 'parameters': {'keep': 'first'}},
        ],
    }
    res = client.post('/preprocessing/preview', json=preview_payload, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body['row_count_before'] == 4
    assert body['row_count_after'] == 3
    assert body['column_count_before'] == 3
    assert len(body['preview_rows']) > 0

    # original unchanged
    original = client.get(f"/datasets/{ds['id']}", headers=headers)
    assert original.status_code == 200
    assert original.json()['row_count'] == 4

    # no versions created by preview
    versions = client.get(f"/preprocessing/versions/{ds['id']}", headers=headers)
    assert versions.status_code == 200
    assert versions.json()['count'] == 0


def test_undo_redo_simulation_via_step_lists_and_save(client: TestClient):
    """Simulates undo/redo by constructing step lists (as frontend does) and saving the final recipe."""
    headers = _auth(client, 'undo2', 'undo2@example.com')
    ds = _upload_csv(client, headers, content='a,b\n1,x\n, y\n2,z\n')

    step1 = {'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'median'}}
    step2 = {'operation': 'trim_whitespace', 'column': 'b', 'parameters': {}}

    # user adds step1, step2, then undoes step2 (removes from active list), then redoes (adds back)
    active = [step1, step2]
    undone = []
    # undo
    undone.append(active.pop())
    assert len(active) == 1 and len(undone) == 1
    # redo
    active.append(undone.pop())
    assert len(active) == 2 and len(undone) == 0

    # save should apply both in order
    res = client.post('/preprocessing/versions/save', json={'dataset_id': ds['id'], 'steps': active, 'name': 'undo_redo_v1.csv'}, headers=headers)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body['row_count'] == 3
    assert body['preprocessing_config']['steps'][0]['operation'] == 'impute_missing'
    assert body['preprocessing_config']['steps'][1]['operation'] == 'trim_whitespace'

    f = client.get(f"/preprocessing/versions/{body['id']}/file", headers=headers)
    df = pd.read_csv(io.BytesIO(f.content))
    assert df['a'].isna().sum() == 0
    assert df['b'].tolist() == ['x', 'y', 'z']


def test_undo_then_new_operation_creates_different_result(client: TestClient):
    headers = _auth(client, 'undo3', 'undo3@example.com')
    ds = _upload_csv(client, headers, content='a,b\n1,x\n, y\n2,z\n')

    step1 = {'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'mean'}}
    step2 = {'operation': 'drop_column', 'column': 'b', 'parameters': {}}

    # add step1, step2, undo step2, add different op (trim_whitespace)
    active = [step1, step2]
    undone = [active.pop()]  # undo drop_column
    active.append({'operation': 'trim_whitespace', 'column': 'b', 'parameters': {}}) # new op replaces redo path

    res = client.post('/preprocessing/versions/save', json={'dataset_id': ds['id'], 'steps': active}, headers=headers)
    assert res.status_code == 201, res.text
    body = res.json()
    # b should still exist (was not dropped)
    assert body['column_count'] == 2
    ops = [s['operation'] for s in body['preprocessing_config']['steps']]
    assert ops == ['impute_missing', 'trim_whitespace']


def test_restore_version_activates_existing_version_without_duplication(client: TestClient):
    headers = _auth(client, 'undo4', 'undo4@example.com')
    ds = _upload_csv(client, headers, content='a,b\n1,x\n, y\n2,z\n')

    save = client.post('/preprocessing/versions/save', json={'dataset_id': ds['id'], 'steps': [{'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'mean'}}]}, headers=headers)
    assert save.status_code == 201, save.text
    v1 = save.json()

    restore = client.post(f"/preprocessing/versions/{v1['id']}/restore", json={'version_id': v1['id'], 'notes': 'rollback test'}, headers=headers)
    assert restore.status_code == 200, restore.text
    v2 = restore.json()

    assert v2['id'] == v1['id']
    assert v2['source_dataset_id'] == ds['id']
    assert v2['version_number'] == 1
    assert v2['row_count'] == v1['row_count']
    assert v2['is_active'] is True

    # No duplicate version record was created and the original file is intact.
    listing = client.get(f"/preprocessing/versions/{ds['id']}", headers=headers)
    assert listing.status_code == 200
    assert listing.json()['count'] == 1
    assert listing.json()['active_version_id'] == v1['id']

    f1 = client.get(f"/preprocessing/versions/{v1['id']}/file", headers=headers)
    assert f1.status_code == 200
    df1 = pd.read_csv(io.BytesIO(f1.content))
    assert len(df1) == v1['row_count']
    assert df1['a'].isna().sum() == 0


def test_restore_ownership_isolated_and_original_immutable(client: TestClient):
    headers_a = _auth(client, 'owner_a', 'owner_a@example.com')
    headers_b = _auth(client, 'owner_b', 'owner_b@example.com')
    ds = _upload_csv(client, headers_a, content='a,b\n1,x\n, y\n')

    save = client.post('/preprocessing/versions/save', json={'dataset_id': ds['id'], 'steps': [{'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'mean'}}]}, headers=headers_a)
    assert save.status_code == 201
    v1 = save.json()

    denied = client.post(f"/preprocessing/versions/{v1['id']}/restore", json={'version_id': v1['id']}, headers=headers_b)
    assert denied.status_code == 404

    # original unchanged
    original = client.get(f"/datasets/{ds['id']}", headers=headers_a)
    assert original.status_code == 200
    assert original.json()['row_count'] == 2
