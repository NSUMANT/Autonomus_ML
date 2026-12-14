type HistoryEntry = {
  id: string
  action: string
  operation?: string
  columns?: string
  details?: string
  status: 'applied' | 'undone' | 'reapplied' | 'saved' | 'failed' | 'info'
  timestamp: string
  rowsBefore?: number
  rowsAfter?: number
  colsBefore?: number
  colsAfter?: number
}

import { useEffect, useRef, useState } from 'react'
import {
  ApiError,
  applyPreprocessingOutliers,
  applyPreprocessingBatch,
  getPreprocessingDuplicates,
  getPreprocessingMissing,
  getPreprocessingSession,
  getPreprocessedVersions,
  getSessionProfile,
  applyPreprocessingOperation,
  undoPreprocessingOperation,
  redoPreprocessingOperation,
  getSessionPreview,
  resetPreprocessingSession,
  restorePreprocessedVersion,
  rollbackPreprocessedVersion,
  savePreprocessedVersion,
  type ApplyBatchStepResult,
  type DuplicateAnalysis,
  type MissingValueAnalysis,
  type OutlierAnalysisResult,
  type PreprocessedDatasetRecord,
  type PreprocessingProfile,
  type PreprocessingStepInput,
  type SessionPreviewResponse,
} from './api'

type Page = 'Home' | 'Datasets' | 'Visualize' | 'Pipeline' | 'Preprocessing' | 'Models' | 'System Monitoring'

type DatasetOption = { id: string; name: string; rowCount: number; columnCount: number }

type PreprocessingPageProps = {
  datasets: DatasetOption[]
  datasetState: 'loading' | 'ready' | 'error'
  datasetError: string | null
  token: string
  onRetry: () => void
  onNavigate: (page: Page) => void
  onSessionExpired: (reason: unknown) => void
  notify: (message: string) => void
}

type Mode = 'automatic' | 'manual'
type ManualOp = 'missing' | 'duplicates' | 'outliers' | 'encode' | 'scale' | 'convert' | 'clean'

const manualOperations: { id: ManualOp; label: string; description: string }[] = [
  { id: 'missing', label: 'Missing values', description: 'Analyze and impute or drop missing data.' },
  { id: 'duplicates', label: 'Duplicate rows', description: 'Detect and remove duplicate records.' },
  { id: 'outliers', label: 'Outliers', description: 'Detect outliers and optionally cap or remove them.' },
  { id: 'encode', label: 'Encode categories', description: 'Convert categorical columns to numeric form.' },
  { id: 'scale', label: 'Scale features', description: 'Scale numerical columns for modeling.' },
  { id: 'convert', label: 'Convert type', description: 'Convert a column to a different data type.' },
  { id: 'clean', label: 'Clean features', description: 'Trim, normalize, rename, or drop columns.' },
]

function errMsg(reason: unknown, fallback: string) {
  if (reason instanceof ApiError) return reason.message
  if (reason instanceof Error) return reason.message
  return fallback
}

function formatStepColumn(column: string | string[] | null | undefined) {
  if (!column) return ''
  return Array.isArray(column) ? column.join(', ') : column
}

function summarizeBatch(operations: ApplyBatchStepResult[]) {
  return operations
    .map((operation) => {
      const column = formatStepColumn(operation.column)
      const label = `${operation.operation}${column ? ` (${column})` : ''}`
      if (operation.status === 'skipped') return `${label} — skipped`
      return operation.status === 'failed' ? `${label} — failed` : label
    })
    .join(', ')
}

function batchFailures(operations: ApplyBatchStepResult[]) {
  return operations
    .filter((operation) => operation.status === 'failed')
    .map((operation) => `${operation.operation}${formatStepColumn(operation.column) ? ` (${formatStepColumn(operation.column)})` : ''}: ${operation.error || 'failed'}`)
    .join('; ')
}

function batchSkips(operations: ApplyBatchStepResult[]) {
  return operations.filter((operation) => operation.status === 'skipped').length
}

function issueSteps(issue: PreprocessingProfile['quality_issues'][number]): PreprocessingStepInput[] {
  return Array.isArray(issue.recommended_steps) ? issue.recommended_steps : []
}

function isDestructiveStep(step: PreprocessingStepInput) {
  if (['remove_duplicates', 'drop_column', 'remove_constant_cols', 'remove_duplicate_cols'].includes(step.operation)) return true
  if (step.operation === 'impute_missing') return step.parameters?.strategy === 'drop_rows' || step.parameters?.strategy === 'drop_column'
  // Outlier handling changes values (cap/median) or removes rows, so it always
  // needs explicit confirmation even when row/column counts stay the same.
  if (step.operation === 'handle_outliers') return step.parameters?.handling !== 'none'
  return false
}

function isDestructiveIssue(issue: PreprocessingProfile['quality_issues'][number]) {
  const code = (issue.code || '').toLowerCase()
  if (code.includes('identifier') || code.includes('duplicate') || code.includes('constant') || code.includes('all_missing') || code.includes('outlier')) return true
  return issueSteps(issue).some(isDestructiveStep)
}

function issueKey(issue: PreprocessingProfile['quality_issues'][number]) {
  // Stable identity: the issue code plus its sorted affected columns. Array
  // position is intentionally excluded so a profile refresh cannot move a
  // user's selection onto a different issue.
  const code = (issue.code || 'issue').toLowerCase()
  const columns = [...(issue.columns || [])].map(String).sort().join(',')
  return `${code}|${columns}`
}

function hashString(value: string) {
  let hash = 2166136261
  for (let index = 0; index < value.length; index += 1) {
    hash ^= value.charCodeAt(index)
    hash = Math.imul(hash, 16777619)
  }
  return (hash >>> 0).toString(36)
}

function stepFingerprint(step: PreprocessingStepInput) {
  return `${step.operation}|${formatStepColumn(step.column)}|${JSON.stringify(step.parameters ?? {})}`
}

function collectRecommendedSteps(profile: PreprocessingProfile, selectedKeys?: Set<string>): PreprocessingStepInput[] {
  const steps = new Map<string, PreprocessingStepInput>()
  profile.quality_issues.forEach((issue) => {
    const key = issueKey(issue)
    if (selectedKeys && !selectedKeys.has(key)) return
    for (const step of issueSteps(issue)) {
      const opKey = stepFingerprint(step)
      if (!steps.has(opKey)) {
        // Deterministic step ids make repeated "Apply selected changes"
        // requests idempotent: the backend skips a step id that is already in
        // effect in the session instead of applying the same fix twice.
        steps.set(opKey, { ...step, step_id: step.step_id || `auto-${hashString(opKey)}` })
      }
    }
  })
  return Array.from(steps.values())
}

function isFeatureTargetOrIdentifier(column: PreprocessingProfile['columns'][number]) {
  return column.identifier_candidate || column.target_candidate
}

function isEncodableColumn(column: PreprocessingProfile['columns'][number]) {
  return (column.semantic_type === 'categorical' || column.semantic_type === 'boolean') && !isFeatureTargetOrIdentifier(column)
}

function isScalableColumn(column: PreprocessingProfile['columns'][number]) {
  return column.semantic_type === 'numerical' && !isFeatureTargetOrIdentifier(column)
}

function encodedColumnPreview(column: PreprocessingProfile['columns'][number]) {
  const values = column.categorical_stats?.top_values?.filter((item) => !item.missing).map((item) => item.value)
    ?? column.sample_values
  return values
    .slice(0, 8)
    .map((value) => `${column.name}_${String(value).replace(/[^A-Za-z0-9]+/g, '_').replace(/^_+|_+$/g, '') || 'value'}`)
}

