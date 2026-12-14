import io

from fastapi.testclient import TestClient


def _auth(client: TestClient, username: str, email: str):
    reg = client.post('/auth/register', json={'username': username, 'email': email, 'password': 'strong-pass-123'})
    assert reg.status_code == 201, reg.text
    login = client.post('/auth/login', json={'email': email, 'password': 'strong-pass-123'})
    assert login.status_code == 200, login.text
    return {'Authorization': f"Bearer {login.json()['access_token']}"}


def _upload(client: TestClient, headers: dict, content: str, name: str = 'issues.csv'):
    files = {'file': (name, io.BytesIO(content.encode('utf-8')), 'text/csv')}
    res = client.post('/datasets/upload', files=files, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


CSV = 'a,b\n1,x\n, x\n2,y\n2,y\n'


def test_batch_apply_records_operations_saves_version_and_reprofiles(client: TestClient):
    headers = _auth(client, 'batch1', 'batch1@example.com')
    ds = _upload(client, headers, CSV)

    before = client.get(f"/preprocessing/sessions/{ds['id']}/profile", headers=headers)
    assert before.status_code == 200, before.text
    codes = {issue['code'] for issue in before.json()['quality_issues']}
    assert 'missing_values' in codes
    assert 'duplicate_rows' in codes

    payload = {
        'dataset_id': ds['id'],
        'steps': [
            {'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'median'}},
            {'operation': 'remove_duplicates', 'parameters': {'keep': 'first'}},
        ],
        'save_version': True,
    }
    res = client.post(f"/preprocessing/sessions/{ds['id']}/apply-batch", json=payload, headers=headers)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body['applied_count'] == 2
    assert [op['operation'] for op in body['operations']] == ['impute_missing', 'remove_duplicates']
    assert body['rows_before'] == 4
    assert body['rows_after'] == 3
    assert body['version'] is not None
    assert body['version']['row_count'] == 3
    assert body['version']['is_active'] is True

    # Issue detection re-runs against the updated working state.
    after = client.get(f"/preprocessing/sessions/{ds['id']}/profile", headers=headers)
    assert after.status_code == 200, after.text
    after_codes = {issue['code'] for issue in after.json()['quality_issues']}
    assert 'missing_values' not in after_codes
    assert 'duplicate_rows' not in after_codes

    # Operations remain undoable/redoable and the version history is real.
    session = client.get(f"/preprocessing/sessions/{ds['id']}", headers=headers)
    assert session.status_code == 200
    assert len(session.json()['operations']) == 2

    versions = client.get(f"/preprocessing/versions/{ds['id']}", headers=headers)
    assert versions.status_code == 200
    assert versions.json()['count'] == 1
    assert versions.json()['active_version_id'] == body['version']['id']

    undo = client.post(f"/preprocessing/sessions/{ds['id']}/undo", headers=headers)
    assert undo.status_code == 200, undo.text
    assert undo.json()['operation'] == 'remove_duplicates'
    redo = client.post(f"/preprocessing/sessions/{ds['id']}/redo", headers=headers)
    assert redo.status_code == 200, redo.text
    assert redo.json()['operation'] == 'remove_duplicates'


def test_restore_and_rollback_move_active_pointer_without_duplicates(client: TestClient):
    headers = _auth(client, 'rollback1', 'rollback1@example.com')
    ds = _upload(client, headers, CSV)

    v1 = client.post('/preprocessing/versions/save', json={
        'dataset_id': ds['id'],
        'steps': [{'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'mean'}}],
    }, headers=headers).json()
    v2 = client.post('/preprocessing/versions/save', json={
        'dataset_id': ds['id'],
        'steps': [
            {'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'mean'}},
            {'operation': 'remove_duplicates', 'parameters': {'keep': 'first'}},
        ],
    }, headers=headers).json()
    assert v1['id'] != v2['id']
    assert v2['is_active'] is True

    rollback = client.post(f"/preprocessing/versions/{ds['id']}/rollback", json={}, headers=headers)
    assert rollback.status_code == 200, rollback.text
    assert rollback.json()['id'] == v1['id']
    assert rollback.json()['is_active'] is True

    listing = client.get(f"/preprocessing/versions/{ds['id']}", headers=headers)
    assert listing.json()['count'] == 2
    assert listing.json()['active_version_id'] == v1['id']

    restore = client.post(f"/preprocessing/versions/{v2['id']}/restore", json={'version_id': v2['id']}, headers=headers)
    assert restore.status_code == 200, restore.text
    assert restore.json()['id'] == v2['id']
    assert restore.json()['is_active'] is True

    listing = client.get(f"/preprocessing/versions/{ds['id']}", headers=headers)
    assert listing.json()['count'] == 2
    assert listing.json()['active_version_id'] == v2['id']

    # Original dataset untouched.
    original = client.get(f"/datasets/{ds['id']}", headers=headers)
    assert original.status_code == 200
    assert original.json()['row_count'] == 4


def test_visualization_uses_selected_version_and_never_falls_back(client: TestClient):
    headers = _auth(client, 'vizver', 'vizver@example.com')
    ds = _upload(client, headers, CSV)

    version = client.post('/preprocessing/versions/save', json={
        'dataset_id': ds['id'],
        'steps': [
            {'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'median'}},
            {'operation': 'remove_duplicates', 'parameters': {'keep': 'first'}},
        ],
    }, headers=headers).json()

    original = client.get(f"/visualizations/columns/{ds['id']}", headers=headers)
    assert original.status_code == 200
    assert original.json()['row_count'] == 4
    assert original.json()['version_id'] is None

    processed = client.get(f"/visualizations/columns/{ds['id']}?version_id={version['id']}", headers=headers)
    assert processed.status_code == 200, processed.text
    assert processed.json()['row_count'] == 3
    assert processed.json()['dataset_name'] == version['name']
    assert processed.json()['version_id'] == version['id']
    assert processed.json()['is_active_version'] is True

    chart = client.post('/visualizations/generate', json={
        'dataset_id': ds['id'],
        'version_id': version['id'],
        'chart_type': 'bar',
        'x_column': 'b',
        'aggregation': 'count',
    }, headers=headers)
    assert chart.status_code == 200, chart.text
    assert chart.json()['summary']['rows_total'] == 3
    assert chart.json()['summary']['rows_used'] == 3

    # A version id from a different dataset is rejected instead of charting original data.
    other = _upload(client, headers, CSV, 'other.csv')
    mismatch = client.get(f"/visualizations/columns/{other['id']}?version_id={version['id']}", headers=headers)
    assert mismatch.status_code == 404

    missing = client.get(f"/visualizations/columns/{ds['id']}?version_id=00000000-0000-0000-0000-000000000000", headers=headers)
    assert missing.status_code == 404

    # Saved version data is also profileable directly for issue inspection.
    profile = client.get(f"/preprocessing/profile/{ds['id']}?version_id={version['id']}", headers=headers)
    assert profile.status_code == 200, profile.text
    assert profile.json()['row_count'] == 3
    assert profile.json()['dataset_name'] == version['name']
