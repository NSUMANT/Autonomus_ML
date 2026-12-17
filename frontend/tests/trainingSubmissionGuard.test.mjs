import test from 'node:test'
import assert from 'node:assert/strict'
import { acquireSubmissionGuard, releaseSubmissionGuard, activeTrainingConflictFrom, isActiveTrainingStatus, activeTrainingJobs } from '../src/trainingSubmissionGuard.js'

test('submission guard rejects repeated clicks synchronously and releases after settlement', () => {
  const guard = { current: false }
  assert.equal(acquireSubmissionGuard(guard), true)
  assert.equal(acquireSubmissionGuard(guard), false)
  releaseSubmissionGuard(guard)
  assert.equal(acquireSubmissionGuard(guard), true)
})

test('structured HTTP 409 details identify the blocking active job', () => {
  assert.deepEqual(activeTrainingConflictFrom({ status: 409, detail: { active_job_id: 'job-1', active_job_status: 'cancelling' } }), {
    active_job_id: 'job-1', active_job_status: 'cancelling',
  })
  assert.equal(activeTrainingConflictFrom({ status: 409, detail: 'conflict' }), null)
  assert.equal(activeTrainingConflictFrom({ status: 500, detail: { active_job_id: 'job-1', active_job_status: 'running' } }), null)
})

test('terminal job statuses never remain in the active collection', () => {
  for (const status of ['completed', 'partially_completed', 'failed', 'cancelled']) assert.equal(isActiveTrainingStatus(status), false)
  for (const status of ['queued', 'pending', 'running', 'cancelling']) assert.equal(isActiveTrainingStatus(status), true)
  assert.deepEqual(activeTrainingJobs([{status:'cancelled'}, {status:'running'}]), [{status:'running'}])
})