export default function PreprocessingPage({
  datasets, datasetState, datasetError, token, onRetry, onNavigate, onSessionExpired, notify,
}: PreprocessingPageProps) {
  const [datasetId, setDatasetId] = useState('')
  const [mode, setMode] = useState<Mode>('automatic')
  const [activeOp, setActiveOp] = useState<ManualOp>('missing')
  const [profile, setProfile] = useState<PreprocessingProfile | null>(null)
  const [profileLoading, setProfileLoading] = useState(false)
  const [profileError, setProfileError] = useState('')
  const [missing, setMissing] = useState<MissingValueAnalysis | null>(null)
  const [duplicates, setDuplicates] = useState<DuplicateAnalysis | null>(null)
  const [opLoading, setOpLoading] = useState(false)
  const [opMessage, setOpMessage] = useState('')
  const [opError, setOpError] = useState('')
  // manual config state
  const [missingStrategy, setMissingStrategy] = useState('median')
  const [missingColumn, setMissingColumn] = useState('')
  const [outlierMethod, setOutlierMethod] = useState<'iqr' | 'zscore'>('iqr')
  const [outlierHandling, setOutlierHandling] = useState<'cap' | 'remove_rows' | 'median' | 'none'>('cap')
  const [outlierColumns, setOutlierColumns] = useState<string[]>([])
  const [outlierResult, setOutlierResult] = useState<OutlierAnalysisResult | null>(null)
  const [encodeColumn, setEncodeColumn] = useState<string[]>([])
  const [encodeType, setEncodeType] = useState<'one_hot' | 'label' | 'ordinal'>('one_hot')
  const [encodeHighCardAck, setEncodeHighCardAck] = useState(false)
  const [selectedIssueKeys, setSelectedIssueKeys] = useState<Set<string>>(new Set())
  const [scaleColumn, setScaleColumn] = useState<string[]>([])
  const [scaleType, setScaleType] = useState<'standard' | 'minmax' | 'robust' | 'maxabs' | 'normalize'>('standard')
  const [convertColumn, setConvertColumn] = useState('')
  const [convertType, setConvertType] = useState<'integer' | 'float' | 'string' | 'boolean' | 'category' | 'datetime'>('string')
  const [duplicateColumns, setDuplicateColumns] = useState<string[]>([])
  const [cleanOp, setCleanOp] = useState<'trim_whitespace' | 'drop_column' | 'normalize_categorical' | 'remove_constant_columns'>('trim_whitespace')
  const [cleanColumns, setCleanColumns] = useState<string[]>([])
  const [jobLog, setJobLog] = useState<string[]>([])

  const [appliedOps, setAppliedOps] = useState<PreprocessingStepInput[]>([])
  const [undoneOps, setUndoneOps] = useState<PreprocessingStepInput[]>([])
  const [history, setHistory] = useState<HistoryEntry[]>([])
  const [sessionPreview, setSessionPreview] = useState<SessionPreviewResponse | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [selectedVersionDetail, setSelectedVersionDetail] = useState<PreprocessedDatasetRecord | null>(null)
  const [versions, setVersions] = useState<PreprocessedDatasetRecord[]>([])
  const [versionsLoading, setVersionsLoading] = useState(false)
  const [savingVersion, setSavingVersion] = useState(false)
  const [savedVersion, setSavedVersion] = useState<PreprocessedDatasetRecord | null>(null)
  const [versionName, setVersionName] = useState('')
  const [applying, setApplying] = useState(false)
  const [restoringVersionId, setRestoringVersionId] = useState<string | null>(null)
  const [rollingBack, setRollingBack] = useState(false)
  const [activeVersionId, setActiveVersionId] = useState<string | null>(null)
  const [opSuccess, setOpSuccess] = useState<{ title: string; detail: string; meta?: string } | null>(null)
  const mutationLock = useRef(false)

  const onSessionExpiredRef = useRef(onSessionExpired)
  useEffect(() => { onSessionExpiredRef.current = onSessionExpired }, [onSessionExpired])
  const sessionHydratedRef = useRef(false)

  useEffect(() => {
    if (datasets.length === 0) { setDatasetId(''); return }
    setDatasetId((current) => (datasets.some((d) => d.id === current) ? current : datasets[0].id))
  }, [datasets])

  // Track which issues have already been offered so a profile refresh never
  // resurrects an issue the user deliberately deselected, and only issues that
  // are genuinely new get the safe default selection.
  const issueSelectionRef = useRef<{ datasetId: string; seenKeys: Set<string> }>({
    datasetId: '',
    seenKeys: new Set(),
  })

  // Reconcile the automatic-mode selection with the current profile.
  // - Switching datasets resets the selection and pre-selects safe fixes.
  // - Re-profiling the same dataset keeps user choices, drops selection keys
  //   that no longer exist, and pre-selects only newly discovered safe issues.
  // Destructive fixes are never pre-selected; they must be checked explicitly
  // and are confirmed again before execution.
  useEffect(() => {
    if (!profile) return
    const issues = profile.quality_issues
    const currentKeys = new Set(issues.map((issue) => issueKey(issue)))
    const previous = issueSelectionRef.current
    if (previous.datasetId !== profile.dataset_id) {
      const defaults = new Set<string>()
      issues.forEach((issue) => {
        if (issueSteps(issue).length > 0 && !isDestructiveIssue(issue)) defaults.add(issueKey(issue))
      })
      issueSelectionRef.current = { datasetId: profile.dataset_id, seenKeys: currentKeys }
      setSelectedIssueKeys(defaults)
      return
    }
    setSelectedIssueKeys((prev) => {
      const next = new Set<string>()
      prev.forEach((key) => { if (currentKeys.has(key)) next.add(key) })
      issues.forEach((issue) => {
        const key = issueKey(issue)
        if (previous.seenKeys.has(key)) return
        if (issueSteps(issue).length > 0 && !isDestructiveIssue(issue)) next.add(key)
      })
      return next
    })
    issueSelectionRef.current = { datasetId: profile.dataset_id, seenKeys: currentKeys }
  }, [profile])

  function log(msg: string) { setJobLog((prev) => [`${new Date().toLocaleTimeString()}  ${msg}`, ...prev].slice(0, 20)) }

  async function loadVersions(id: string) {
    setVersionsLoading(true)
    try {
      const result = await getPreprocessedVersions(token, id)
      setVersions(result.items)
      setActiveVersionId(result.active_version_id ?? result.items.find((item) => item.is_active)?.id ?? null)
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      log(`Could not load versions: ${errMsg(reason, 'unknown error')}`)
    } finally { setVersionsLoading(false) }
  }

  async function runPreview() {
    if (!datasetId) return
    await loadSessionPreview(datasetId)
  }

  async function applyStep(step: PreprocessingStepInput) {
    if (!datasetId || mutationLock.current) return
    mutationLock.current = true
    setOpLoading(true)
    setOpError('')
    setOpSuccess(null)
    log(`Applying step: ${step.operation}`)
    try {
      const result = await applyPreprocessingOperation(token, {
        dataset_id: datasetId,
        step_id: step.step_id || crypto.randomUUID(),
        operation: step.operation,
        column: step.column ?? undefined,
        parameters: step.parameters || {},
      })
      const next = { ...step, enabled: true, step_id: result.step_id }
      setAppliedOps((prev) => [...prev, next])
      setUndoneOps([])
      setSessionPreview(null)
      setHistory((prev) => [{ id: crypto.randomUUID(), action: 'Operation applied', operation: next.operation, columns: next.column ? (Array.isArray(next.column) ? next.column.join(', ') : next.column) : 'dataset', details: JSON.stringify(next.parameters || {}), status: 'applied' as const, timestamp: new Date().toLocaleString(), rowsBefore: result.rows_before ?? undefined, rowsAfter: result.rows_after ?? undefined, colsBefore: result.cols_before ?? undefined, colsAfter: result.cols_after ?? undefined }, ...prev].slice(0, 50))
      setOpMessage(`Applied ${result.operation}${next.column ? ` on ${Array.isArray(next.column) ? next.column.join(', ') : next.column}` : ''}. Cursor: ${result.cursor_index}.`)
      await Promise.all([loadSessionPreview(datasetId), loadProfile(datasetId)])
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      const msg = errMsg(reason, 'Could not apply preprocessing step.')
      setOpError(msg); log(`Apply failed: ${msg}`)
      setHistory((prev) => [{ id: crypto.randomUUID(), action: 'Apply failed', operation: step.operation, status: 'failed' as const, timestamp: new Date().toLocaleString(), details: msg }, ...prev].slice(0, 50))
    } finally {
      setOpLoading(false)
      mutationLock.current = false
    }
  }

  async function undoStep() {
    if (!datasetId || appliedOps.length === 0 || mutationLock.current) return
    mutationLock.current = true
    setOpError('')
    setOpSuccess(null)
    try {
      const result = await undoPreprocessingOperation(token, datasetId)
      setAppliedOps((prev) => prev.slice(0, -1))
      const last = appliedOps[appliedOps.length - 1]
      setUndoneOps((prev) => [...prev, { ...last }])
      setSessionPreview(null)
      setHistory((prev) => [{ id: crypto.randomUUID(), action: 'Operation undone', operation: result.operation, columns: result.column ? (Array.isArray(result.column) ? result.column.join(', ') : result.column) : 'dataset', details: 'Undone by user', status: 'undone' as const, timestamp: new Date().toLocaleString(), rowsBefore: undefined, rowsAfter: result.working_row_count ?? undefined, colsBefore: undefined, colsAfter: result.working_column_count ?? undefined }, ...prev].slice(0, 50))
      setOpMessage(`Undid ${result.operation}. Cursor: ${result.cursor_index}.`)
      await Promise.all([loadSessionPreview(datasetId), loadProfile(datasetId)])
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      const msg = errMsg(reason, 'Could not undo step.')
      setOpError(msg); log(`Undo failed: ${msg}`)
    } finally {
      mutationLock.current = false
    }
  }

  async function redoStep() {
    if (!datasetId || undoneOps.length === 0 || mutationLock.current) return
    mutationLock.current = true
    setOpError('')
    setOpSuccess(null)
    try {
      const result = await redoPreprocessingOperation(token, datasetId)
      const last = undoneOps[undoneOps.length - 1]
      setAppliedOps((prev) => [...prev, last])
      setUndoneOps((prev) => prev.slice(0, -1))
      setSessionPreview(null)
      setHistory((prev) => [{ id: crypto.randomUUID(), action: 'Operation reapplied', operation: result.operation, columns: result.column ? (Array.isArray(result.column) ? result.column.join(', ') : result.column) : 'dataset', details: 'Reapplied by user', status: 'reapplied' as const, timestamp: new Date().toLocaleString(), rowsBefore: undefined, rowsAfter: result.working_row_count ?? undefined, colsBefore: undefined, colsAfter: result.working_column_count ?? undefined }, ...prev].slice(0, 50))
      setOpMessage(`Redid ${result.operation}. Cursor: ${result.cursor_index}.`)
      await Promise.all([loadSessionPreview(datasetId), loadProfile(datasetId)])
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      const msg = errMsg(reason, 'Could not redo step.')
      setOpError(msg); log(`Redo failed: ${msg}`)
    } finally {
      mutationLock.current = false
    }
  }

  async function applyRecommendedSteps(steps: PreprocessingStepInput[], label: string) {
    if (!datasetId || steps.length === 0 || mutationLock.current) return
    mutationLock.current = true
    setApplying(true)
    setOpError('')
    setOpMessage('')
    setOpSuccess(null)
    setSessionPreview(null)
    setUndoneOps([])
    log(`Applying ${steps.length} step(s): ${label}`)
    try {
      const result = await applyPreprocessingBatch(token, {
        dataset_id: datasetId,
        steps,
        save_version: true,
      })
      await Promise.all([loadSession(datasetId), loadProfile(datasetId), loadVersions(datasetId), loadSessionPreview(datasetId)])
      const version = result.version
      const operationText = summarizeBatch(result.operations)
      const changeText = `Rows ${result.rows_before.toLocaleString()} → ${result.rows_after.toLocaleString()} · Columns ${result.cols_before} → ${result.cols_after}`
      const versionText = version ? `${version.name} (v${version.version_number ?? '—'})` : 'working session only'
      const failedCount = result.failed_count ?? 0
      const skippedCount = batchSkips(result.operations)
      const failedText = batchFailures(result.operations)
      const summary = `${changeText} · Applied ${result.applied_count} · Failed ${failedCount} · Skipped ${skippedCount} · Saved version ${versionText}`
      if (failedCount > 0) {
        // Partial/all failures are reported as errors, never as a fake success.
        setOpSuccess(null)
        setOpError(`${failedCount} step(s) did not apply: ${failedText || 'no operation was applied.'}`)
        setOpMessage(`Batch result: ${result.applied_count} applied, ${failedCount} failed, ${skippedCount} skipped. Working dataset kept only successful steps.`)
        notify(`Applied ${result.applied_count} change(s); ${failedCount} failed. ${failedText}`)
      } else if (result.applied_count === 0) {
        // Every selected step was already in effect (for example a retry after a
        // timeout). This is not a failure and must not be reported as one.
        setOpSuccess(null)
        setOpMessage(`No new changes were needed: ${skippedCount} selected step(s) are already applied in this working session.`)
        notify(`Nothing to apply; ${skippedCount} selected change(s) were already applied.`)
      } else {
        setOpSuccess({
          title: `Applied ${label}`,
          detail: operationText || `${result.applied_count} preprocessing step(s)`,
          meta: summary,
        })
        setOpMessage('')
        notify(`Applied ${result.applied_count} change(s)${skippedCount ? `; ${skippedCount} skipped` : ''}; saved ${version ? `v${version.version_number ?? '—'} (${version.name})` : 'working changes'}.`)
      }
      log(`Batch result: ${result.applied_count} applied, ${failedCount} failed, ${skippedCount} skipped, saved ${versionText}.`)
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      const msg = errMsg(reason, 'Could not apply the recommended changes.')
      setOpError(msg)
      log(`Apply failed: ${msg}`)
      setHistory((prev) => [{ id: crypto.randomUUID(), action: 'Apply recommended failed', status: 'failed' as const, timestamp: new Date().toLocaleString(), details: msg }, ...prev].slice(0, 50))
    } finally {
      setApplying(false)
      mutationLock.current = false
    }
  }

  async function resetSession() {
    if (appliedOps.length === 0 && undoneOps.length === 0) { setOpMessage('Session is already at original dataset state.'); return }
    if (mutationLock.current) return
    if (!window.confirm('Reset the current preprocessing session to the original dataset state? Applied/undone operations will be cleared. Saved dataset versions will not be changed.')) return
    mutationLock.current = true
    setOpSuccess(null)
    setAppliedOps([]); setUndoneOps([]); setSessionPreview(null); setSavedVersion(null); setVersionName('')
    const entry: HistoryEntry = { id: crypto.randomUUID(), action: 'Session reset to original dataset', status: 'info', timestamp: new Date().toLocaleString(), details: 'Working session cleared; original dataset unchanged.' }
    setHistory((h) => [entry, ...h].slice(0, 50))
    setOpMessage('Preprocessing session reset to original dataset state.')
    if (datasetId) {
      try {
        await resetPreprocessingSession(token, datasetId)
        await Promise.all([loadSessionPreview(datasetId), loadProfile(datasetId)])
      } catch (reason) {
        if (!(reason instanceof ApiError && reason.status === 401)) log(`Could not reset server session: ${errMsg(reason,'unknown error')}`)
      } finally {
        mutationLock.current = false
      }
    } else {
      mutationLock.current = false
    }
  }

  async function saveVersion() {
    if (!datasetId || appliedOps.length === 0 || mutationLock.current) return
    if (!window.confirm(`Save a new processed dataset version with ${appliedOps.length} step(s)? The original dataset and existing versions will not be changed.`)) return
    mutationLock.current = true
    setSavingVersion(true); setOpError(''); setOpMessage(''); setOpSuccess(null)
    log(`Saving processed version with ${appliedOps.length} applied step(s)`)
    try {
      const result = await savePreprocessedVersion(token, { dataset_id: datasetId, name: versionName.trim() || undefined, steps: appliedOps })
      setSavedVersion(result)
      setActiveVersionId(result.id)
      setOpMessage(`Saved ${result.name} (v${result.version_number ?? '?'}) as a new dataset version.`)
      setHistory((h) => [{ id: crypto.randomUUID(), action: 'Version saved', status: ('saved' as const), timestamp: new Date().toLocaleString(), details: `${result.name} (v${result.version_number ?? '—'})`, rowsAfter: result.row_count, colsAfter: result.column_count }, ...h].slice(0, 50))
      log(`Saved processed version: ${result.name}`)
      setVersionName('')
      await loadVersions(datasetId)
      notify(`Saved processed version ${result.name} (v${result.version_number ?? '—'}).`)
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      const msg = errMsg(reason, 'Could not save processed dataset version.')
      setOpError(msg); log(`Save failed: ${msg}`)
      setHistory((h) => [{ id: crypto.randomUUID(), action: 'Save failed', status: ('failed' as const), timestamp: new Date().toLocaleString(), details: msg }, ...h].slice(0, 50))
    } finally { setSavingVersion(false); mutationLock.current = false }
  }

  async function restoreVersion(version: PreprocessedDatasetRecord) {
    if (mutationLock.current) return
    if (version.is_active) { setOpMessage(`${version.name} (v${version.version_number ?? '—'}) is already the active version.`); return }
    if (!window.confirm(`Activate ${version.name} (v${version.version_number ?? '—'}) as the dataset's current version? No new version or file will be created; existing versions and the original dataset stay unchanged.`)) return
    mutationLock.current = true
    setRestoringVersionId(version.id); setOpError(''); setOpMessage(''); setOpSuccess(null)
    try {
      const result = await restorePreprocessedVersion(token, version.id, { version_id: version.id, notes: `Restored ${version.name}` })
      await loadVersions(result.source_dataset_id)
      setActiveVersionId(result.id)
      setOpSuccess({
        title: `Activated ${result.name}`,
        detail: `Version v${result.version_number ?? '—'} is now the active dataset version.`,
        meta: `No new version or file was created · ${result.row_count.toLocaleString()} rows · ${result.column_count} columns · Original dataset preserved`,
      })
      setHistory((h) => [{ id: crypto.randomUUID(), action: 'Version activated (restore)', status: ('saved' as const), timestamp: new Date().toLocaleString(), details: `${result.name} (v${result.version_number ?? '—'}) is now active.`, rowsAfter: result.row_count, colsAfter: result.column_count }, ...h].slice(0, 50))
      notify(`Restored ${result.name} (v${result.version_number ?? '—'}) as the active version. No duplicate was created.`)
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      const msg = errMsg(reason, 'Could not restore processed version.')
      setOpError(msg)
      setHistory((h) => [{ id: crypto.randomUUID(), action: 'Restore failed', status: ('failed' as const), timestamp: new Date().toLocaleString(), details: msg }, ...h].slice(0, 50))
    } finally { setRestoringVersionId(null); mutationLock.current = false }
  }

  async function rollbackVersion() {
    if (!datasetId || mutationLock.current) return
    const activeIndex = versions.findIndex((version) => version.id === activeVersionId)
    if (activeIndex < 0) { setOpError('No active version is selected. Restore a version first.'); return }
    if (activeIndex >= versions.length - 1) { setOpError('No earlier saved version is available to roll back to.'); return }
    const target = versions[activeIndex + 1]
    if (!window.confirm(`Roll back the active dataset to ${target.name} (v${target.version_number ?? '—'})? Later versions stay in history and the original dataset is preserved.`)) return
    mutationLock.current = true
    setRollingBack(true); setOpError(''); setOpMessage(''); setOpSuccess(null)
    try {
      const result = await rollbackPreprocessedVersion(token, datasetId, { target_version_id: target.id, notes: `Rolled back to ${target.name}` })
      await loadVersions(datasetId)
      setActiveVersionId(result.id)
      setOpSuccess({
        title: `Rolled back to ${result.name}`,
        detail: `Version v${result.version_number ?? '—'} is now active.`,
        meta: `Later versions remain in history · ${result.row_count.toLocaleString()} rows · ${result.column_count} columns · Original dataset preserved`,
      })
      setHistory((h) => [{ id: crypto.randomUUID(), action: 'Rollback completed', status: ('saved' as const), timestamp: new Date().toLocaleString(), details: `Active version is now ${result.name} (v${result.version_number ?? '—'}).`, rowsAfter: result.row_count, colsAfter: result.column_count }, ...h].slice(0, 50))
      notify(`Rolled back to ${result.name} (v${result.version_number ?? '—'}).`)
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      const msg = errMsg(reason, 'Could not roll back the active version.')
      setOpError(msg)
      setHistory((h) => [{ id: crypto.randomUUID(), action: 'Rollback failed', status: ('failed' as const), timestamp: new Date().toLocaleString(), details: msg }, ...h].slice(0, 50))
    } finally { setRollingBack(false); mutationLock.current = false }
  }

  async function loadSession(id: string) {
    try {
      const s = await getPreprocessingSession(token, id)
      const applied = Array.isArray(s.operations)
        ? s.operations.filter((o: any) => o.status === 'applied' || o.status === 'reapplied')
            .sort((a: any, b: any) => a.order_index - b.order_index)
            .map((o: any) => ({ operation: o.operation, column: o.column, parameters: o.parameters || {}, step_id: o.step_id }))
        : []
      const undone = Array.isArray(s.operations)
        ? s.operations.filter((o: any) => o.status === 'undone')
            .sort((a: any, b: any) => a.order_index - b.order_index)
            .map((o: any) => ({ operation: o.operation, column: o.column, parameters: o.parameters || {}, step_id: o.step_id }))
        : []
      setAppliedOps(applied)
      setUndoneOps(undone)
      const mapped = (Array.isArray(s.history) ? s.history : []).map((h: Record<string, unknown>) => ({
        id: String(h.id || crypto.randomUUID()),
        action: String(h.action || 'History event'),
        operation: h.operation ? String(h.operation) : undefined,
        columns: h.columns ? String(h.columns) : undefined,
        details: h.details ? String(h.details) : undefined,
        status: (['applied','undone','saved','failed','reapplied','info'].includes(String(h.status)) ? String(h.status) : 'info') as HistoryEntry['status'],
        timestamp: String(h.timestamp || ''),
        rowsBefore: typeof h.rowsBefore === 'number' ? h.rowsBefore : undefined,
        rowsAfter: typeof h.rowsAfter === 'number' ? h.rowsAfter : undefined,
        colsBefore: typeof h.colsBefore === 'number' ? h.colsBefore : undefined,
        colsAfter: typeof h.colsAfter === 'number' ? h.colsAfter : undefined,
      })) as HistoryEntry[]
      setHistory(mapped)
      await loadSessionPreview(id)
      log('Loaded server-side preprocessing session.')
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      log(`Could not load session: ${errMsg(reason, 'unknown error')}`)
    } finally {
      sessionHydratedRef.current = true
    }
  }

  async function loadSessionPreview(id: string) {
    if (!id) return
    setPreviewLoading(true)
    try {
      const result = await getSessionPreview(token, id)
      setSessionPreview(result)
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      log(`Could not load session preview: ${errMsg(reason, 'unknown error')}`)
    } finally { setPreviewLoading(false) }
  }

  async function loadProfile(id: string, signal?: AbortSignal) {
    setProfileLoading(true); setProfileError(''); setProfile(null)
    try {
      const result = await getSessionProfile(token, id, signal)
      setProfile(result)
      const names = new Set(result.columns.map((column) => column.name))
      const firstCol = result.columns[0]?.name ?? ''
      const missingCandidates = result.columns.filter((c) => c.missing_count > 0).map((c) => c.name)
      setMissingColumn((cur) => (missingCandidates.includes(cur) ? cur : (missingCandidates[0] ?? '')))
      const numericCandidates = result.columns.filter(isScalableColumn).map((c) => c.name)
      setOutlierColumns((cur) => {
        const kept = cur.filter((column) => numericCandidates.includes(column))
        return kept.length ? kept : (numericCandidates[0] ? [numericCandidates[0]] : [])
      })
      setScaleColumn((cur) => {
        const kept = cur.filter((column) => numericCandidates.includes(column))
        return kept.length ? kept : (numericCandidates[0] ? [numericCandidates[0]] : [])
      })
      const categoricalCandidates = result.columns.filter(isEncodableColumn).map((c) => c.name)
      setEncodeColumn((cur) => {
        const kept = cur.filter((column) => categoricalCandidates.includes(column))
        return kept.length ? kept : (categoricalCandidates[0] ? [categoricalCandidates[0]] : [])
      })
      setEncodeHighCardAck(false)
      setConvertColumn((cur) => (names.has(cur) ? cur : firstCol))
      setDuplicateColumns((cur) => cur.filter((column) => names.has(column)))
      setCleanColumns((cur) => {
        const kept = cur.filter((column) => names.has(column))
        return kept.length ? kept : (firstCol ? [firstCol] : [])
      })
    } catch (reason) {
      if (signal?.aborted) return
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      setProfileError(errMsg(reason, 'Could not profile this dataset.'))
    } finally { if (!signal?.aborted) setProfileLoading(false) }
  }

  useEffect(() => {
    if (!datasetId) { setProfile(null); setVersions([]); setAppliedOps([]); setUndoneOps([]); setHistory([]); setSessionPreview(null); setActiveVersionId(null); return }
    const controller = new AbortController()
    sessionHydratedRef.current = false
    setMissing(null); setDuplicates(null); setOutlierResult(null); setOpMessage(''); setOpError(''); setJobLog([]); setSavedVersion(null); setSessionPreview(null); setOpSuccess(null); setActiveVersionId(null)
    void loadProfile(datasetId, controller.signal)
    void loadVersions(datasetId)
    void loadSession(datasetId)
    return () => { controller.abort(); sessionHydratedRef.current = false }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [datasetId, token])

  async function runOp(name: string, fn: () => Promise<string>) {
    setOpLoading(true); setOpError(''); setOpMessage('')
    log(`Started: ${name}`)
    try {
      const msg = await fn()
      setOpMessage(msg); log(`Completed: ${name} — ${msg}`)
      if (datasetId) await loadProfile(datasetId)
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      const msg = errMsg(reason, `${name} failed.`)
      setOpError(msg); log(`Failed: ${name} — ${msg}`)
    } finally { setOpLoading(false) }
  }

  const dataset = datasets.find((item) => item.id === datasetId) ?? null
  const columnNames = profile?.columns.map((c) => c.name) ?? []
  const numericColumns = profile?.columns.filter((c) => c.semantic_type === 'numerical').map((c) => c.name) ?? []
  const categoricalColumns = profile?.columns.filter((c) => c.semantic_type === 'categorical' || c.semantic_type === 'boolean').map((c) => c.name) ?? []
  const activeVersion = versions.find((version) => version.id === activeVersionId) ?? null
  const activeVersionIndex = versions.findIndex((version) => version.id === activeVersionId)
  const canRollback = activeVersionIndex >= 0 && activeVersionIndex < versions.length - 1
  const recommendedSteps = profile ? collectRecommendedSteps(profile, selectedIssueKeys) : []
  const actionBusy = opLoading || applying || savingVersion || rollingBack || restoringVersionId !== null

  async function analyzeMissing() {
    if (!datasetId) return
    setOpLoading(true); setOpError(''); setOpMessage('')
    try {
      const result = await getPreprocessingMissing(token, datasetId)
      setMissing(result); setOpMessage(`Missing-value analysis loaded for ${result.columns.length} columns.`); log('Loaded missing-value analysis.')
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      setOpError(errMsg(reason, 'Could not analyze missing values.'))
    } finally { setOpLoading(false) }
  }

  async function analyzeDuplicates() {
    if (!datasetId) return
    setOpLoading(true); setOpError(''); setOpMessage('')
    try {
      const result = await getPreprocessingDuplicates(token, datasetId)
      setDuplicates(result); setOpMessage(`Duplicate analysis loaded: ${result.duplicate_rows} duplicate rows.`); log('Loaded duplicate analysis.')
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpiredRef.current(reason); return }
      setOpError(errMsg(reason, 'Could not analyze duplicates.'))
    } finally { setOpLoading(false) }
  }

  return (
    <>
      <div className="page-heading">
        <div>
          <div className="eyebrow"><span className="live-dot" /> DATA PREPARATION</div>
          <h1>Preprocessing<span className="heading-period">.</span></h1>
          <p className="page-subtitle">Profile data quality, configure preprocessing steps, and preview results before applying changes. Original datasets are never overwritten.</p>
        </div>
        <span className="demo-badge">PREPROCESSING</span>
      </div>

      <section className="workspace-panel preprocessing-panel">
        <div className="panel-title">
          <div>
            <h2>Preprocessing workspace</h2>
            <p>Select a dataset, choose automatic or manual mode, and run preprocessing operations through the backend.</p>
          </div>
          {dataset && <span className={`status-pill ${activeVersion ? 'status-pill-active' : ''}`}>{activeVersion ? `Active: v${activeVersion.version_number ?? '—'}` : 'Original CSV'}</span>}
        </div>

        {datasetState === 'loading' && <div className="upload-loading" role="status">Loading your datasets…</div>}
        {datasetState === 'error' && <div className="inline-alert" role="alert">{datasetError ?? 'Could not load datasets.'} <button className="text-action" onClick={onRetry}>Retry</button></div>}
        {datasetState === 'ready' && datasets.length === 0 && (
          <div className="empty-state">
            <span className="empty-state-icon" aria-hidden="true">⌗</span>
            <h3>No datasets available</h3>
            <p>Upload a dataset first. Preprocessing runs on your own uploaded CSV files.</p>
            <button className="primary-button" onClick={() => onNavigate('Datasets')}>Go to Datasets</button>
          </div>
        )}

        {datasetState === 'ready' && datasets.length > 0 && (
          <>
            <div className="panel-toolbar preprocessing-toolbar">
              <label className="form-field dataset-select-field">
                Dataset
                <select value={datasetId} onChange={(event) => setDatasetId(event.target.value)}>
                  {datasets.map((item) => <option key={item.id} value={item.id}>{item.name} · {item.rowCount} rows · {item.columnCount} columns</option>)}
                </select>
              </label>
              <div className="preprocessing-toolbar-actions">
                <button className="secondary-button" title="Undo the most recent applied operation" onClick={undoStep} disabled={appliedOps.length === 0}>Undo ({appliedOps.length})</button>
                <button className="secondary-button" title="Redo a previously undone operation" onClick={redoStep} disabled={undoneOps.length === 0}>Redo ({undoneOps.length})</button>
                <button className="secondary-button danger-button" title="Reset working session to original dataset state" onClick={() => void resetSession()} disabled={appliedOps.length === 0 && undoneOps.length === 0}>Reset session</button>
                <button className="secondary-button" onClick={() => datasetId && void loadProfile(datasetId)} disabled={profileLoading || !datasetId}>Refresh profile</button>
                <span className="count-badge">{datasets.length} datasets</span>
              </div>
            </div>

            <div className="choice-row">
              <label className={`choice-card ${mode === 'automatic' ? 'selected' : ''}`}>
                <input type="radio" name="preprocessing-mode" value="automatic" checked={mode === 'automatic'} onChange={() => setMode('automatic')} />
                <span><strong>Automatic mode</strong><small>Profile the dataset and review recommended fixes before applying operations.</small></span>
              </label>
              <label className={`choice-card ${mode === 'manual' ? 'selected' : ''}`}>
                <input type="radio" name="preprocessing-mode" value="manual" checked={mode === 'manual'} onChange={() => setMode('manual')} />
                <span><strong>Manual mode</strong><small>Choose a preprocessing operation, configure it, and run it against the selected dataset.</small></span>
              </label>
            </div>

            {profileLoading && <div className="upload-loading" role="status">Profiling the current working dataset…</div>}
            {profileError && <div className="inline-alert" role="alert">{profileError}</div>}
            {opError && <div className="inline-alert" role="alert">{opError}</div>}
            {opSuccess && (
              <div className="inline-alert success-alert" role="status">
                <div><strong>{opSuccess.title}</strong><span>{opSuccess.detail}</span>{opSuccess.meta && <small>{opSuccess.meta}</small>}</div>
              </div>
            )}
            {opMessage && <div className="upload-loading" role="status">{opMessage}</div>}

            {!profileLoading && profile && (
              <>
                <div className="metric-grid">
                  <Metric label="ROWS" value={profile.row_count.toLocaleString()} />
                  <Metric label="MISSING" value={`${profile.missing_percentage.toFixed(1)}%`} />
                  <Metric label="DUPLICATES" value={`${profile.duplicate_percentage.toFixed(1)}%`} />
                </div>

                {mode === 'automatic' ? (
                  <AutomaticPanel
                    profile={profile}
                    selectedIssueKeys={selectedIssueKeys}
                    onToggleIssue={(key) => setSelectedIssueKeys((prev) => {
                      const next = new Set(prev)
                      if (next.has(key)) next.delete(key)
                      else next.add(key)
                      return next
                    })}
                    onSelectAll={() => setSelectedIssueKeys(new Set(profile.quality_issues.flatMap((issue) => (issueSteps(issue).length > 0 ? [issueKey(issue)] : []))))}
                    onClearSelection={() => setSelectedIssueKeys(new Set())}
                    onAnalyzeMissing={() => void analyzeMissing()}
                    onAnalyzeDuplicates={() => void analyzeDuplicates()}
                    missing={missing}
                    duplicates={duplicates}
                    loading={actionBusy}
                    applying={applying}
                    recommendedCount={recommendedSteps.length}
                    onApplyRecommended={() => {
                      const destructive = recommendedSteps.filter(isDestructiveStep)
                      if (destructive.length > 0) {
                        const labels = destructive.map((step) => `${step.operation}${step.column ? ` (${formatStepColumn(step.column)})` : ''}`).join(', ')
                        const confirmed = window.confirm(`These selected changes can remove rows/columns or overwrite values:\n${labels}\n\nApply them and save a new dataset version? The original dataset will stay unchanged.`)
                        if (!confirmed) return
                      }
                      void applyRecommendedSteps(recommendedSteps, 'recommended changes')
                    }}
                  />
                ) : (
                  <ManualPanel
                    profile={profile}
                    activeOp={activeOp}
                    setActiveOp={setActiveOp}
                    columnNames={columnNames}
                    numericColumns={numericColumns}
                    categoricalColumns={categoricalColumns}
                    loading={opLoading}
                    missingColumn={missingColumn} setMissingColumn={setMissingColumn}
                    missingStrategy={missingStrategy} setMissingStrategy={setMissingStrategy}
                    outlierColumns={outlierColumns} setOutlierColumns={setOutlierColumns}
                    outlierMethod={outlierMethod} setOutlierMethod={setOutlierMethod}
                    outlierHandling={outlierHandling} setOutlierHandling={setOutlierHandling}
                    outlierResult={outlierResult}
                    encodeColumn={encodeColumn} setEncodeColumn={(next) => { setEncodeColumn(next); setEncodeHighCardAck(false) }}
                    encodeType={encodeType} setEncodeType={(next) => { setEncodeType(next); setEncodeHighCardAck(false) }}
                    encodeHighCardAck={encodeHighCardAck} setEncodeHighCardAck={setEncodeHighCardAck}
                    onSkipHighCardColumns={() => { setEncodeColumn((current) => current.filter((name) => (profile?.columns.find((c) => c.name === name)?.unique_count ?? 0) <= 20)); setEncodeHighCardAck(false) }}
                    onUseLabelEncoding={() => { setEncodeType('label'); setEncodeHighCardAck(false) }}
                    scaleColumn={scaleColumn} setScaleColumn={setScaleColumn}
                    scaleType={scaleType} setScaleType={setScaleType}
                    convertColumn={convertColumn} setConvertColumn={setConvertColumn}
                    convertType={convertType} setConvertType={setConvertType}
                    duplicateColumns={duplicateColumns} setDuplicateColumns={setDuplicateColumns}
                    cleanOp={cleanOp} setCleanOp={setCleanOp}
                    cleanColumns={cleanColumns} setCleanColumns={setCleanColumns}
                    onAnalyzeMissing={() => void analyzeMissing()}
                    onAnalyzeDuplicates={() => void analyzeDuplicates()}
                    missing={missing} duplicates={duplicates}
                    onApplyMissing={() => { void applyStep({ operation: 'impute_missing', column: missingColumn, parameters: { strategy: missingStrategy } }); log(`Applying missing-value step for ${missingColumn} (${missingStrategy}).`) }}
                    onRemoveDuplicates={() => { const parameters: Record<string, unknown> = { keep: 'first' }; if (duplicateColumns.length) parameters.subset = duplicateColumns; void applyStep({ operation: 'remove_duplicates', parameters }); log(`Applying remove-duplicates step${duplicateColumns.length ? ` comparing ${duplicateColumns.join(', ')}` : ' across all columns'}.`) }}
                    onDetectOutliers={() => void runOp('Detect outliers', async () => {
                      const columns = outlierColumns.length ? outlierColumns : numericColumns.slice(0, 5)
                      if (columns.length === 0) throw new Error('No numerical columns are available for outlier analysis.')
                      const r = await applyPreprocessingOutliers(token, datasetId, { columns, method: outlierMethod, handling: outlierHandling })
                      setOutlierResult(r)
                      return `Outlier check complete for ${columns.join(', ')}. Rows before/after: ${r.row_count_before}/${r.row_count_after}.`
                    })}
                    onAddOutlierStep={() => { void applyStep({ operation: 'handle_outliers', column: outlierColumns, parameters: { method: outlierMethod, handling: outlierHandling, threshold: outlierMethod === 'iqr' ? 1.5 : 3 } }); log(`Applying outlier step for ${outlierColumns.join(', ')}.`) }}
                    onEncode={() => { void applyStep({ operation: encodeType === 'one_hot' ? 'onehot_encode' : encodeType === 'ordinal' ? 'ordinal_encode' : 'label_encode', column: encodeColumn, parameters: encodeType === 'one_hot' ? { allow_high_cardinality: encodeHighCardAck } : {} }); log(`Applying encoding step for ${encodeColumn.join(', ')}.`) }}
                    onScale={() => { void applyStep({ operation: 'scale', column: scaleColumn, parameters: { scaler_type: scaleType } }); log(`Applying scaling step for ${scaleColumn.join(', ')}.`) }}
                    onConvert={() => { void applyStep({ operation: 'convert_type', column: convertColumn, parameters: { target_type: convertType } }); log(`Applying type-conversion step for ${convertColumn}.`) }}
                    onClean={() => {
                      const opMap: Record<string,string> = { trim_whitespace: 'trim_whitespace', drop_column: 'drop_column', normalize_categorical: 'normalize_categorical', remove_constant_columns: 'remove_constant_cols' }
                      const operation = opMap[cleanOp]
                      // Drop-column is a single-column destruction: only the first
                      // selected column is used so a multi-selection cannot
                      // silently drop more than the user confirmed.
                      const column = cleanOp === 'remove_constant_columns' ? undefined : cleanOp === 'drop_column' ? cleanColumns[0] : cleanColumns
                      void applyStep({ operation, column, parameters: {} })
                      log(`Applying cleaning step (${cleanOp})${column ? ` on ${Array.isArray(column) ? column.join(', ') : column}` : ''}.`)
                    }}
                  />
                )}

                <div className="results-panel">
                  <div className="panel-title">
                    <div><h2>Column profile</h2><p>Profile details for the current working dataset. Use this to decide which preprocessing steps to run.</p></div>
                    <span className="count-badge">{profile.columns.length} columns</span>
                  </div>
                  <div className="table-scroll">
                    <table className="data-table">
                      <thead><tr><th>Column</th><th>Type</th><th>Semantic</th><th>Missing</th><th>Unique</th><th>Flags</th></tr></thead>
                      <tbody>
                        {profile.columns.map((column) => (
                          <tr key={column.name}>
                            <td><strong>{column.name}</strong></td>
                            <td>{column.dtype}</td>
                            <td>{column.semantic_type}</td>
                            <td>{column.missing_count} ({column.missing_percentage.toFixed(1)}%)</td>
                            <td>{column.unique_count}</td>
                            <td>{[column.constant ? 'constant' : '', column.identifier_candidate ? 'identifier' : '', column.target_candidate ? 'target candidate' : ''].filter(Boolean).join(', ') || '—'}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>

                <div className="results-panel">
                  <div className="panel-title">
                    <div><h2>Working recipe & before/after preview</h2><p>Apply, undo, redo operations through the backend. Preview reflects the current working state. The original dataset is never modified.</p></div>
                    <div className="table-actions">
                      <button className="secondary-button" onClick={undoStep} disabled={appliedOps.length === 0}>Undo</button>
                      <button className="secondary-button" onClick={redoStep} disabled={undoneOps.length === 0}>Redo</button>
                      <button className="secondary-button" onClick={() => void runPreview()} disabled={previewLoading || !datasetId}>Refresh preview</button>
                    </div>
                    <span className="count-badge">Cursor: {sessionPreview?.cursor_index ?? -1} · Applied: {sessionPreview?.applied_count ?? appliedOps.length}</span>
                  </div>
                  {appliedOps.length === 0 && undoneOps.length === 0 ? <p className="muted-note">No operations applied in the working session. Add steps in manual/automatic mode above.</p> : (
                    <div className="activity-list">
                      {appliedOps.map((s, i) => (
                        <div className="activity-row" key={`${s.operation}-${i}`}>
                          <span className="activity-icon" aria-hidden="true">{i + 1}</span>
                          <div><strong>{s.operation}</strong><small>{s.column ? `Column: ${Array.isArray(s.column) ? s.column.join(', ') : s.column}` : 'Dataset-wide'} {Object.keys(s.parameters || {}).length ? `· ${JSON.stringify(s.parameters)}` : ''}</small></div>
                        </div>
                      ))}
                      {undoneOps.length > 0 && (
                        <div className="activity-row" style={{ opacity: 0.6 }}>
                          <span className="activity-icon" aria-hidden="true">↩</span>
                          <div><strong>Undone (buffer)</strong><small>{undoneOps.length} operation(s) available for redo.</small></div>
                        </div>
                      )}
                    </div>
                  )}
                  {previewLoading && <div className="upload-loading" role="status">Calculating transformation preview…</div>}
                  {sessionPreview && (
                    <div style={{ marginTop: 14 }}>
                      <div className="metric-grid" style={{ marginBottom: 12 }}>
                        <Metric label="WORKING ROWS" value={String(sessionPreview.working_row_count)} />
                        <Metric label="WORKING COLUMNS" value={String(sessionPreview.working_column_count)} />
                        <Metric label="CURSOR INDEX" value={String(sessionPreview.cursor_index)} />
                        <Metric label="APPLIED OPS" value={String(sessionPreview.applied_count)} />
                      </div>
                      {sessionPreview.preview_rows.length > 0 && (
                        <div className="table-scroll">
                          <table className="data-table">
                            <thead><tr>{sessionPreview.columns.map((c) => <th key={c.name}>{c.name} <small style={{ fontWeight: 400, opacity: 0.7 }}>({c.data_type})</small></th>)}</tr></thead>
                            <tbody>{sessionPreview.preview_rows.map((row, rIdx) => (
                              <tr key={rIdx}>{sessionPreview.columns.map((c) => <td key={c.name}>{row[c.name] !== undefined && row[c.name] !== null ? String(row[c.name]) : <span style={{ opacity: 0.5 }}>null</span>}</td>)}</tr>
                            ))}</tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  )}
                  <div className="preprocessing-actions" style={{ marginTop: 16 }}>
                    <div className="preprocessing-config-grid" style={{ flex: 1, margin: 0 }}>
                      <label className="form-field">Version name (optional)<input value={versionName} onChange={(e) => setVersionName(e.target.value)} placeholder={dataset ? `${dataset.name.replace(/\.csv$/i,'')}_preprocessed_vN.csv` : 'processed_version.csv'} /></label>
                    </div>
                    <button className="secondary-button danger-button" onClick={() => void resetSession()} disabled={appliedOps.length === 0 && undoneOps.length === 0}>Reset session</button>
                    <button className="primary-button" onClick={() => void saveVersion()} disabled={savingVersion || appliedOps.length === 0 || !datasetId}>{savingVersion ? 'Saving…' : 'Save processed version'}</button>
                  </div>
                  {savedVersion && <div className="inline-alert" role="status" style={{ marginTop: 12 }}>Saved <strong>{savedVersion.name}</strong> (v{savedVersion.version_number ?? '—'}) · {savedVersion.row_count} rows · {savedVersion.column_count} columns. Open Datasets to inspect versions.</div>}
                </div>

                <div className="results-panel">
                  <div className="panel-title">
                    <div><h2>Preprocessing operation history</h2><p>Audit trail of operations applied, undone, previewed, and versions saved in this session.</p></div>
                    <span className="count-badge">{history.length} entries</span>
                  </div>
                  {history.length === 0 ? <p className="muted-note">No operation history recorded yet for this session.</p> : (
                    <div className="activity-list">
                      {history.map((item) => (
                        <div className="activity-row" key={item.id}>
                          <span className="activity-icon" aria-hidden="true">{item.status === 'undone' ? '↩' : item.status === 'applied' ? '✓' : item.status === 'saved' ? '★' : '•'}</span>
                          <div>
                            <strong>{item.action}{item.operation ? `: ${item.operation}` : ''}</strong>
                            <small>{item.columns ? `Column(s): ${item.columns} · ` : ''}{item.details || ''}{item.rowsBefore !== undefined ? ` · Rows: ${item.rowsBefore}→${item.rowsAfter}` : ''}</small>
                          </div>
                          <span className={`status-pill ${item.status === 'undone' ? 'muted-pill' : item.status === 'failed' ? 'danger-pill' : ''}`}>{item.status} · {item.timestamp}</span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>

                <div className="results-panel">
                  <div className="panel-title">
                    <div><h2>Saved processed versions</h2><p>Every version is tied to this original dataset. Restore activates an existing version in place (no duplicate row or file); rollback moves the active pointer to the previous saved version while keeping later versions as history.</p></div>
                    <div className="table-actions">
                      <span className="count-badge">{versionsLoading ? '…' : versions.length}</span>
                      <button className="secondary-button" onClick={() => void rollbackVersion()} disabled={!canRollback || actionBusy}>{rollingBack ? 'Rolling back…' : 'Roll back one version'}</button>
                    </div>
                  </div>
                  {activeVersion && (
                    <div className="inline-alert" role="status">
                      Active dataset version: <strong>{activeVersion.name}</strong> (v{activeVersion.version_number ?? '—'}) · {activeVersion.row_count.toLocaleString()} rows · {activeVersion.column_count} columns. The original CSV is preserved.
                    </div>
                  )}
                  {versionsLoading ? <p className="muted-note">Loading versions…</p> : versions.length === 0 ? <p className="muted-note">No processed versions saved yet. Apply recommended changes or save the working session to create one.</p> : (
                    <div className="table-scroll"><table className="data-table"><thead><tr><th>Version</th><th>Status</th><th>Rows</th><th>Columns</th><th>Created</th><th>Operations</th><th>Actions</th></tr></thead><tbody>
                      {versions.map((v) => {
                        const isActive = v.id === activeVersionId || v.is_active
                        const stepCount = Array.isArray(v.preprocessing_config?.steps) ? v.preprocessing_config.steps.length : 0
                        return (
                          <tr key={v.id}>
                            <td><strong>{v.name}</strong><small className="parent-note">v{v.version_number ?? '—'}</small></td>
                            <td>
                              {isActive ? <span className="status-pill status-pill-active">Active</span> : <span className="status-pill muted-pill">History</span>}
                              {v.is_latest && <small className="parent-note">Latest saved</small>}
                            </td>
                            <td>{v.row_count.toLocaleString()}</td>
                            <td>{v.column_count}</td>
                            <td>{new Date(v.created_at).toLocaleString()}</td>
                            <td>{stepCount}</td>
                            <td><div className="table-actions">
                              <button className="text-action" onClick={() => setSelectedVersionDetail(selectedVersionDetail?.id === v.id ? null : v)}>{selectedVersionDetail?.id === v.id ? 'Hide details' : 'Inspect'}</button>
                              <button className="secondary-button" onClick={() => void restoreVersion(v)} disabled={actionBusy || isActive} title="Activate this existing version without creating a duplicate">
                                {restoringVersionId === v.id ? 'Restoring…' : isActive ? 'Active' : 'Restore'}
                              </button>
                            </div></td>
                          </tr>
                        )
                      })}
                    </tbody></table></div>
                  )}
                  {selectedVersionDetail && (
                    <div className="workspace-panel preprocessing-config" style={{ marginTop: 14 }}>
                      <div className="panel-title">
                        <div><h3>Version detail: {selectedVersionDetail.name}</h3><p>Fitted configuration and recorded operation history.</p></div>
                        <span className="count-badge">v{selectedVersionDetail.version_number ?? '—'}</span>
                      </div>
                      <div className="metric-grid" style={{ marginBottom: 12 }}>
                        <Metric label="FILE SIZE" value={`${(selectedVersionDetail.file_size / 1024).toFixed(1)} KB`} />
                        <Metric label="ROWS" value={selectedVersionDetail.row_count.toLocaleString()} />
                        <Metric label="COLUMNS" value={String(selectedVersionDetail.column_count)} />
                        <Metric label="ORIGINAL SOURCE" value={selectedVersionDetail.preprocessing_config?.source_dataset_name || 'source'} />
                      </div>
                      <h4>Applied steps history:</h4>
                      {Array.isArray(selectedVersionDetail.preprocessing_config?.steps) && selectedVersionDetail.preprocessing_config.steps.length > 0 ? (
                        <div className="activity-list">{selectedVersionDetail.preprocessing_config.steps.map((s, idx) => (
                          <div className="activity-row" key={idx}>
                            <span className="activity-icon" aria-hidden="true">{idx + 1}</span>
                            <div><strong>{s.operation}</strong><small>{s.column ? `Column: ${Array.isArray(s.column) ? s.column.join(', ') : s.column}` : 'Dataset-wide'} {Object.keys(s.parameters || {}).length ? `· ${JSON.stringify(s.parameters)}` : ''}</small></div>
                          </div>
                        ))}</div>
                      ) : <p className="muted-note">No step records in configuration.</p>}
                    </div>
                  )}
                </div>

                <div className="results-panel">
                  <div className="panel-title">
                    <div><h2>Job status</h2><p>Recent preprocessing actions in this workspace session.</p></div>
                    <span className={`status-pill ${opLoading || savingVersion ? '' : 'muted-pill'}`}>{opLoading || savingVersion ? 'Running' : 'Idle'}</span>
                  </div>
                  {jobLog.length === 0 ? <p className="muted-note">No preprocessing actions run yet.</p> : (
                    <div className="activity-list">
                      {jobLog.map((entry, i) => (
                        <div className="activity-row" key={`${i}-${entry}`}><span className="activity-icon" aria-hidden="true">◷</span><div><strong>{entry}</strong><small>Frontend-triggered backend request</small></div></div>
                      ))}
                    </div>
                  )}
                  <p className="muted-note" style={{ marginTop: 12 }}>Save uses the backend to execute configured steps and persist a new preprocessed dataset version/file. Original dataset remains unchanged.</p>
                </div>
              </>
            )}
          </>
        )}
      </section>
    </>
  )
}

type AutomaticPanelProps = {
  profile: PreprocessingProfile
  selectedIssueKeys: Set<string>
  onToggleIssue: (key: string) => void
  onSelectAll: () => void
  onClearSelection: () => void
  onAnalyzeMissing: () => void
  onAnalyzeDuplicates: () => void
  missing: MissingValueAnalysis | null
  duplicates: DuplicateAnalysis | null
  loading: boolean
  applying: boolean
  recommendedCount: number
  onApplyRecommended: () => void
}

function issueInfo(issue: PreprocessingProfile['quality_issues'][number]) {
  const code = (issue.code || '').toLowerCase()
  if (code.includes('all_missing')) return { meaning: 'The column contains no usable values at all.', ml: 'Empty columns contribute no signal and can confuse models or preprocessing.', solution: 'Drop empty columns before applying other preprocessing steps.', loss: 'Dropping the column removes it permanently from the working dataset.' }
  if (code.includes('missing')) return { meaning: 'Some cells have no value.', ml: 'Missing values can break or bias training and cause inconsistent preprocessing.', solution: 'Impute values or drop rows/columns based on the column type and missingness.', loss: 'Dropping rows/columns removes data. Imputation changes values.' }
  if (code.includes('duplicate')) return { meaning: 'Two or more rows are identical.', ml: 'Duplicates can overweight patterns and leak information between train/test splits.', solution: 'Remove duplicate rows while keeping the first occurrence.', loss: 'Removing rows deletes repeated records.' }
  if (code.includes('identifier')) return { meaning: 'A column behaves like a row identifier.', ml: 'Identifiers do not generalize and can cause memorization/leakage.', solution: 'Exclude or drop the identifier column before training.', loss: 'Dropping the column removes it permanently from the working dataset.' }
  if (code.includes('constant') || code.includes('all_missing')) return { meaning: 'The column has no useful variation.', ml: 'Constant/empty columns add no signal and can confuse some models/encoders.', solution: 'Drop the column from the working dataset.', loss: 'Dropping the column removes it permanently from the working dataset.' }
  if (code.includes('outlier')) return { meaning: 'Values are far outside the normal range.', ml: 'Outliers can skew scaling and some model fits.', solution: 'Cap, remove, or replace outliers after review.', loss: 'Removing/capping changes values and may discard real extremes.' }
  if (code.includes('high_cardinality') || code.includes('cardinality')) return { meaning: 'A categorical column has many distinct values.', ml: 'One-hot encoding can create too many columns and make training slow or sparse.', solution: 'Use label/ordinal encoding, group rare values, or confirm one-hot only when needed.', loss: 'One-hot can greatly increase dataset width; no rows are removed.' }
  return { meaning: issue.description || 'A data-quality issue was detected by profiling.', ml: 'It may reduce model quality or cause preprocessing/training errors.', solution: issue.recommended_action || 'Review manually and apply an appropriate preprocessing step.', loss: 'Some fixes can change or remove data. Review before applying.' }
}

function AutomaticPanel({ profile, selectedIssueKeys, onToggleIssue, onSelectAll, onClearSelection, onAnalyzeMissing, onAnalyzeDuplicates, missing, duplicates, loading, applying, recommendedCount, onApplyRecommended }: AutomaticPanelProps) {
  const issues = profile.quality_issues
  const [infoKey, setInfoKey] = useState<string | null>(null)
  const activeInfo = infoKey ? issues.find((issue) => issueKey(issue) === infoKey) ?? null : null
  const activeInfoMeta = activeInfo ? issueInfo(activeInfo) : null
  const selectedCount = issues.filter((issue) => issueSteps(issue).length > 0 && selectedIssueKeys.has(issueKey(issue))).length
  return (
    <div className="results-panel">
      <div className="panel-title">
        <div><h2>Detected issues</h2><p>Issues and recommendations come from the current working-dataset profile. Select which recommended fixes to apply; destructive fixes require confirmation.</p></div>
        <span className="count-badge">{issues.length}</span>
      </div>
      {issues.length === 0 ? <p className="muted-note">No quality issues detected in the current dataset state.</p> : (
        <div className="issue-list">
          {issues.map((issue) => {
            const key = issueKey(issue)
            const steps = issueSteps(issue)
            const selectable = steps.length > 0
            const selected = selectedIssueKeys.has(key)
            const destructive = isDestructiveIssue(issue)
            return (
              <article className={`issue-card severity-${issue.severity} ${selected ? 'selected' : ''}`} key={key}>
                <div className="issue-card-head">
                  <div style={{ display: 'flex', gap: 10, alignItems: 'flex-start' }}>
                    <input
                      type="checkbox"
                      checked={selected}
                      disabled={!selectable}
                      onChange={() => onToggleIssue(key)}
                      aria-label={`Select ${issue.title || issue.code}`}
                      title={selectable ? 'Select this issue to apply its recommended fix' : 'No automatic fix is available; review it in Manual mode'}
                      style={{ marginTop: 4 }}
                    />
                    <div>
                      <h3>{issue.title || issue.code.replace(/_/g, ' ')}</h3>
                      <p>{issue.message}</p>
                    </div>
                  </div>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                    <button type="button" className="text-action info-action" aria-label={`Info about ${issue.title || issue.code}`} aria-expanded={infoKey === key} onClick={() => setInfoKey(infoKey === key ? null : key)}>ℹ Info</button>
                    <span className={`status-pill severity-pill-${issue.severity}`}>{issue.severity}</span>
                  </div>
                </div>
                {issue.description && <p className="issue-description">{issue.description}</p>}
                <dl className="issue-facts">
                  <div>
                    <dt>Affected columns</dt>
                    <dd>{issue.columns.length > 0 ? issue.columns.join(', ') : 'Dataset-wide'}</dd>
                  </div>
                  {typeof issue.affected_rows === 'number' && (
                    <div>
                      <dt>Affected rows</dt>
                      <dd>{issue.affected_rows.toLocaleString()}</dd>
                    </div>
                  )}
                  <div>
                    <dt>Recommended action</dt>
                    <dd>{issue.recommended_action || 'Review this issue in the manual operations panel.'}</dd>
                  </div>
                </dl>
                {selectable && (
                  <div className="issue-recommendations">
                    <strong>Recommended operations</strong>
                    <ul>
                      {steps.map((step, stepIndex) => (
                        <li key={`${key}-${stepIndex}`}>
                          <code>{step.operation}</code>
                          {formatStepColumn(step.column) ? ` on ${formatStepColumn(step.column)}` : ''}
                          {step.parameters && Object.keys(step.parameters).length > 0 ? ` — ${JSON.stringify(step.parameters)}` : ''}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                {!selectable && <p className="muted-note" style={{ marginTop: 10 }}>Manual review required: profiling found no safe automatic operation for this issue. Use Manual mode and choose a specific action after inspecting the affected columns.</p>}
                {selectable && destructive && <p className="muted-note" style={{ marginTop: 10 }}>This fix can remove or change data. You will be asked to confirm before it runs.</p>}
                {infoKey === key && activeInfo && activeInfoMeta && (
                  <div className="workspace-panel" style={{ marginTop: 12, padding: 12 }}>
                    <h4 style={{ marginTop: 0 }}>Why this issue matters</h4>
                    <p className="muted-note"><strong>What it means:</strong> {activeInfoMeta.meaning}</p>
                    <p className="muted-note"><strong>Why detected:</strong> {activeInfo.description || activeInfo.message}</p>
                    <p className="muted-note"><strong>Affected columns:</strong> {activeInfo.columns.length ? activeInfo.columns.join(', ') : 'Dataset-wide'}</p>
                    {typeof activeInfo.affected_rows === 'number' && (
                      <p className="muted-note"><strong>Affected rows:</strong> {activeInfo.affected_rows.toLocaleString()}</p>
                    )}
                    <p className="muted-note"><strong>ML impact:</strong> {activeInfoMeta.ml}</p>
                    <p className="muted-note"><strong>Recommended solution:</strong> {activeInfo.recommended_action || activeInfoMeta.solution}</p>
                    <p className="muted-note"><strong>Data loss risk:</strong> {activeInfoMeta.loss}</p>
                  </div>
                )}
              </article>
            )
          })}
        </div>
      )}

      <div className="panel-title" style={{ marginTop: 20 }}>
        <div><h2>Suggested actions</h2><p>Analyze specific problems, then apply selected recommended fixes in one backend batch. The working dataset, preview, profile, and history refresh from the real result.</p></div>
      </div>
      <div className="preprocessing-actions">
        <button className="secondary-button" onClick={onAnalyzeMissing} disabled={loading}>Analyze missing values</button>
        <button className="secondary-button" onClick={onAnalyzeDuplicates} disabled={loading}>Analyze duplicates</button>
        <button className="secondary-button" onClick={onSelectAll} disabled={loading || issues.every((issue) => issueSteps(issue).length === 0)}>Select all fixes</button>
        <button className="secondary-button" onClick={onClearSelection} disabled={loading || selectedIssueKeys.size === 0}>Deselect all</button>
        <button className="primary-button" onClick={onApplyRecommended} disabled={loading || selectedCount === 0 || recommendedCount === 0}>
          {applying ? <><span className="button-spinner" aria-hidden="true" />Applying changes…</> : `Apply selected changes${selectedCount ? ` (${selectedCount})` : ''}`}
        </button>
      </div>
      <p className="muted-note" style={{ marginTop: 8 }}>{selectedCount} of {issues.filter((issue) => issueSteps(issue).length > 0).length} selectable issue(s) selected. Only selected issues are applied.</p>
      {recommendedCount === 0 && issues.length > 0 && <p className="muted-note">No automatic fixes selected. Select a recommended issue, or use Manual mode for issues that require review.</p>}
      {missing && <p className="muted-note">Missing analysis: {missing.columns.filter((c) => c.missing_count > 0).length} column(s) with missing values out of {missing.columns.length}.</p>}
      {duplicates && <p className="muted-note">Duplicates: {duplicates.duplicate_rows} duplicate row(s) ({duplicates.duplicate_percentage.toFixed(1)}%).</p>}

      <div className="panel-title" style={{ marginTop: 20 }}>
        <div><h2>Suggested target columns</h2><p>Candidate targets based on the profile. Do not encode/scale the target as a feature.</p></div>
      </div>
      {profile.target_suggestions.length === 0 ? <p className="muted-note">No target suggestions.</p> : (
        <ul className="muted-note">{profile.target_suggestions.map((s) => <li key={s.column}><strong>{s.column}</strong> — {s.reason} ({Math.round(s.confidence * 100)}% confidence)</li>)}</ul>
      )}
    </div>
  )
}

type ManualProps = {
  profile: PreprocessingProfile
  activeOp: ManualOp
  setActiveOp: (op: ManualOp) => void
  columnNames: string[]
  numericColumns: string[]
  categoricalColumns: string[]
  loading: boolean
  missingColumn: string; setMissingColumn: (v: string) => void
  missingStrategy: string; setMissingStrategy: (v: string) => void
  outlierColumns: string[]; setOutlierColumns: (v: string[]) => void
  outlierMethod: 'iqr' | 'zscore'; setOutlierMethod: (v: 'iqr' | 'zscore') => void
  outlierHandling: 'cap' | 'remove_rows' | 'median' | 'none'; setOutlierHandling: (v: 'cap' | 'remove_rows' | 'median' | 'none') => void
  outlierResult: OutlierAnalysisResult | null
  encodeColumn: string[]; setEncodeColumn: (v: string[]) => void
  encodeType: 'one_hot' | 'label' | 'ordinal'; setEncodeType: (v: 'one_hot' | 'label' | 'ordinal') => void
  encodeHighCardAck: boolean; setEncodeHighCardAck: (v: boolean) => void
  onSkipHighCardColumns: () => void; onUseLabelEncoding: () => void
  scaleColumn: string[]; setScaleColumn: (v: string[]) => void
  scaleType: 'standard' | 'minmax' | 'robust' | 'maxabs' | 'normalize'; setScaleType: (v: 'standard' | 'minmax' | 'robust' | 'maxabs' | 'normalize') => void
  convertColumn: string; setConvertColumn: (v: string) => void
  convertType: 'integer' | 'float' | 'string' | 'boolean' | 'category' | 'datetime'; setConvertType: (v: 'integer' | 'float' | 'string' | 'boolean' | 'category' | 'datetime') => void
  duplicateColumns: string[]; setDuplicateColumns: (v: string[]) => void
  cleanOp: 'trim_whitespace' | 'drop_column' | 'normalize_categorical' | 'remove_constant_columns'; setCleanOp: (v: 'trim_whitespace' | 'drop_column' | 'normalize_categorical' | 'remove_constant_columns') => void
  cleanColumns: string[]; setCleanColumns: (v: string[]) => void
  onAnalyzeMissing: () => void; onAnalyzeDuplicates: () => void
  missing: MissingValueAnalysis | null; duplicates: DuplicateAnalysis | null
  onApplyMissing: () => void; onRemoveDuplicates: () => void; onDetectOutliers: () => void; onAddOutlierStep: () => void
  onEncode: () => void; onScale: () => void; onConvert: () => void; onClean: () => void
}

type ColumnOption = {
  name: string
  meta?: string
  disabled?: boolean
  reason?: string
}

function ColumnPicker({ label, options, selected, onChange, multiple = true, emptyMessage = 'No suitable columns available for this operation.', note }: {
  label: string
  options: ColumnOption[]
  selected: string[]
  onChange: (next: string[]) => void
  multiple?: boolean
  emptyMessage?: string
  note?: string
}) {
  const usable = options.filter((option) => !option.disabled)
  if (usable.length === 0) {
    return (
      <div className="form-field column-picker-field">
        <span className="column-picker-label">{label}</span>
        <p className="config-note" style={{ margin: 0 }}>{emptyMessage}</p>
        {note && <p className="config-note" style={{ margin: 0 }}>{note}</p>}
      </div>
    )
  }
  function toggle(name: string) {
    if (!multiple) { onChange([name]); return }
    onChange(selected.includes(name) ? selected.filter((item) => item !== name) : [...selected, name])
  }
  return (
    <div className="form-field column-picker-field">
      <span className="column-picker-label">{label}</span>
      <div className="column-picker-toolbar">
        <span>{selected.length ? `Selected: ${selected.join(', ')}` : 'No columns selected'}</span>
        {multiple && (
          <span className="column-picker-tools">
            <button type="button" className="text-action" onClick={() => onChange(usable.map((option) => option.name))}>Select all</button>
            <button type="button" className="text-action" onClick={() => onChange([])}>Clear selection</button>
          </span>
        )}
      </div>
      <div className="column-picker" role={multiple ? 'group' : 'radiogroup'} aria-label={label}>
        {options.map((option) => {
          const isSelected = selected.includes(option.name)
          return (
            <label
              key={option.name}
              className={`column-picker-option ${isSelected ? 'selected' : ''} ${option.disabled ? 'disabled' : ''}`}
              title={option.disabled ? (option.reason || 'Not compatible with this operation') : option.reason}
            >
              <input
                type={multiple ? 'checkbox' : 'radio'}
                checked={isSelected}
                disabled={option.disabled}
                onChange={() => toggle(option.name)}
              />
              <span>{option.name}</span>
              {option.meta && <small>{option.meta}</small>}
            </label>
          )
        })}
      </div>
      {note && <p className="config-note" style={{ margin: 0 }}>{note}</p>}
    </div>
  )
}

function ManualPanel(props: ManualProps) {
  const { activeOp, setActiveOp, profile, loading } = props
  const allOptions: ColumnOption[] = profile.columns.map((column) => ({ name: column.name, meta: column.semantic_type }))
  const missingOptions: ColumnOption[] = profile.columns.map((column) => ({
    name: column.name,
    meta: column.missing_count > 0 ? `${column.missing_count} missing` : 'complete',
    disabled: column.missing_count === 0,
    reason: 'This column has no missing values.',
  }))
  const numericOptions: ColumnOption[] = profile.columns.map((column) => {
    const mean = column.numeric_stats?.['mean']
    const meta = column.semantic_type === 'numerical' ? (typeof mean === 'number' ? `mean ${mean.toFixed(2)}` : 'numerical') : column.semantic_type
    const disabled = !isScalableColumn(column)
    const reason = column.semantic_type !== 'numerical' ? 'Not a numerical column.' : 'Identifier-like or target candidate columns are excluded.'
    return { name: column.name, meta, disabled, reason }
  })
  const categoricalOptions: ColumnOption[] = profile.columns.map((column) => {
    const disabled = !isEncodableColumn(column)
    const reason = column.target_candidate ? 'Target candidate; exclude it from feature encoding.' : column.identifier_candidate ? 'Identifier-like column; it will not generalize.' : 'Not a categorical/boolean column.'
    return { name: column.name, meta: `${column.semantic_type} · ${column.unique_count} unique`, disabled, reason }
  })
  const cleanOptions: ColumnOption[] = profile.columns.map((column) => {
    if (props.cleanOp === 'trim_whitespace' || props.cleanOp === 'normalize_categorical') {
      const isText = column.semantic_type === 'categorical'
      return {
        name: column.name,
        meta: column.semantic_type,
        disabled: !isText,
        reason: 'Only text/categorical columns can be cleaned this way.',
      }
    }
    return { name: column.name, meta: column.semantic_type }
  })
  const selectedEncodeProfiles = props.encodeColumn
    .map((name) => profile.columns.find((column) => column.name === name))
    .filter((column): column is PreprocessingProfile['columns'][number] => Boolean(column))
  const highCardinality = selectedEncodeProfiles.filter((column) => column.unique_count > 20)
  const expectedColumns = selectedEncodeProfiles.flatMap(encodedColumnPreview)
  const expectedNewColumns = props.encodeType === 'one_hot'
    ? selectedEncodeProfiles.reduce((total, column) => total + column.unique_count + (column.missing_count > 0 ? 1 : 0), 0)
    : 0
  const encodeBlocked = props.encodeType === 'one_hot' && highCardinality.length > 0 && !props.encodeHighCardAck
  return (
    <div className="results-panel">
      <div className="panel-title">
        <div><h2>Manual operations</h2><p>Select an operation, configure it, then preview/analyze or apply it. Every operation is validated by the backend and updates the real working dataset.</p></div>
      </div>
      <div className="preprocessing-op-grid">
        {manualOperations.map((op) => (
          <button key={op.id} className={`preprocessing-op-card ${activeOp === op.id ? 'selected' : ''}`} onClick={() => setActiveOp(op.id)}>
            <strong>{op.label}</strong>
            <span>{op.description}</span>
          </button>
        ))}
      </div>

      <div className="workspace-panel preprocessing-config">
        {activeOp === 'missing' && (
          <>
            <h3>Missing values</h3>
            <div className="preprocessing-config-grid">
              <ColumnPicker
                label="Column"
                options={missingOptions}
                selected={props.missingColumn ? [props.missingColumn] : []}
                onChange={(next) => props.setMissingColumn(next[0] ?? '')}
                multiple={false}
                emptyMessage="No columns contain missing values in the current working dataset."
              />
              <label className="form-field">Strategy<select value={props.missingStrategy} onChange={(e) => props.setMissingStrategy(e.target.value)}><option value="mean">Mean</option><option value="median">Median</option><option value="mode">Mode</option><option value="constant">Constant</option><option value="drop_rows">Drop rows</option><option value="drop_column">Drop column</option></select></label>
            </div>
            <div className="preprocessing-actions"><button className="secondary-button" onClick={props.onAnalyzeMissing} disabled={loading}>Analyze</button><button className="primary-button" onClick={props.onApplyMissing} disabled={loading || !props.missingColumn}>{loading ? 'Applying…' : 'Add step'}</button></div>
            {props.missing && <p className="muted-note">Columns with missing values: {props.missing.columns.filter((c) => c.missing_count > 0).map((c) => `${c.name} (${c.missing_count})`).join(', ') || 'None'}.</p>}
          </>
        )}
        {activeOp === 'duplicates' && (
          <>
            <h3>Duplicate rows</h3>
            <p className="muted-note">Detect duplicate rows across the working dataset, then remove them if needed. The original dataset stays unchanged.</p>
            <ColumnPicker
              label="Compare only these columns (optional)"
              options={allOptions}
              selected={props.duplicateColumns}
              onChange={props.setDuplicateColumns}
              emptyMessage="No columns are available."
              note="Leave every column unselected to compare complete rows. Select one or more columns to treat rows as duplicates only when those values match."
            />
            <div className="preprocessing-actions"><button className="secondary-button" onClick={props.onAnalyzeDuplicates} disabled={loading}>Analyze</button><button className="primary-button" onClick={props.onRemoveDuplicates} disabled={loading}>{loading ? 'Applying…' : 'Add remove-duplicates step'}</button></div>
            {props.duplicates && <p className="muted-note">Found {props.duplicates.duplicate_rows} duplicate row(s) out of {props.duplicates.row_count}.</p>}
          </>
        )}
        {activeOp === 'outliers' && (
          <>
            <h3>Outliers</h3>
            <div className="preprocessing-config-grid">
              <ColumnPicker
                label="Numerical columns"
                options={numericOptions}
                selected={props.outlierColumns}
                onChange={props.setOutlierColumns}
                emptyMessage="No numerical columns are available. Numeric identifiers and target candidates are excluded."
                note="Select one or more numerical columns. Outlier handling changes values or removes rows, so you will be asked to confirm before it runs."
              />
              <label className="form-field">Method<select value={props.outlierMethod} onChange={(e) => props.setOutlierMethod(e.target.value as 'iqr' | 'zscore')}><option value="iqr">IQR</option><option value="zscore">Z-score</option></select></label>
              <label className="form-field">Handling<select value={props.outlierHandling} onChange={(e) => props.setOutlierHandling(e.target.value as 'cap' | 'remove_rows' | 'median' | 'none')}><option value="cap">Cap</option><option value="remove_rows">Remove rows</option><option value="median">Replace with median</option><option value="none">Detect only</option></select></label>
            </div>
            <div className="preprocessing-actions"><button className="secondary-button" onClick={props.onDetectOutliers} disabled={loading || props.outlierColumns.length === 0}>Run outlier check</button><button className="primary-button" onClick={props.onAddOutlierStep} disabled={loading || props.outlierColumns.length === 0}>{loading ? 'Applying…' : 'Add step'}</button></div>
            {props.outlierResult && <p className="muted-note">Result: {props.outlierResult.row_count_before} rows before, {props.outlierResult.row_count_after} after.</p>}
          </>
        )}
        {activeOp === 'encode' && (
          <>
            <h3>Encode categorical features</h3>
            <div className="preprocessing-config-grid">
              <ColumnPicker
                label="Categorical columns"
                options={categoricalOptions}
                selected={props.encodeColumn}
                onChange={props.setEncodeColumn}
                emptyMessage="No suitable categorical/boolean columns are available. Numerical, datetime, identifier-like, and target columns cannot be encoded."
                note="Only categorical and boolean columns can be encoded. Numerical, datetime, identifier-like, and target columns are disabled."
              />
              <label className="form-field">Encoding<select value={props.encodeType} onChange={(e) => props.setEncodeType(e.target.value as 'one_hot' | 'label' | 'ordinal')}><option value="one_hot">One-hot</option><option value="label">Label</option><option value="ordinal">Ordinal</option></select></label>
            </div>
            {props.encodeColumn.length > 0 && (
              <div className="column-preview" aria-live="polite">
                {props.encodeType === 'one_hot' ? (
                  <>
                    <strong>{expectedNewColumns.toLocaleString()} binary column(s) will be generated</strong>
                    {expectedColumns.length > 0 && <small>Preview: {expectedColumns.join(', ')}{expectedNewColumns > expectedColumns.length ? ' …' : ''}</small>}
                  </>
                ) : (
                  <><strong>{props.encodeColumn.length} column(s) will be replaced in place</strong><small>{props.encodeType === 'ordinal' ? 'Values become ordered integer codes.' : 'Values become integer labels.'} No new columns are created.</small></>
                )}
              </div>
            )}
            {props.encodeType === 'one_hot' && highCardinality.length > 0 && (
              <div className="inline-alert warning-alert" role="alert">
                <strong>High-cardinality warning</strong>
                <span>{highCardinality.map((column) => `${column.name} (${column.unique_count} unique)`).join(', ')} would add {highCardinality.reduce((total, column) => total + column.unique_count + (column.missing_count > 0 ? 1 : 0), 0).toLocaleString()} columns. This can make the dataset wide and sparse.</span>
                <label className="ack-row"><input type="checkbox" checked={props.encodeHighCardAck} onChange={(e) => props.setEncodeHighCardAck(e.target.checked)} /> I understand the column explosion and want one-hot encoding anyway.</label>
                <div className="preprocessing-actions">
                  <button type="button" className="secondary-button" onClick={props.onSkipHighCardColumns}>Skip high-cardinality columns</button>
                  <button type="button" className="secondary-button" onClick={props.onUseLabelEncoding}>Use label encoding instead</button>
                </div>
              </div>
            )}
            <div className="preprocessing-actions"><button className="primary-button" onClick={props.onEncode} disabled={loading || props.encodeColumn.length === 0 || encodeBlocked}>{loading ? 'Applying…' : 'Add step'}</button></div>
          </>
        )}
        {activeOp === 'scale' && (
          <>
            <h3>Scale numerical features</h3>
            <div className="preprocessing-config-grid">
              <ColumnPicker
                label="Numerical columns"
                options={numericOptions}
                selected={props.scaleColumn}
                onChange={props.setScaleColumn}
                emptyMessage="No suitable numerical columns are available. Numeric identifiers and target candidates are excluded."
                note="Only numerical columns can be scaled. Unselected columns are preserved exactly. Scaling is fit on the current working data for leakage-safe reuse."
              />
              <label className="form-field">Scaler<select value={props.scaleType} onChange={(e) => props.setScaleType(e.target.value as 'standard' | 'minmax' | 'robust' | 'maxabs' | 'normalize')}><option value="standard">Standard</option><option value="minmax">MinMax</option><option value="robust">Robust</option><option value="maxabs">MaxAbs</option><option value="normalize">Normalize</option></select></label>
            </div>
            <div className="preprocessing-actions"><button className="primary-button" onClick={props.onScale} disabled={loading || props.scaleColumn.length === 0}>{loading ? 'Applying…' : 'Add step'}</button></div>
          </>
        )}
        {activeOp === 'convert' && (
          <>
            <h3>Convert data type</h3>
            <div className="preprocessing-config-grid">
              <ColumnPicker
                label="Column"
                options={allOptions}
                selected={props.convertColumn ? [props.convertColumn] : []}
                onChange={(next) => props.setConvertColumn(next[0] ?? '')}
                multiple={false}
                emptyMessage="No columns available."
              />
              <label className="form-field">Target type<select value={props.convertType} onChange={(e) => props.setConvertType(e.target.value as 'integer' | 'float' | 'string' | 'boolean' | 'category' | 'datetime')}><option value="integer">Integer</option><option value="float">Float</option><option value="string">String</option><option value="boolean">Boolean</option><option value="category">Category</option><option value="datetime">Datetime</option></select></label>
            </div>
            <div className="preprocessing-actions"><button className="primary-button" onClick={props.onConvert} disabled={loading || !props.convertColumn}>{loading ? 'Applying…' : 'Add step'}</button></div>
          </>
        )}
        {activeOp === 'clean' && (
          <>
            <h3>Clean features</h3>
            <div className="preprocessing-config-grid">
              <label className="form-field">Operation<select value={props.cleanOp} onChange={(e) => {
                const next = e.target.value as typeof props.cleanOp
                props.setCleanOp(next)
                if (next === 'trim_whitespace' || next === 'normalize_categorical') {
                  props.setCleanColumns(props.cleanColumns.filter((name) => {
                    const column = profile.columns.find((c) => c.name === name)
                    return Boolean(column && column.semantic_type === 'categorical')
                  }))
                } else if (next === 'drop_column') {
                  props.setCleanColumns(props.cleanColumns.slice(0, 1))
                }
              }}><option value="trim_whitespace">Trim whitespace</option><option value="normalize_categorical">Normalize categorical values</option><option value="drop_column">Drop column</option><option value="remove_constant_columns">Remove constant columns</option></select></label>
              {props.cleanOp !== 'remove_constant_columns' && (
                <ColumnPicker
                  label={props.cleanOp === 'drop_column' ? 'Column to drop' : 'Columns'}
                  options={cleanOptions}
                  selected={props.cleanColumns}
                  onChange={props.setCleanColumns}
                  multiple={props.cleanOp !== 'drop_column'}
                  emptyMessage={props.cleanOp === 'drop_column' ? 'No columns are available.' : 'No text/categorical columns are available for this cleaning operation.'}
                  note={props.cleanOp === 'drop_column' ? 'Dropping a column permanently removes it from the working dataset.' : 'Only text/categorical columns can be trimmed or normalized. Select one or more columns.'}
                />
              )}
            </div>
            <div className="preprocessing-actions"><button className="primary-button" onClick={props.onClean} disabled={loading || (props.cleanOp !== 'remove_constant_columns' && props.cleanColumns.length === 0)}>{loading ? 'Applying…' : 'Add step'}</button></div>
          </>
        )}
        <p className="config-note">Each operation is applied to the working dataset through the backend and can be undone or redone. Saving persists a new processed dataset version; the original dataset remains unchanged.</p>
      </div>
    </div>
  )
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="metric-tile"><span>{label}</span><strong>{value}</strong></div>
}
