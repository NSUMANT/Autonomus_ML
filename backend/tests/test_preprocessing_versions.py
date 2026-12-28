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


def _upload_csv(client: TestClient, headers: dict, name='data.csv', content='a,b\n1,x\n2,y\n2,y\n, z\n'):
    files = {'file': (name, io.BytesIO(content.encode('utf-8')), 'text/csv')}
    res = client.post('/datasets/upload', files=files, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


def test_save_preprocessed_version_creates_new_version_and_preserves_original(client: TestClient):
    headers = _auth(client, 'alice', 'alice@example.com')
    ds = _upload_csv(client, headers)

    payload = {
        'dataset_id': ds['id'],
        'name': 'data_preprocessed_v1.csv',
        'steps': [
            {'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'median'}},
            {'operation': 'trim_whitespace', 'column': 'b', 'parameters': {}},
            {'operation': 'remove_duplicates', 'parameters': {'keep': 'first'}},
        ],
    }
    res = client.post('/preprocessing/versions/save', json=payload, headers=headers)
    assert res.status_code == 201, res.text
    body = res.json()
    assert body['source_dataset_id'] == ds['id']
    assert body['name'] == 'data_preprocessed_v1.csv'
    assert body['version_number'] == 1
    assert body['column_count'] == 2
    assert body['preprocessing_config']['row_count_before'] == 4
    assert len(body['preprocessing_config']['steps']) == 3

    # original unchanged
    original = client.get(f"/datasets/{ds['id']}", headers=headers)
    assert original.status_code == 200
    assert original.json()['row_count'] == 4

    # file downloadable and contains processed rows
    f = client.get(f"/preprocessing/versions/{body['id']}/file", headers=headers)
    assert f.status_code == 200
    df = pd.read_csv(io.BytesIO(f.content))
    assert len(df) == body['row_count']
    assert list(df.columns) == ['a', 'b']
    assert df['a'].isna().sum() == 0
    # duplicate row should be removed after fill+trim
    assert len(df) <= 3

    first_page = client.get(
        f"/datasets/{ds['id']}/preview?version_id={body['id']}&offset=0&limit=1",
        headers=headers,
    )
    assert first_page.status_code == 200, first_page.text
    assert first_page.json()['filename'] == body['name']
    assert first_page.json()['total_rows'] == body['row_count']
    assert len(first_page.json()['rows']) == 1
    assert first_page.json()['has_more'] is True
    second_page = client.get(
        f"/datasets/{ds['id']}/preview?version_id={body['id']}&offset=1&limit=1",
        headers=headers,
    )
    assert second_page.status_code == 200, second_page.text
    assert len(second_page.json()['rows']) == 1

    other = _auth(client, 'not-owner', 'not-owner@example.com')
    denied = client.get(
        f"/datasets/{ds['id']}/preview?version_id={body['id']}",
        headers=other,
    )
    assert denied.status_code == 404


def test_list_versions_and_multiple_versions_increment(client: TestClient):
    headers = _auth(client, 'bob', 'bob@example.com')
    ds = _upload_csv(client, headers, content='a,b\n1,x\n, y\n')

    p1 = {'dataset_id': ds['id'], 'steps': [{'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'mean'}}]}
    p2 = {'dataset_id': ds['id'], 'steps': [{'operation': 'trim_whitespace', 'column': 'b', 'parameters': {}}]}
    r1 = client.post('/preprocessing/versions/save', json=p1, headers=headers)
    r2 = client.post('/preprocessing/versions/save', json=p2, headers=headers)
    assert r1.status_code == 201, r1.text
    assert r2.status_code == 201, r2.text
    v1 = r1.json(); v2 = r2.json()
    assert v1['version_number'] == 1
    assert v2['version_number'] == 2
    assert v1['id'] != v2['id']

    listing = client.get(f"/preprocessing/versions/{ds['id']}", headers=headers)
    assert listing.status_code == 200
    body = listing.json()
    assert body['count'] == 2
    names = [item['name'] for item in body['items']]
    assert any('_v1.csv' in n for n in names)
    assert any('_v2.csv' in n for n in names)

    detail = client.get(f"/preprocessing/versions/detail/{v1['id']}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()['id'] == v1['id']


def test_version_ownership_isolated(client: TestClient):
    headers_a = _auth(client, 'owner', 'owner@example.com')
    headers_b = _auth(client, 'other', 'other@example.com')
    ds = _upload_csv(client, headers_a, content='a,b\n1,x\n, y\n')
    save = client.post('/preprocessing/versions/save', json={'dataset_id': ds['id'], 'steps': [{'operation': 'impute_missing', 'column': 'a', 'parameters': {'strategy': 'mean'}}]}, headers=headers_a)
    assert save.status_code == 201
    version_id = save.json()['id']

    # other user cannot list/get/download/save against owner's dataset
    assert client.get(f"/preprocessing/versions/{ds['id']}", headers=headers_b).status_code == 404
    assert client.get(f"/preprocessing/versions/detail/{version_id}", headers=headers_b).status_code == 404
    assert client.get(f"/preprocessing/versions/{version_id}/file", headers=headers_b).status_code == 404
    denied_save = client.post('/preprocessing/versions/save', json={'dataset_id': ds['id'], 'steps': [{'operation': 'remove_duplicates', 'parameters': {}}]}, headers=headers_b)
    assert denied_save.status_code == 404


def test_failed_save_does_not_create_version_record(client: TestClient):
    headers = _auth(client, 'fail', 'fail@example.com')
    ds = _upload_csv(client, headers, content='a,b\n1,x\n2,y\n')
    bad = client.post('/preprocessing/versions/save', json={'dataset_id': ds['id'], 'steps': [{'operation': 'impute_missing', 'column': 'missing_col', 'parameters': {'strategy': 'mean'}}]}, headers=headers)
    assert bad.status_code == 400
    listing = client.get(f"/preprocessing/versions/{ds['id']}", headers=headers)
    assert listing.status_code == 200
    assert listing.json()['count'] == 0
