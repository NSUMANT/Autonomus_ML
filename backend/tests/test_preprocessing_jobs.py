import io

from fastapi.testclient import TestClient


def _auth(client: TestClient, username: str, email: str):
    reg = client.post('/auth/register', json={'username': username, 'email': email, 'password': 'strong-pass-123'})
    assert reg.status_code == 201, reg.text
    login = client.post('/auth/login', json={'email': email, 'password': 'strong-pass-123'})
    assert login.status_code == 200, login.text
    token = login.json()['access_token']
    return {'Authorization': f'Bearer {token}'}


def _upload_csv(client: TestClient, headers: dict, name='data.csv', content='a,b\n1,x\n, y\n2,z\n'):
    files = {'file': (name, io.BytesIO(content.encode('utf-8')), 'text/csv')}
    res = client.post('/datasets/upload', files=files, headers=headers)
    assert res.status_code == 201, res.text
    return res.json()


def test_create_list_get_preprocessing_job(client: TestClient):
    headers = _auth(client, 'job1', 'job1@example.com')
    ds = _upload_csv(client, headers)

    # create job
    res = client.post('/preprocessing/jobs', json={'dataset_id': ds['id'], 'mode': 'manual'}, headers=headers)
    assert res.status_code == 201, res.text
    job = res.json()
    assert job['dataset_id'] == ds['id']
    assert job['mode'] == 'manual'
    assert job['status'] == 'queued'
    assert job['progress_percentage'] == 0
    assert job['cancellation_state'] == 'active'

    # list jobs
    lst = client.get('/preprocessing/jobs', headers=headers)
    assert lst.status_code == 200
    assert lst.json()['count'] == 1
    assert lst.json()['items'][0]['id'] == job['id']

    # get job detail
    det = client.get(f"/preprocessing/jobs/{job['id']}", headers=headers)
    assert det.status_code == 200
    assert det.json()['id'] == job['id']


def test_cancel_and_retry_job(client: TestClient):
    headers = _auth(client, 'job2', 'job2@example.com')
    ds = _upload_csv(client, headers)

    res = client.post('/preprocessing/jobs', json={'dataset_id': ds['id'], 'mode': 'automatic'}, headers=headers)
    assert res.status_code == 201
    job = res.json()

    # cancel queued job
    cancel = client.post(f"/preprocessing/jobs/{job['id']}/cancel", headers=headers)
    assert cancel.status_code == 200, cancel.text
    assert cancel.json()['status'] == 'cancelled'
    assert cancel.json()['cancellation_state'] == 'cancelled'

    # retry cancelled job
    retry = client.post(f"/preprocessing/jobs/{job['id']}/retry", headers=headers)
    assert retry.status_code == 200, retry.text
    assert retry.json()['status'] == 'queued'
    assert retry.json()['cancellation_state'] == 'active'


def test_cannot_cancel_non_cancelable_job(client: TestClient):
    headers = _auth(client, 'job3', 'job3@example.com')
    ds = _upload_csv(client, headers)

    res = client.post('/preprocessing/jobs', json={'dataset_id': ds['id'], 'mode': 'manual'}, headers=headers)
    assert res.status_code == 201
    job = res.json()

    # cancel then try to cancel again -> 400
    client.post(f"/preprocessing/jobs/{job['id']}/cancel", headers=headers)
    cancel2 = client.post(f"/preprocessing/jobs/{job['id']}/cancel", headers=headers)
    assert cancel2.status_code == 400

    # retry queued job -> 400
    client.post(f"/preprocessing/jobs/{job['id']}/retry", headers=headers)
    retry2 = client.post(f"/preprocessing/jobs/{job['id']}/retry", headers=headers)
    assert retry2.status_code == 400


def test_job_ownership_isolation(client: TestClient):
    headers_a = _auth(client, 'joba', 'joba@example.com')
    headers_b = _auth(client, 'jobb', 'jobb@example.com')
    ds = _upload_csv(client, headers_a)

    res = client.post('/preprocessing/jobs', json={'dataset_id': ds['id'], 'mode': 'manual'}, headers=headers_a)
    assert res.status_code == 201
    job_id = res.json()['id']

    # other user cannot list/get/cancel/retry
    assert client.get(f"/preprocessing/jobs/{job_id}", headers=headers_b).status_code == 404
    assert client.post(f"/preprocessing/jobs/{job_id}/cancel", headers=headers_b).status_code == 404
    assert client.post(f"/preprocessing/jobs/{job_id}/retry", headers=headers_b).status_code == 404

    # other user list shows 0 jobs
    lst = client.get('/preprocessing/jobs', headers=headers_b)
    assert lst.json()['count'] == 0
