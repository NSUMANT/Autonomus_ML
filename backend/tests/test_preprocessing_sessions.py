import io
from fastapi.testclient import TestClient


def _auth(client: TestClient, username: str, email: str):
    reg = client.post('/auth/register', json={'username': username, 'email': email, 'password': 'strong-pass-123'})
    assert reg.status_code == 201
    login = client.post('/auth/login', json={'email': email, 'password': 'strong-pass-123'})
    assert login.status_code == 200
    token = login.json()['access_token']
    return {'Authorization': f'Bearer {token}'}


def _upload_csv(client: TestClient, headers: dict, name='data.csv', content='a,b\n1,x\n, y\n2,z\n'):
    files = {'file': (name, io.BytesIO(content.encode('utf-8')), 'text/csv')}
    res = client.post('/datasets/upload', files=files, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


def test_preprocessing_session_persists_and_restores(client: TestClient):
    headers = _auth(client, 'sess1', 'sess1@example.com')
    ds = _upload_csv(client, headers)

    # initial get creates empty session
    r = client.get(f"/preprocessing/sessions/{ds['id']}", headers=headers)
    assert r.status_code == 200
    body = r.json()
    assert body['active_steps'] == []
    assert body['undone_steps'] == []

    payload = {
        'dataset_id': ds['id'],
        'active_steps': [{'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'median'}}],
        'undone_steps': [{'operation': 'trim_whitespace', 'column': 'b', 'parameters': {}}],
        'history': [{'action': 'Step queued', 'status': 'applied', 'timestamp': '2026-01-01T00:00:00Z'}],
    }
    put = client.put(f"/preprocessing/sessions/{ds['id']}", json=payload, headers=headers)
    assert put.status_code == 200, put.text
    saved = put.json()
    assert len(saved['active_steps']) == 1
    assert saved['active_steps'][0]['operation'] == 'impute_missing'
    assert len(saved['undone_steps']) == 1
    assert saved['history'][0]['action'] == 'Step queued'

    # reload
    r2 = client.get(f"/preprocessing/sessions/{ds['id']}", headers=headers)
    assert r2.status_code == 200
    body2 = r2.json()
    assert body2['active_steps'] == saved['active_steps']
    assert body2['undone_steps'] == saved['undone_steps']

    # reset
    reset = client.post(f"/preprocessing/sessions/{ds['id']}/reset", headers=headers)
    assert reset.status_code == 200
    cleared = reset.json()
    assert cleared['active_steps'] == []
    assert cleared['undone_steps'] == []


def test_preprocessing_session_ownership_and_validation(client: TestClient):
    headers_a = _auth(client, 'sess_a', 'sess_a@example.com')
    headers_b = _auth(client, 'sess_b', 'sess_b@example.com')
    ds = _upload_csv(client, headers_a)

    # other user cannot access
    denied = client.get(f"/preprocessing/sessions/{ds['id']}", headers=headers_b)
    assert denied.status_code == 404

    # invalid step column rejected
    bad = {
        'dataset_id': ds['id'],
        'active_steps': [{'operation': 'impute_missing', 'column': 'missing_col', 'parameters': {'strategy': 'mean'}}],
        'undone_steps': [],
        'history': [],
    }
    res = client.put(f"/preprocessing/sessions/{ds['id']}", json=bad, headers=headers_a)
    assert res.status_code == 400
