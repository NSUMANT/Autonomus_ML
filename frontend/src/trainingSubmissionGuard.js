export function acquireSubmissionGuard(guard) {
  if (guard.current) return false
  guard.current = true
  return true
}

export function releaseSubmissionGuard(guard) {
  guard.current = false
}

export function isActiveTrainingStatus(status) {
  return status === 'pending' || status === 'queued' || status === 'running' || status === 'cancelling'
}

export function activeTrainingJobs(jobs) {
  return jobs.filter((job) => isActiveTrainingStatus(job.status))
}

export function activeTrainingConflictFrom(error) {
  if (error?.status !== 409 || !error.detail || typeof error.detail !== 'object') return null
  const { active_job_id, active_job_status } = error.detail
  if (typeof active_job_id !== 'string' || typeof active_job_status !== 'string') return null
  return { active_job_id, active_job_status }
}
