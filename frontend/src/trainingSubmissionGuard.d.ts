export type SubmissionGuard = { current: boolean }
export type ActiveTrainingConflict = { active_job_id: string; active_job_status: string }
export function acquireSubmissionGuard(guard: SubmissionGuard): boolean
export function releaseSubmissionGuard(guard: SubmissionGuard): void
export function activeTrainingConflictFrom(error: { status?: number; detail?: unknown }): ActiveTrainingConflict | null
export function isActiveTrainingStatus(status: string): boolean
export function activeTrainingJobs<T extends { status: string }>(jobs: T[]): T[]
