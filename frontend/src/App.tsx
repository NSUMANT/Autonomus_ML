import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, type ApiUser, type DatasetRecord, type PreprocessedDatasetRecord, type PreprocessingJobRecord, type TrainingJob, type SavedModel, type ModelPredictionSchema, type DriftReport, type OperationalEvent, cancelPreprocessingJob, cancelTrainingJob, clearMonitoringActivity, clearMonitoringJobHistory, clearMonitoringNotification, clearMonitoringNotifications, compareTrainingJob, createDriftAssessment, createTrainingJob, deleteDataset as deleteDatasetApi, downloadDatasetFile, downloadPreprocessedVersionFile, getCurrentUser, getDatasets, getDriftReports, getModelPredictionSchema, getMonitoringEvents, getMonitoringJobs, getMonitoringNotifications, getPreprocessingJobs, getPreprocessedVersions, getSavedModels, getTrainingAlgorithms, getTrainingJobs, loginUser, markMonitoringNotificationRead, predictWithModel, registerUser, retrainSavedModel, retryPreprocessingJob, saveTrainingCandidate, uploadDataset as uploadDatasetApi } from './api'
import { VisualizationPage } from './VisualizationPage'
import PreprocessingPage from './PreprocessingPage'
import { acquireSubmissionGuard, activeTrainingConflictFrom, activeTrainingJobs as filterActiveTrainingJobs, isActiveTrainingStatus, releaseSubmissionGuard } from './trainingSubmissionGuard.js'
import { candidateMetricFields, formatMetric, metricValue } from './trainingMetrics.mjs'
import { BrandLogo } from './BrandLogo'
import { TreeNav, type TreeNavItem } from './components/ui/tree-nav'
import ParticleAgent from './components/ui/particle-agent'

type IconName = 'grid' | 'database' | 'workflow' | 'beaker' | 'activity' | 'chart' | 'settings' | 'search' | 'bell' | 'plus' | 'arrow' | 'spark' | 'clock' | 'chevron' | 'menu' | 'close' | 'trash' | 'eye' | 'eye-off' | 'mail' | 'lock' | 'user' | 'download' | 'check' | 'refresh' | 'filter'
type Page = 'Home' | 'Datasets' | 'Visualize' | 'Pipeline' | 'Preprocessing' | 'Models' | 'System Monitoring'
type Dataset = { id: string; name: string; originalFilename: string; fileSize: number; rowCount: number; columnCount: number; headers: string[]; columnTypes: string[]; rows: string[][] | null; createdAt: string }

function readSessionToken(): string | null {
  try { return window.sessionStorage.getItem('autonomous-ml-access-token') } catch { return null }
}

function CandidateMetrics({ metrics, problemType, algorithm, status, duration }: { metrics: Record<string, unknown>; problemType: string; algorithm: string; status: string; duration?: number | null }) {
  const classification = problemType.toLowerCase() === 'classification'
  const fields = candidateMetricFields(problemType)
  return <div className="candidate-metrics"><strong>{algorithm}</strong><span>{status.replaceAll('_', ' ')} · {formatMetric(duration, 'seconds')}</span><dl>{fields.map(([label, key]) => <div key={key}><dt>{label}</dt><dd>{formatMetric(metricValue(metrics, key), classification && key !== 'r2' ? 'percent' : 'number')}</dd></div>)}</dl></div>
}

const navigation: (TreeNavItem & { id: Page })[] = [
  { id: 'Home', label: 'Home' },
  { id: 'Datasets', label: 'Datasets' },
  { id: 'Visualize', label: 'Visualize' },
  { id: 'Pipeline', label: 'Pipeline' },
  { id: 'Preprocessing', label: 'Preprocessing' },
  { id: 'Models', label: 'Models' },
  { id: 'System Monitoring', label: 'System Monitoring' },
]

function readWorkspacePage(): Page {
  try {
    const savedPage = window.sessionStorage.getItem('autonomous-ml-workspace-page')
    return navigation.find((item) => item.id === savedPage)?.id ?? 'Home'
  } catch {
    return 'Home'
  }
}

function saveWorkspacePage(page: Page) {
  try { window.sessionStorage.setItem('autonomous-ml-workspace-page', page) } catch { /* storage may be unavailable */ }
}

const classificationAlgorithms = ['Logistic Regression', 'Decision Tree', 'Random Forest', 'XGBoost', 'Support Vector Machine']
const regressionAlgorithms = ['Linear Regression', 'Decision Tree Regressor', 'Random Forest Regressor', 'XGBoost Regressor', 'Support Vector Regressor']

function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  const common = { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.7, strokeLinecap: 'round' as const, strokeLinejoin: 'round' as const, 'aria-hidden': true as const }
  const paths: Record<IconName, React.ReactNode> = {
    grid: <><rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/><rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/><rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/></>,
    database: <><ellipse cx="12" cy="5" rx="8.5" ry="3"/><path d="M3.5 5v14c0 1.7 3.8 3 8.5 3s8.5-1.3 8.5-3V5M3.5 12c0 1.7 3.8 3 8.5 3s8.5-1.3 8.5-3"/></>,
    workflow: <><rect x="3" y="3" width="7" height="6" rx="1.5"/><rect x="14" y="15" width="7" height="6" rx="1.5"/><path d="M10 6h3a2 2 0 0 1 2 2v5a2 2 0 0 0 2 2h1M17 12l-2 2 2 2"/></>,
    beaker: <><path d="M9 3h6m-5 0v6L4.5 18a2 2 0 0 0 1.8 3h11.4a2 2 0 0 0 1.8-3L14 9V3M7 15h10"/></>,
    activity: <><path d="M3 12h4l3-8 4 16 3-8h4"/></>,
    chart: <><path d="M3 3v18h18"/><path d="m7 14 4-4 4 3 6-7"/><path d="M17 6h4v4"/></>,
    settings: <><circle cx="12" cy="12" r="3"/><path d="m19.4 15 .1.1 1.4 1.1-1.4 2.4-1.7-.7a8 8 0 0 1-1.6.9l-.3 1.8h-2.8l-.3-1.8a8 8 0 0 1-1.6-.9l-1.7.7-1.4-2.4 1.4-1.1a7 7 0 0 1 0-1.9l-1.4-1.2 1.4-2.4 1.7.7a8 8 0 0 1 1.6-.9l.3-1.8h2.8l.3 1.8a8 8 0 0 1 1.6.9l1.7-.7 1.4 2.4-1.4 1.2a7 7 0 0 1 0 1.9Z" transform="translate(-1 -2) scale(1.08)"/></>,
    search: <><circle cx="10.8" cy="10.8" r="6.8"/><path d="m16 16 4.5 4.5"/></>,
    bell: <><path d="M18 9a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9m-8 12a2 2 0 0 0 4 0"/></>,
    plus: <><path d="M12 5v14M5 12h14"/></>,
    arrow: <><path d="M5 12h14m-6-6 6 6-6 6"/></>,
    spark: <><path d="m12 3 1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3Zm7 12 .9 2.1L22 18l-2.1.9L19 21l-.9-2.1L16 18l2.1-.9L19 15ZM5 2l.7 1.8L7.5 4.5l-1.8.7L5 7l-.7-1.8L2.5 4.5 4.3 3.8 5 2Z"/></>,
    clock: <><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></>,
    chevron: <path d="m9 18 6-6-6-6"/>,
    menu: <><path d="M4 6h16M4 12h16M4 18h16"/></>,
    close: <><path d="m18 6-12 12M6 6l12 12"/></>,
    trash: <><path d="M3 6h18m-2 0-.9 14H5.9L5 6m4 0V4h6v2m-5 4v6m4-6v6"/></>,
    eye: <><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12Z"/><circle cx="12" cy="12" r="2.5"/></>,
    'eye-off': <><path d="M2 12s3.5-6 10-6 10 6 10 6-3.5 6-10 6S2 12 2 12Z"/><circle cx="12" cy="12" r="2.5"/><path d="m3 3 18 18"/></>,
    mail: <><rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3.5 7 8.5 6 8.5-6"/></>,
    lock: <><rect x="4.5" y="10" width="15" height="10.5" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/><path d="M12 14.5v2"/></>,
    user: <><circle cx="12" cy="8" r="3.5"/><path d="M4.5 20a7.5 7.5 0 0 1 15 0"/></>,
    download: <><path d="M12 3v12m-5-5 5 5 5-5M4 20h16"/></>,
    check: <path d="m5 12 4 4L19 6"/>,
    refresh: <><path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.5 9A7 7 0 0 1 18 6l2 2M4 16l2 2a7 7 0 0 0 12.5-3"/></>,
    filter: <><path d="M4 5h16M7 10h10M10 15h4"/></>,
  }
  return <svg {...common}>{paths[name]}</svg>
}

function parseCsv(text: string): { headers: string[]; rows: string[][] } {
  const records: string[][] = []
  let row: string[] = []
  let field = ''
  let quoted = false
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index]
    if (char === '"') {
      if (quoted && text[index + 1] === '"') { field += '"'; index += 1 }
      else quoted = !quoted
    } else if (char === ',' && !quoted) {
      row.push(field); field = ''
    } else if ((char === '\n' || char === '\r') && !quoted) {
      if (char === '\r' && text[index + 1] === '\n') index += 1
      row.push(field); field = ''
      if (row.some((value) => value.trim() !== '')) records.push(row)
      row = []
    } else field += char
  }
  row.push(field)
  if (row.some((value) => value.trim() !== '')) records.push(row)
  const headers = (records.shift() ?? []).map((value, index) => value.trim() || `Column ${index + 1}`)
  return { headers, rows: records.map((values) => headers.map((_, index) => values[index] ?? '')) }
}

function isNumericColumn(dataset: Dataset, column: string) {
  const index = dataset.headers.indexOf(column)
  const dataType = dataset.columnTypes[index]?.toLowerCase() ?? ''
  if (/^(int|uint|float|double|decimal|number)/.test(dataType)) return true
  const values = (dataset.rows ?? []).map((row) => row[index]).filter((value) => value?.trim() !== '')
  return values.length > 0 && values.every((value) => Number.isFinite(Number(value)))
}

function mapDataset(record: DatasetRecord, rows: string[][] | null = null): Dataset {
  return {
    id: record.id,
    name: record.name,
    originalFilename: record.original_filename,
    fileSize: record.file_size,
    rowCount: record.row_count,
    columnCount: record.column_count,
    headers: record.columns.map((column) => column.name),
    columnTypes: record.columns.map((column) => column.data_type),
    rows,
    createdAt: record.created_at,
  }
}

function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}

function displayClassLabel(value: unknown): string {
  if (typeof value !== 'string') return String(value)
  return value.length ? value[0].toLocaleUpperCase() + value.slice(1) : value
}

function Heading({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: React.ReactNode }) {
  return <div className="page-heading"><div><div className="eyebrow"><span className="live-dot" /> {eyebrow}</div><h1>{title}<span className="heading-period">.</span></h1><p className="page-subtitle">{description}</p></div>{action}</div>
}

function EmptyState({ icon, title, text, action }: { icon: IconName; title: string; text: string; action?: React.ReactNode }) {
  return <div className="empty-state"><span className="empty-state-icon"><Icon name={icon} size={21} /></span><h3>{title}</h3><p>{text}</p>{action}</div>
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="metric-tile"><span>{label}</span><strong>{value}</strong></div>
}

function AuthInput({ id, label, icon, value, onChange, type = 'text', placeholder, autoComplete, trailing, maxLength }: { id: string; label?: string; icon: IconName; value: string; onChange: (value: string) => void; type?: string; placeholder: string; autoComplete: string; trailing?: React.ReactNode; maxLength?: number }) {
  const isEmail = type === 'email'
  return <div className={label ? 'auth-field' : 'auth-control'}>{label && <label htmlFor={id}>{label}</label>}<div className="auth-input"><Icon name={icon} size={17}/><input id={id} type={type} inputMode={isEmail ? 'email' : undefined} autoComplete={autoComplete} autoCapitalize={isEmail ? 'none' : undefined} autoCorrect={isEmail ? 'off' : undefined} spellCheck={isEmail ? false : undefined} maxLength={maxLength} value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder}/>{trailing}</div></div>
}

function HomePage({ datasets, datasetState, datasetError, onRetry, onNavigate, token, onSessionExpired, onUnreadCount }: { datasets: Dataset[]; datasetState: 'loading' | 'ready' | 'error'; datasetError: string | null; onRetry: () => void; onNavigate: (page: Page) => void; token: string; onSessionExpired: (reason: unknown) => void; onUnreadCount: (count: number) => void }) {
  const [homeJobs, setHomeJobs] = useState<TrainingJob[] | null>(null)
  const [savedModels, setSavedModels] = useState<SavedModel[] | null>(null)
  const [recentEvents, setRecentEvents] = useState<OperationalEvent[] | null>(null)
  const [serviceError, setServiceError] = useState('')
  const homePollInFlight = useRef(false)
  const activeHomeJobs = (homeJobs ?? []).filter((job) => isActiveTrainingStatus(job.status))
  useEffect(() => {
    let mounted = true
    const refresh = async () => {
      if (!mounted || homePollInFlight.current) return
      homePollInFlight.current = true
      const results = await Promise.allSettled([
        getTrainingJobs(token), getSavedModels(token), getMonitoringNotifications(token), getMonitoringEvents(token),
      ])
      if (mounted) {
        const [jobsResult, modelsResult, notificationsResult, eventsResult] = results
        if (jobsResult.status === 'fulfilled') setHomeJobs(jobsResult.value.items)
        if (modelsResult.status === 'fulfilled') setSavedModels(modelsResult.value.items)
        if (notificationsResult.status === 'fulfilled') onUnreadCount(notificationsResult.value.items.filter((item) => !item.is_read).length)
        if (eventsResult.status === 'fulfilled') setRecentEvents(eventsResult.value.items.slice(0, 5))
        const failures = results.filter((item): item is PromiseRejectedResult => item.status === 'rejected')
        setServiceError(failures.map((item) => item.reason instanceof Error ? item.reason.message : 'Some workspace status could not be loaded.').join(' '))
        const unauthorized = failures.find((item) => item.reason instanceof ApiError && item.reason.status === 401)
        if (unauthorized) onSessionExpired(unauthorized.reason)
      }
      homePollInFlight.current = false
    }
    void refresh()
    const timer = window.setInterval(() => void refresh(), 5000)
    return () => { mounted = false; window.clearInterval(timer) }
  }, [token, onSessionExpired, onUnreadCount])
  const actions: { page: Page; icon: IconName; title: string; description: string; action: string }[] = [
    { page: 'Datasets', icon: 'database', title: 'Manage datasets', description: 'Upload, preview, and organize original and processed data.', action: 'Open datasets' },
    { page: 'Visualize', icon: 'chart', title: 'Explore data', description: 'Build visualizations directly from dataset features.', action: 'Open Visualize' },
    { page: 'Pipeline', icon: 'workflow', title: 'Train models', description: 'Configure a pipeline and compare selected algorithms.', action: 'Open Pipeline' },
    { page: 'Models', icon: 'beaker', title: 'Saved models', description: 'Review models you have explicitly chosen to save.', action: 'Open Models' },
    { page: 'System Monitoring', icon: 'activity', title: 'System monitoring', description: 'Track jobs, alerts, and model retraining activity.', action: 'Open monitoring' },
  ]
  return <>
    <section className="welcome-banner home-welcome"><div className="welcome-copy"><div className="welcome-eyebrow">01 — OVERVIEW</div><h1>Your ML workspace<span>.</span></h1><p>Build. Train. Evaluate. Evolve.</p><button className="welcome-button" onClick={() => onNavigate('Datasets')}>Explore datasets <Icon name="arrow" size={16}/></button></div><div className="banner-art"><BrandLogo variant="black" size="hero" label="Autonomous ML orbital sphere"/><div className="art-caption">AUTONOMOUS ML ENGINEER <span>·</span> SCIENTIFIC WORKSPACE</div></div></section>
    <div className="metric-grid"><Metric label="DATASETS" value={datasetState === 'loading' ? '…' : datasetState === 'error' ? '—' : String(datasets.length)}/><Metric label="SAVED MODELS" value={savedModels == null ? '…' : String(savedModels.length)}/><Metric label="ACTIVE TRAINING JOBS" value={homeJobs == null ? '…' : String(activeHomeJobs.length)}/><Metric label="COMPLETED TRAINING JOBS" value={homeJobs == null ? '…' : String(homeJobs.filter((job) => job.status === 'completed' || job.status === 'partially_completed').length)}/></div>
    {serviceError && <div className="inline-alert" role="status">Some workspace status could not be refreshed. {serviceError}</div>}
    {datasetState === 'error' && <div className="inline-alert" role="alert">{datasetError ?? 'Could not load your datasets.'} <button className="text-action" onClick={onRetry}>Retry</button></div>}
    <section className="home-activity"><div className="section-heading"><div><div className="eyebrow">LIVE TRAINING</div><h2>Active training jobs</h2></div><button className="text-action" onClick={() => onNavigate('System Monitoring')}>View monitoring <Icon name="arrow" size={13}/></button></div>{homeJobs == null ? <p role="status">Loading training activity…</p> : !activeHomeJobs.length ? <EmptyState icon="activity" title="No active training jobs" text="New and retraining jobs will appear here while they run."/> : <div className="monitoring-job-list">{activeHomeJobs.map((job) => { const stage = [...job.execution_logs].reverse().find((entry) => entry.stage)?.stage ?? 'initializing'; return <article className="monitoring-job-card" key={job.id}><div className="monitoring-job-top"><strong>{job.job_type === 'retraining' ? 'Retraining' : 'Initial training'} · {job.status}</strong><small>Job {job.id.slice(0,8)} · {job.algorithms.join(', ')}</small></div><div className="monitoring-job-meta"><span>{job.current_algorithm ? `Current: ${job.current_algorithm}` : 'Waiting for worker'}</span><span>{stage.replaceAll('_',' ')}</span><span>{job.elapsed_seconds ?? 0}s elapsed</span></div><div className="monitoring-progress"><progress max="100" value={job.progress_percentage}/><span>{job.progress_percentage}% · completed candidate work</span></div><button className="text-action" onClick={() => onNavigate(job.job_type === 'retraining' ? 'System Monitoring' : 'Pipeline')}>Open job details</button></article>})}</div>}</section>
    <section className="home-activity"><div className="section-heading"><div><div className="eyebrow">SAVED MODELS</div><h2>Recent models</h2></div><button className="text-action" onClick={() => onNavigate('Models')}>View models <Icon name="arrow" size={13}/></button></div>{savedModels == null ? <p role="status">Loading saved models…</p> : savedModels.length ? <div className="home-model-list">{savedModels.slice(0, 4).map((model) => <article key={model.id}><strong>{model.name}</strong><span>{model.problem_type} · {model.versions[0]?.algorithm ?? 'Model'}</span><small>{model.versions[0] ? formatDate(model.versions[0].created_at) : 'No version details'}</small></article>)}</div> : <EmptyState icon="beaker" title="No saved models yet" text="Models you explicitly save from Pipeline appear here."/>}</section>
    <section className="home-activity"><div className="section-heading"><div><div className="eyebrow">LATEST ACTIVITY</div><h2>Recent activity</h2></div><button className="text-action" onClick={() => onNavigate('System Monitoring')}>View monitoring <Icon name="arrow" size={13}/></button></div>{recentEvents == null ? <p role="status">Loading recent activity…</p> : recentEvents.length ? recentEvents.map((event) => <p key={event.id}><strong>{event.title}</strong> · {event.description} <small>{formatDate(event.created_at)}</small></p>) : <EmptyState icon="clock" title="No recent activity" text="Operational events from your account appear here."/>}</section>
    <nav className="home-shortcuts" aria-label="Workspace shortcuts">{actions.map((item) => <button key={item.page} onClick={() => onNavigate(item.page)}><Icon name={item.icon} size={17}/><span>{item.title}</span><Icon name="arrow" size={13}/></button>)}</nav>
  </>
}

function DatasetPage({ datasets, state, error, onRetry, onUpload, onDelete, onPreview, onPreviewVersion, onSelectVersion, token, onSessionExpired, onVersionsLoaded }: { datasets: Dataset[]; state: 'loading' | 'ready' | 'error'; error: string | null; onRetry: () => void; onUpload: (file: File) => Promise<void>; onDelete: (dataset: Dataset) => void; onPreview: (dataset: Dataset) => Promise<void>; onPreviewVersion: (dataset: Dataset, version: PreprocessedDatasetRecord) => void; onSelectVersion: (version: PreprocessedDatasetRecord) => void; token: string; onSessionExpired: (reason: unknown) => void; onVersionsLoaded: (versions: PreprocessedDatasetRecord[]) => void }) {
  const [query, setQuery] = useState('')
  const [uploadError, setUploadError] = useState('')
  const [previewError, setPreviewError] = useState('')
  const [uploading, setUploading] = useState(false)
  const [workingId, setWorkingId] = useState<string | null>(null)
  const [versionsBySource, setVersionsBySource] = useState<Record<string, PreprocessedDatasetRecord[]>>({})
  const [versionsLoading, setVersionsLoading] = useState<Record<string, boolean>>({})
  const [openVersions, setOpenVersions] = useState<Record<string, boolean>>({})
  const visible = datasets.filter((dataset) => dataset.name.toLowerCase().includes(query.toLowerCase()))
  async function chooseFile(file?: File) {
    if (!file) return
    if (!file.name.toLowerCase().endsWith('.csv')) { setUploadError('Choose a CSV file to upload.'); return }
    setUploadError('')
    setUploading(true)
    try { await onUpload(file) } catch (error) { setUploadError(error instanceof Error ? error.message : 'Dataset upload failed.') } finally { setUploading(false) }
  }
  async function preview(dataset: Dataset) {
    setPreviewError('')
    setWorkingId(dataset.id)
    try { await onPreview(dataset) } catch (error) { setPreviewError(error instanceof Error ? error.message : 'Could not download the original CSV.') } finally { setWorkingId(null) }
  }
  async function toggleVersions(dataset: Dataset) {
    const nextOpen = !openVersions[dataset.id]
    setOpenVersions((prev) => ({ ...prev, [dataset.id]: nextOpen }))
    if (!nextOpen || versionsBySource[dataset.id]) return
    setVersionsLoading((prev) => ({ ...prev, [dataset.id]: true }))
    try {
      const result = await getPreprocessedVersions(token, dataset.id)
      setVersionsBySource((prev) => ({ ...prev, [dataset.id]: result.items }))
      const merged = { ...versionsBySource, [dataset.id]: result.items }
      onVersionsLoaded(Object.values(merged).flat())
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpired(reason); return }
      setPreviewError(reason instanceof Error ? reason.message : 'Could not load processed versions.')
    } finally {
      setVersionsLoading((prev) => ({ ...prev, [dataset.id]: false }))
    }
  }
  async function previewVersion(version: PreprocessedDatasetRecord) {
    setPreviewError('')
    setWorkingId(version.id)
    try {
      const text = await downloadPreprocessedVersionFile(token, version.id)
      const parsed = parseCsv(text)
      const mapped: Dataset = {
        id: version.id,
        name: version.name,
        originalFilename: version.name,
        fileSize: version.file_size,
        rowCount: version.row_count,
        columnCount: version.column_count,
        headers: parsed.headers.length ? parsed.headers : version.columns.map((c) => c.name),
        columnTypes: parsed.headers.length ? version.columns.map((c) => c.data_type) : version.columns.map((c) => c.data_type),
        rows: parsed.rows,
        createdAt: version.created_at,
      }
      onPreviewVersion(mapped, version)
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) { onSessionExpired(reason); return }
      setPreviewError(reason instanceof Error ? reason.message : 'Could not download the processed version.')
    } finally { setWorkingId(null) }
  }
  const uploadControl = <label className={`primary-button upload-button ${uploading ? 'is-loading' : ''}`}><Icon name={uploading ? 'refresh' : 'plus'} size={16}/> {uploading ? 'Reading CSV…' : 'Upload dataset'}<input type="file" accept=".csv,text/csv" disabled={uploading} onChange={(event) => { void chooseFile(event.target.files?.[0]); event.currentTarget.value = '' }}/></label>
  return <>
    <Heading eyebrow="02 — DATA" title="Your datasets" description="Upload, inspect, and visualize your original data and saved processed versions." action={uploadControl} />
    <div className="dataset-summary"><Metric label="DATASETS" value={state === 'loading' ? '…' : state === 'error' ? '—' : String(datasets.length)}/><Metric label="TOTAL ROWS" value={state === 'ready' ? datasets.reduce((sum, dataset) => sum + dataset.rowCount, 0).toLocaleString() : '—'}/><Metric label="TOTAL COLUMNS" value={state === 'ready' ? datasets.reduce((sum, dataset) => sum + dataset.columnCount, 0).toLocaleString() : '—'}/></div>
    <div className="panel-toolbar"><label className="search-field"><Icon name="search" size={16}/><input aria-label="Search datasets" placeholder="Search datasets" value={query} onChange={(event) => setQuery(event.target.value)}/></label><span className="demo-badge">Account data · PostgreSQL</span></div>
    {state === 'loading' && <div className="upload-loading" role="status">Loading your datasets…</div>}
    {state === 'error' && <div className="inline-alert" role="alert">{error ?? 'Could not load datasets.'} <button className="text-action" onClick={onRetry}>Retry</button></div>}
    {uploading && <div className="upload-loading" role="status">Uploading the original CSV…</div>}
    {uploadError && <div className="inline-alert" role="alert">{uploadError}</div>}
    {previewError && <div className="inline-alert" role="alert">{previewError}</div>}
    <section className="workspace-panel dataset-panel">
      <div className="panel-title"><div><h2>Your datasets</h2><p>Original files and their processed versions are stored by the shared backend and owned by your account.</p></div><span className="count-badge">{state === 'ready' ? visible.length : '—'}</span></div>
      {state === 'ready' && visible.length > 0 && <div className="table-scroll"><table className="data-table"><thead><tr><th>Dataset</th><th>Rows</th><th>Columns</th><th>Data types</th><th>Added</th><th>Actions</th></tr></thead><tbody>{visible.flatMap((dataset) => {
        const versions = versionsBySource[dataset.id] ?? []
        const rows = [
          <tr key={dataset.id}><td><strong className="dataset-name"><Icon name="database" size={16}/>{dataset.name}</strong><small className="parent-note">Original CSV · {(dataset.fileSize / 1024).toFixed(1)} KB</small></td><td>{dataset.rowCount.toLocaleString()}</td><td>{dataset.columnCount}</td><td>{dataset.columnTypes.filter((_, index) => isNumericColumn(dataset, dataset.headers[index])).length} numeric · {dataset.columnTypes.filter((_, index) => !isNumericColumn(dataset, dataset.headers[index])).length} other</td><td>{formatDate(dataset.createdAt)}</td><td><div className="table-actions"><button className="icon-action" title="Preview dataset" aria-label={`Preview ${dataset.name}`} disabled={workingId === dataset.id} onClick={() => void preview(dataset)}><Icon name="eye" size={16}/></button><button className="icon-action" title="Show processed versions" aria-label={`Show versions for ${dataset.name}`} onClick={() => void toggleVersions(dataset)}><Icon name="clock" size={16}/></button><button className="icon-action danger" title="Delete dataset" aria-label={`Delete ${dataset.name}`} disabled={workingId === dataset.id} onClick={() => onDelete(dataset)}><Icon name="trash" size={16}/></button></div></td></tr>
        ]
        if (openVersions[dataset.id]) {
          rows.push(
            <tr key={`${dataset.id}-versions`}><td colSpan={6}><div className="version-list"><div className="version-list-header"><strong>Processed versions</strong><span>{versionsLoading[dataset.id] ? 'Loading…' : `${versions.length} version(s)`}</span></div>
              {versionsLoading[dataset.id] ? <p className="muted-note">Loading processed versions…</p> : versions.length === 0 ? <p className="muted-note">No processed versions saved for this dataset yet.</p> : <div className="version-items">{versions.map((v) => <div className="version-item" key={v.id}><div><strong>{v.name}</strong><small>v{v.version_number ?? '—'} · {v.row_count} rows · {v.column_count} cols · {formatDate(v.created_at)}</small></div><div className="table-actions"><button className="icon-action" title="Preview processed version" aria-label={`Preview ${v.name}`} disabled={workingId === v.id} onClick={() => void previewVersion(v)}><Icon name="eye" size={16}/></button><button className="icon-action" title="Select this version" aria-label={`Select ${v.name}`} onClick={() => onSelectVersion(v)}><Icon name="check" size={16}/></button></div></div>)}</div>}
            </div></td></tr>
          )
        }
        return rows
      })}</tbody></table></div>}
      {state === 'ready' && visible.length === 0 && <EmptyState icon="database" title={query ? 'No matching datasets' : 'No datasets uploaded yet'} text={query ? 'Try a different search.' : 'Uploaded datasets will appear here and remain available when you sign in again. They are private to your account.'} action={!query ? <label className="secondary-button upload-button"><Icon name="plus" size={15}/> Upload dataset<input type="file" accept=".csv,text/csv" disabled={uploading} onChange={(event) => { void chooseFile(event.target.files?.[0]); event.currentTarget.value = '' }}/></label> : undefined}/>}
    </section>
  </>
}

function PreviewDialog({ dataset, onClose }: { dataset: Dataset; onClose: () => void }) {
  const rows = dataset.rows ?? []
  return <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}><section className="modal-card preview-modal" role="dialog" aria-modal="true" aria-labelledby="preview-title"><div className="modal-heading"><div><div className="eyebrow">ORIGINAL CSV PREVIEW</div><h2 id="preview-title">{dataset.name}</h2></div><button className="icon-action" aria-label="Close preview" onClick={onClose}><Icon name="close"/></button></div><div className="dataset-summary"><Metric label="ROWS" value={dataset.rowCount.toLocaleString()}/><Metric label="COLUMNS" value={String(dataset.columnCount)}/><Metric label="FILE SIZE" value={`${(dataset.fileSize / 1024).toFixed(1)} KB`}/></div><div className="table-scroll preview-table"><table className="data-table"><thead><tr>{dataset.headers.map((header) => <th key={header}>{header}<small>{isNumericColumn(dataset, header) ? 'Number' : 'Text'}</small></th>)}</tr></thead><tbody>{rows.slice(0, 12).map((row, index) => <tr key={`${dataset.id}-${index}`}>{dataset.headers.map((header, column) => <td key={header}>{row[column] || '—'}</td>)}</tr>)}</tbody></table></div><p className="muted-note">Showing {Math.min(rows.length, 12)} of {dataset.rowCount.toLocaleString()} rows.</p></section></div>
}

function DeleteDialog({ dataset, onCancel, onConfirm }: { dataset: Dataset; onCancel: () => void; onConfirm: () => void }) {
  return <div className="modal-backdrop"><section className="modal-card confirm-modal" role="alertdialog" aria-modal="true" aria-labelledby="delete-title"><span className="confirm-icon"><Icon name="trash"/></span><h2 id="delete-title">Delete {dataset.name}?</h2><p>This permanently deletes your stored original CSV and its metadata from the backend.</p><div className="modal-actions"><button className="secondary-button" onClick={onCancel}>Cancel</button><button className="danger-button" onClick={onConfirm}>Delete dataset</button></div></section></div>
}

function PipelinePage({ datasets, datasetState, datasetError, versions, onRetry, onNavigate, token, onSessionExpired }: { datasets: Dataset[]; datasetState: 'loading' | 'ready' | 'error'; datasetError: string | null; versions: PreprocessedDatasetRecord[]; onRetry: () => void; onNavigate: (page: Page) => void; token: string; onSessionExpired: (reason: unknown) => void }) {
  const [datasetId, setDatasetId] = useState('')
  const [preprocessing, setPreprocessing] = useState(true)
  const [problem, setProblem] = useState<'Classification' | 'Regression'>('Classification')
  const [algorithms, setAlgorithms] = useState<string[]>([])
  const [impute, setImpute] = useState(true)
  const [removeDuplicates, setRemoveDuplicates] = useState(false)
  const [target, setTarget] = useState('')
  const [job, setJob] = useState<TrainingJob | null>(null)
  const [activeJobs, setActiveJobs] = useState<TrainingJob[]>([])
  const [activeConflict, setActiveConflict] = useState<{active_job_id: string; active_job_status: string} | null>(null)
  const [activeJobsError, setActiveJobsError] = useState('')
  const submissionInFlight = useRef(false)
  const repeatedSubmission = useRef(false)
  const [cancellingJobId, setCancellingJobId] = useState<string | null>(null)
  const refreshSequence = useRef(0)
  const [trainingError, setTrainingError] = useState('')
  const [busy, setBusy] = useState(false)
  const [testSize, setTestSize] = useState(0.2)
  const [randomState, setRandomState] = useState(42)
  const [historyLoaded, setHistoryLoaded] = useState(false)
  const [restoredVersions, setRestoredVersions] = useState<PreprocessedDatasetRecord[]>([])
  const restored = useRef(false)
  const visibleVersions = versions.length ? versions : restoredVersions
  const versionOptions = visibleVersions.map((v) => ({ id: v.id, sourceId: v.source_dataset_id, name: `${v.name} (processed v${v.version_number ?? '?'})`, type: 'version' as const, rows: v.row_count, cols: v.column_count, headers: v.columns.map((column) => column.name) }))
  const availableDatasets = datasets.map((d) => ({ id: d.id, name: d.name, type: 'original' as const, rows: d.rowCount, cols: d.columnCount }))
  const allOptions = [...availableDatasets, ...versionOptions]
  const selectedOption = allOptions.find((item) => item.id === datasetId)
  const availableAlgorithms = problem === 'Classification' ? classificationAlgorithms : regressionAlgorithms
  const toggleAlgorithm = (algorithm: string) => setAlgorithms((current) => current.includes(algorithm) ? current.filter((value) => value !== algorithm) : [...current, algorithm])
  async function refreshActiveJobs() {
    const sequence = ++refreshSequence.current
    setActiveJobsError('')
    try {
      const response = await getTrainingJobs(token)
      if (sequence !== refreshSequence.current) return response.items
      const currentActive = filterActiveTrainingJobs(response.items)
      setActiveJobs(currentActive)
      setJob((current) => current ? response.items.find((item) => item.id === current.id) ?? current : current)
      setActiveConflict((current) => {
        if (!current) return null
        const matching = currentActive.find((item) => item.id === current.active_job_id)
        const active = matching ?? currentActive[0]
        return active ? {active_job_id: active.id, active_job_status: active.status} : null
      })
      return response.items
    } catch (e) {
      if (sequence === refreshSequence.current) {
        setActiveJobsError(e instanceof Error ? e.message : 'Could not verify active training status.')
        if (e instanceof ApiError && e.status === 401) onSessionExpired(e)
      }
      throw e
    }
  }
  useEffect(() => {
    if (datasetState !== 'ready' || restored.current) return
    restored.current = true
    void getTrainingJobs(token).then(async (response) => {
      setActiveJobs(filterActiveTrainingJobs(response.items))
      const latest = [...response.items].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))[0]
      if (!latest) return
      setJob(latest); setDatasetId(latest.source_version_id ?? latest.dataset_id)
      setTarget(latest.target_column ?? ''); setProblem(latest.problem_type === 'regression' ? 'Regression' : 'Classification')
      setPreprocessing(latest.preprocessing_enabled); setImpute(Boolean(latest.preprocessing_config.impute_missing ?? true))
      setRemoveDuplicates(Boolean(latest.preprocessing_config.remove_duplicates ?? false)); setAlgorithms(latest.algorithms)
      setTestSize(Number(Number(latest.experiments[0]?.parameters.test_size ?? 0.2).toPrecision(4))); setRandomState(Number(latest.experiments[0]?.parameters.random_state ?? 42))
      if (latest.source_version_id && !versions.some((v) => v.id === latest.source_version_id)) {
        try { const versionList = await getPreprocessedVersions(token, latest.dataset_id); setRestoredVersions(versionList.items) }
        catch (e) { setTrainingError(e instanceof Error ? e.message : 'Could not restore processed dataset version') }
      }
    }).catch((e) => { setTrainingError(e instanceof Error ? e.message : 'Could not load training history'); if (e instanceof ApiError && e.status === 401) onSessionExpired(e) }).finally(() => setHistoryLoaded(true))
  }, [datasetState, token, versions, onSessionExpired])
  useEffect(() => {
    if (!activeJobs.length && !activeConflict && (!job || !isActiveTrainingStatus(job.status))) return
    let inFlight = false
    const refresh = async () => {
      if (inFlight) return
      inFlight = true
      const sequence = ++refreshSequence.current
      try {
        const response = await getTrainingJobs(token)
        if (sequence !== refreshSequence.current) return
        const currentActive = filterActiveTrainingJobs(response.items)
        setActiveJobs(currentActive)
        setActiveConflict((current) => {
          if (!current) return null
          const matching = currentActive.find((item) => item.id === current.active_job_id)
          const active = matching ?? currentActive[0]
          return active ? {active_job_id: active.id, active_job_status: active.status} : null
        })
        if (job) { const current = response.items.find((item) => item.id === job.id); if (current) setJob(current) }
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) onSessionExpired(e)
        else if (activeConflict) setActiveJobsError(e instanceof Error ? e.message : 'Could not verify active training status.')
      }
      finally { inFlight = false }
    }
    const timer = window.setInterval(() => void refresh(), 1800)
    return () => window.clearInterval(timer)
  }, [activeJobs.length, activeConflict?.active_job_id, job?.id, job?.status, token, onSessionExpired])
  async function startTraining() {
    if (submissionInFlight.current) {
      repeatedSubmission.current = true
      setActiveJobsError('')
      const active = activeJobs.find((item) => isActiveTrainingStatus(item.status))
      setActiveConflict({active_job_id: active?.id ?? '', active_job_status: active?.status ?? 'pending'})
      void refreshActiveJobs().catch(() => {})
      return
    }
    const active = activeJobs.find((item) => isActiveTrainingStatus(item.status))
    if (active) {
      setActiveJobsError('')
      setActiveConflict({active_job_id: active.id, active_job_status: active.status})
      return
    }
    if (!datasetId || !target || !algorithms.length) return
    if (!acquireSubmissionGuard(submissionInFlight)) return
    repeatedSubmission.current = false
    setBusy(true); setTrainingError('')
    try {
      const created = await createTrainingJob(token, { dataset_id: selectedOption?.type === 'version' ? selectedOption.sourceId : datasetId, ...(selectedOption?.type === 'version' ? {version_id: datasetId} : {}), target_column: target, problem_type: problem.toLowerCase() as 'classification'|'regression', preprocessing_enabled: preprocessing, preprocessing_config: {impute_missing: impute, remove_duplicates: removeDuplicates}, algorithms, test_size: testSize, random_state: randomState })
      refreshSequence.current += 1
      setJob(created); setActiveJobs((current) => [...current.filter((item) => item.id !== created.id), created])
      if (repeatedSubmission.current) setActiveConflict({active_job_id: created.id, active_job_status: created.status})
    } catch (e) {
      const conflict = e instanceof ApiError ? activeTrainingConflictFrom(e) : null
      if (conflict) {
          setActiveConflict(conflict)
          void refreshActiveJobs().catch(() => {})
      } else if (e instanceof ApiError && e.status === 409) {
        setTrainingError(e.message)
      } else if (e instanceof ApiError && e.status === 401) onSessionExpired(e)
      else setTrainingError(e instanceof Error ? e.message : 'Could not start training')
    } finally { releaseSubmissionGuard(submissionInFlight); setBusy(false) }
  }
  async function cancelExistingJob(jobId: string) {
    const existing = activeJobs.find((item) => item.id === jobId)
    if (!existing || !window.confirm(`Cancel training job ${jobId.slice(0, 8)}?`)) return
    setCancellingJobId(jobId)
    try {
      const updated = await cancelTrainingJob(token, jobId)
      refreshSequence.current += 1
      refreshSequence.current += 1
      setActiveJobs((current) => filterActiveTrainingJobs(current.map((item) => item.id === jobId ? updated : item)))
      if (job?.id === jobId) setJob(updated)
      await refreshActiveJobs()
    } catch (e) { setTrainingError(e instanceof Error ? e.message : 'Could not cancel training job') }
    finally { setCancellingJobId(null) }
  }
  if (datasetState === 'loading' || (datasetState === 'ready' && !historyLoaded)) return <><Heading eyebrow="04 — INITIAL TRAINING" title="Build a model" description="Restoring your training workspace."/><div className="upload-loading" role="status">Loading datasets and training history…</div></>
  if (datasetState === 'error') return <><Heading eyebrow="04 — INITIAL TRAINING" title="Build a model" description="Could not load the datasets required for initial training."/><div className="inline-alert" role="alert">{datasetError ?? 'Could not load datasets.'} <button className="text-action" onClick={onRetry}>Retry</button></div></>
  if (!availableDatasets.length && !activeConflict) return <>
    <Heading eyebrow="04 — INITIAL TRAINING" title="Build a model" description="Configure an initial training workflow after uploading a dataset." />
    <section className="workspace-panel"><EmptyState icon="database" title="A dataset is required" text="Upload a dataset before configuring an initial training run." action={<button className="primary-button" onClick={() => onNavigate('Datasets')}>Go to Datasets <Icon name="arrow" size={14}/></button>}/></section>
  </>
  return <>
    <Heading eyebrow="04 — INITIAL TRAINING" title="Build a model" description="Configure and compare real model candidates." />
    {activeConflict && activeJobsError && <div className="training-warning-verification-error" role="alert">Could not verify active training: {activeJobsError}<button className="secondary-button" onClick={() => void refreshActiveJobs().catch(() => {})}>Retry</button><button className="text-action" onClick={() => setActiveConflict(null)}>Close</button></div>}
    {activeConflict && <div className="training-warning-backdrop" role="presentation"><section className="training-warning-dialog" role="alertdialog" aria-modal="true" aria-labelledby="active-training-warning" aria-describedby="active-training-warning-message"><div className="training-warning-icon"><svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true"><path d="M12 3 2.8 19a1.4 1.4 0 0 0 1.2 2h16a1.4 1.4 0 0 0 1.2-2L12 3Z"/><path d="M12 9v5m0 3h.01"/></svg></div><h2 id="active-training-warning">Training already in progress</h2><p id="active-training-warning-message">A training pipeline is already in progress. Please wait until the current training completes or cancel the existing training before starting a new pipeline.</p>{(() => { const existing = activeJobs.find((item) => item.id === activeConflict.active_job_id) ?? activeJobs.find((item) => ['pending','running','cancelling'].includes(item.status)); return existing ? <div className="training-warning-job"><strong>{datasets.find((d) => d.id === existing.dataset_id)?.name ?? existing.dataset_id.slice(0,8)}</strong><span>Algorithm: {existing.current_algorithm ?? existing.algorithms.join(', ')}</span><span>Status: {existing.status} · Progress: {existing.progress_percentage}%</span></div> : <div className="training-warning-job">{activeConflict.active_job_id ? `Job ${activeConflict.active_job_id.slice(0,8)} · ${activeConflict.active_job_status}` : 'Checking active training status…'}</div> })()}<div className="training-warning-actions"><button className="secondary-button" onClick={() => { const existing = activeJobs.find((item) => item.id === activeConflict.active_job_id) ?? activeJobs.find((item) => ['pending','running','cancelling'].includes(item.status)); if (existing) setJob(existing); document.getElementById('active-training-jobs')?.scrollIntoView({behavior:'smooth'}) }}>View active training</button><button className="danger-button" disabled={!activeConflict.active_job_id || !activeJobs.some((item) => item.id === activeConflict.active_job_id) || cancellingJobId === activeConflict.active_job_id} onClick={() => { if (activeConflict.active_job_id) void cancelExistingJob(activeConflict.active_job_id) }}>Cancel active training</button><button className="text-action" onClick={() => setActiveConflict(null)}>Close</button></div></section></div>}
    <section id="active-training-jobs" className="workspace-panel pipeline-step"><h2>Active Training Jobs</h2><p>Persisted jobs continue while you navigate and are restored when Pipeline reopens.</p>{!activeJobs.some((item) => item.job_type === 'initial') ? <p className="muted-note">No active initial training jobs.</p> : <div className="table-scroll"><table className="data-table"><thead><tr><th>Job</th><th>Dataset / task</th><th>Algorithms / current</th><th>Stage</th><th>Status / progress</th><th>Started / elapsed</th><th>Actions</th></tr></thead><tbody>{activeJobs.filter((item) => item.job_type === 'initial').map((item) => { const done = item.experiments.filter((candidate) => ['completed','failed','cancelled'].includes(candidate.status)).length; const lastStage = [...(item.execution_logs ?? [])].reverse().find((entry) => entry.stage)?.stage ?? 'initializing'; const version = visibleVersions.find((v) => v.id === item.source_version_id); const dataName = datasets.find((d) => d.id === item.dataset_id)?.name ?? item.dataset_id.slice(0,8); return <tr key={item.id}><td><code>{item.id.slice(0,8)}</code></td><td>{dataName}{version ? ` · ${version.name} v${version.version_number ?? '?'}` : ''}<br/>{item.problem_type}</td><td>{item.algorithms.join(', ')}<br/>Current: {item.current_algorithm ?? '—'}</td><td>{lastStage.replaceAll('_',' ')}</td><td>{item.status} · {item.progress_percentage}%<br/>{done}/{item.experiments.length} candidates</td><td>{item.started_at ? formatDate(item.started_at) : 'Queued'}<br/>{item.elapsed_seconds ?? 0}s</td><td><button className="text-action" onClick={() => { setJob(item); document.getElementById('active-training-jobs')?.scrollIntoView({behavior:'smooth'}) }}>View details</button>{['pending','running','cancelling'].includes(item.status) && <button className="text-action danger" disabled={cancellingJobId === item.id} onClick={() => void cancelExistingJob(item.id)}>{cancellingJobId === item.id ? 'Cancelling…' : item.status === 'cancelling' ? 'Retry cancel' : 'Cancel'}</button>}</td></tr>})}</tbody></table></div>}</section>
    <div className="pipeline-flow"><section className="workspace-panel pipeline-step"><div className="step-heading"><span>01</span><div><h2>Select dataset</h2><p>Choose an original dataset or a previously saved processed version.</p></div></div><label className="form-field">Training dataset<select value={datasetId} onChange={(event) => setDatasetId(event.target.value)}><option value="">Select a dataset or version</option>{allOptions.map((item) => <option key={item.id} value={item.id}>{item.name} <span style={{ opacity: 0.6 }}>· {item.rows} rows · {item.cols} cols</span></option>)}</select></label>{selectedOption && <p className="muted-note">{selectedOption.type === 'version' ? 'Using a processed version; original source data remains unchanged.' : 'Using the original uploaded dataset.'}</p>}</section>
      <section className="workspace-panel pipeline-step"><div className="step-heading"><span>02</span><div><h2>Preprocessing</h2><p>Original data stays unchanged; preprocessing creates a separate dataset version.</p></div></div><div className="choice-row"><label className={`choice-card ${preprocessing ? 'selected' : ''}`}><input type="radio" checked={preprocessing} onChange={() => setPreprocessing(true)}/><span><strong>Yes, include preprocessing</strong><small>Fit transformations on training data only.</small></span></label><label className={`choice-card ${!preprocessing ? 'selected' : ''}`}><input type="radio" checked={!preprocessing} onChange={() => setPreprocessing(false)}/><span><strong>No, use the original dataset</strong><small>Only validation and safe preparation.</small></span></label></div>{preprocessing && <div className="preprocessing-options"><label><input type="checkbox" checked={impute} onChange={(event) => setImpute(event.target.checked)}/> Fill missing values</label><label><input type="checkbox" checked={removeDuplicates} onChange={(event) => setRemoveDuplicates(event.target.checked)}/> Remove duplicate rows</label></div>}</section>
      <section className="workspace-panel pipeline-step"><div className="step-heading"><span>03</span><div><h2>Problem type</h2><p>Select the task for this training run.</p></div></div><div className="choice-row"><label className={`choice-card ${problem === 'Classification' ? 'selected' : ''}`}><input type="radio" checked={problem === 'Classification'} onChange={() => { setProblem('Classification'); setAlgorithms([]) }}/><span><strong>Classification</strong><small>Predict a category or class.</small></span></label><label className={`choice-card ${problem === 'Regression' ? 'selected' : ''}`}><input type="radio" checked={problem === 'Regression'} onChange={() => { setProblem('Regression'); setAlgorithms([]) }}/><span><strong>Regression</strong><small>Predict a numerical value.</small></span></label></div></section>
      <section className="workspace-panel pipeline-step"><div className="step-heading"><span>04</span><div><h2>Target column</h2><p>Choose the value to predict.</p></div></div><label className="form-field">Target<select value={target} onChange={(event) => setTarget(event.target.value)}><option value="">Select target</option>{(selectedOption?.type === 'version' ? selectedOption.headers : datasets.find((d) => d.id === datasetId)?.headers ?? []).map((h) => <option key={h}>{h}</option>)}</select></label></section>
      <section className="workspace-panel pipeline-step"><div className="step-heading"><span>05</span><div><h2>Select algorithms</h2><p>Choose one or more {problem.toLowerCase()} candidates.</p></div></div><div className="algorithm-grid">{availableAlgorithms.map((algorithm) => <label className={`algorithm-option ${algorithms.includes(algorithm) ? 'selected' : ''}`} key={algorithm}><input type="checkbox" checked={algorithms.includes(algorithm)} onChange={() => toggleAlgorithm(algorithm)}/><span><Icon name={algorithms.includes(algorithm) ? 'check' : 'beaker'} size={16}/>{algorithm}</span></label>)}</div></section>
       <section className="workspace-panel pipeline-step start-step"><div className="step-heading"><span>06</span><div><h2>Training options & review</h2><p>{selectedOption ? `${selectedOption.name} · Target: ${target || 'not selected'} · ${preprocessing ? 'Preprocessing enabled' : 'Original data'} · ${algorithms.length} algorithms selected` : 'Select a dataset and algorithms to review.'}</p></div></div><div className="training-options"><label className="form-field">Test size<input type="number" min="0.1" max="0.5" step="0.05" value={testSize} onChange={(event) => setTestSize(Number(event.target.value))}/><small>Fraction reserved for evaluation (0.1–0.5).</small></label><label className="form-field">Random state<input type="number" min="0" step="1" value={randomState} onChange={(event) => setRandomState(Number(event.target.value))}/><small>Use the same seed to reproduce the split.</small></label></div><button className="primary-button" disabled={!datasetId || !target || !algorithms.length || testSize < 0.1 || testSize > 0.5 || randomState < 0} onClick={() => void startTraining()}><Icon name="workflow" size={16}/>{busy ? 'Starting training…' : 'Start training'}</button>{trainingError && <p className="inline-alert" role="alert">{trainingError}</p>}</section>
       {job && <section id="pipeline-job-details" className="workspace-panel pipeline-step"><h2>Training run · {job.status.replaceAll('_', ' ')}</h2><p>{job.error_message ?? `Job ${job.id} · ${job.elapsed_seconds ?? 0}s elapsed${job.current_algorithm ? ` · Running ${job.current_algorithm}` : ''}`}</p><progress max="100" value={job.progress_percentage}>{job.progress_percentage}%</progress><span>{job.progress_percentage}%</span>{['pending','running','cancelling'].includes(job.status) && <button className="text-action" disabled={cancellingJobId === job.id} onClick={() => void cancelExistingJob(job.id)}>{cancellingJobId === job.id ? 'Cancelling…' : job.status === 'cancelling' ? 'Retry cancel' : 'Cancel training'}</button>}<div className="table-scroll"><table><thead><tr><th>Candidate</th><th>Status</th><th>Duration</th><th>Metrics</th><th>Action</th></tr></thead><tbody>{job.experiments.map((candidate) => <tr key={candidate.id}><td>{candidate.algorithm}{candidate.mlflow_run_id && <small>MLflow run {candidate.mlflow_run_id.slice(0, 8)}</small>}</td><td><strong>{candidate.status}</strong>{candidate.error_message && <small className="candidate-error">{candidate.error_message}</small>}</td><td>{candidate.execution_seconds != null ? `${candidate.execution_seconds.toFixed(2)}s` : '—'}</td><td><CandidateMetrics metrics={candidate.metrics} problemType={job.problem_type} algorithm={candidate.algorithm} status={candidate.status} duration={candidate.execution_seconds} /></td><td>{candidate.status === 'completed' && <button className="secondary-button" onClick={async () => { const name = window.prompt('Model name', candidate.algorithm); if (!name) return; try { await saveTrainingCandidate(token, candidate.id, name); window.alert('Model saved') } catch (e) { setTrainingError(e instanceof Error ? e.message : 'Could not save model') } }}>Save model</button>}</td></tr>)}</tbody></table></div><h3>Candidate comparison</h3><p>Recommended by {job.problem_type === 'classification' ? 'F1 score (higher is better)' : 'RMSE (lower is better)'}. Recommendations never save a model automatically.</p><ol>{[...job.experiments].filter((c) => c.status === 'completed').sort((a,b) => job.problem_type === 'classification' ? Number(b.metrics.f1 ?? -1) - Number(a.metrics.f1 ?? -1) : Number(a.metrics.rmse ?? Infinity) - Number(b.metrics.rmse ?? Infinity)).map((c) => <li key={c.id}>{c.algorithm}: {job.problem_type === 'classification' ? `F1 ${formatMetric(metricValue(c.metrics, 'f1'), 'percent')}` : `RMSE ${formatMetric(metricValue(c.metrics, 'rmse'))}`}</li>)}</ol></section>}
    </div>
  </>
}

function ModelsPage({ token, onSessionExpired }: { token: string; onSessionExpired: (reason: unknown) => void }) {
  const [models, setModels] = useState<SavedModel[]>([])
  const [error, setError] = useState('')
  const [schema, setSchema] = useState<ModelPredictionSchema | null>(null)
  const [values, setValues] = useState<Record<string, string>>({})
  const [result, setResult] = useState<{ predictions: unknown[]; predicted_label?: unknown; predicted_encoded_value?: unknown; probabilities?: Record<string, number>[] | null; probability_pairs?: {class_label: unknown; probability: number}[][] | null; warnings: {row: number; feature: string; value: number; training_min: number | null; training_max: number | null; message: string}[]; version: number } | null>(null)
  const [predicting, setPredicting] = useState(false)
  const [schemaLoading, setSchemaLoading] = useState(false)
  useEffect(() => { void getSavedModels(token).then((r) => setModels(r.items)).catch((e) => { setError(e instanceof Error ? e.message : 'Could not load models'); if (e instanceof ApiError && e.status === 401) onSessionExpired(e) }) }, [token, onSessionExpired])
  async function openPrediction(model: SavedModel) {
    setError(''); setResult(null); setValues({}); setSchemaLoading(true)
    try { setSchema(await getModelPredictionSchema(token, model.id)) }
    catch (e) { setError(e instanceof Error ? e.message : 'Could not load model features') }
    finally { setSchemaLoading(false) }
  }
  async function submitPrediction() {
    if (!schema) return
    const missing = schema.features.filter((feature) => feature.required && (values[feature.name] ?? '').trim() === '')
    if (missing.length) { setError(`Enter values for: ${missing.map((f) => f.name).join(', ')}`); return }
    const row: Record<string, unknown> = {}
    for (const feature of schema.features) {
      const value = values[feature.name]
      if (feature.type === 'number') {
        const number = Number(value)
        if (!Number.isFinite(number)) { setError(`${feature.name} must be a valid number`); return }
        row[feature.name] = number
      } else if (feature.type === 'boolean') row[feature.name] = value === 'true'
      else row[feature.name] = value
    }
    setPredicting(true); setError('')
    try { setResult(await predictWithModel(token, schema.model_id, [row])) }
    catch (e) { setError(e instanceof Error ? e.message : 'Prediction failed') }
    finally { setPredicting(false) }
  }
  return <>
    <Heading eyebrow="05 — MODELS" title="Saved models" description="Candidates you explicitly saved from training runs." action={<span className="count-badge">{models.length} models</span>} />
    {error && <div className="inline-alert" role="alert">{error}</div>}
    {!models.length ? <section className="workspace-panel"><EmptyState icon="beaker" title="No saved models yet" text="Save a completed training candidate from Pipeline to add it here."/></section> : <section className="model-grid">{models.map((model) => <article className="workspace-panel" key={model.id}><h2>{model.name}</h2><p>{model.problem_type} · Dataset {model.source_dataset_id}</p>{model.versions.map((version) => <details key={version.id}><summary>v{version.version_number} · {version.algorithm}</summary><p>Created {formatDate(version.created_at)}</p><CandidateMetrics metrics={version.metrics} problemType={model.problem_type} algorithm={version.algorithm} status="saved" /></details>)}<button className="secondary-button" onClick={() => void openPrediction(model)}>Run prediction</button></article>)}</section>}
    {(schemaLoading || schema) && <div className="prediction-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) setSchema(null) }}><section className="prediction-panel workspace-panel" role="dialog" aria-modal="true" aria-labelledby="prediction-title"><button className="prediction-close text-action" onClick={() => setSchema(null)}>Close</button>{schemaLoading ? <p role="status">Loading model feature schema…</p> : schema && <><div className="eyebrow">MODEL INFERENCE</div><h2 id="prediction-title">Run prediction</h2><div className="prediction-model-meta"><strong>{schema.model_name}</strong><span>{schema.algorithm} · v{schema.version} · {schema.problem_type}</span><span>Dataset: {schema.dataset_name}</span></div><form onSubmit={(event) => { event.preventDefault(); void submitPrediction() }}><div className="prediction-fields">{schema.features.map((feature) => <label className="form-field" key={feature.name}>{feature.name}{feature.type === 'categorical' && feature.categories.length > 0 ? <><select required={feature.required && !feature.allow_custom} value={values[feature.name] ?? ''} onChange={(event) => setValues((old) => ({...old, [feature.name]: event.target.value}))}><option value="">Select {feature.name}</option>{feature.categories.map((choice) => <option key={choice} value={choice}>{choice}</option>)}</select>{feature.allow_custom && <input aria-label={`Custom ${feature.name}`} placeholder="Or enter another category" value={values[feature.name] && !feature.categories.includes(values[feature.name]) ? values[feature.name] : ''} onChange={(event) => setValues((old) => ({...old, [feature.name]: event.target.value}))}/>}</> : feature.type === 'boolean' ? <select required={feature.required} value={values[feature.name] ?? ''} onChange={(event) => setValues((old) => ({...old, [feature.name]: event.target.value}))}><option value="">Choose…</option><option value="true">True</option><option value="false">False</option></select> : <input required={feature.required} type={feature.type === 'number' ? 'number' : 'text'} step={feature.type === 'number' ? 'any' : undefined} value={values[feature.name] ?? ''} onChange={(event) => setValues((old) => ({...old, [feature.name]: event.target.value}))}/>}</label>)}</div>{error && <div className="inline-alert" role="alert">{error}</div>}<div className="prediction-actions"><button type="button" className="secondary-button" disabled={predicting} onClick={() => { setValues({}); setResult(null); setError('') }}>Clear inputs</button><button type="submit" className="primary-button" disabled={predicting || !schema.features.length}>{predicting ? 'Predicting…' : 'Run prediction'}</button></div></form>{result && <div className="prediction-result" role="status"><div className="eyebrow">PREDICTION RESULT</div><strong>Predicted {schema.target_column || (schema.problem_type === 'classification' ? 'class' : 'value')}: {schema.problem_type === 'classification' ? displayClassLabel(result.predicted_label ?? result.predictions[0]) : String(result.predictions[0])}</strong><span>{schema.algorithm} · {schema.model_name} v{result.version}</span>{(result.probability_pairs?.[0] || result.probabilities?.[0]) && <><div className="probability-list">{result.probability_pairs?.[0] ? result.probability_pairs[0].map(({class_label, probability}, index) => <span key={`${String(class_label)}-${index}`}>{displayClassLabel(class_label)}: {(probability * 100).toFixed(1)}%</span>) : Object.entries(result.probabilities![0]).map(([label, probability]) => <span key={label}>{displayClassLabel(label)}: {(probability * 100).toFixed(1)}%</span>)}</div><small>Probabilities are model confidence estimates, not guarantees of correctness.</small></>}{result.warnings.map((warning, index) => <div className="prediction-warning" key={`${warning.row}-${warning.feature}-${index}`} role="status">{warning.message}</div>)}</div>}</>}</section></div>}
  </>
}

function MonitoringPage({ token, onSessionExpired, onNavigate }: { token: string; onSessionExpired: (reason: unknown) => void; onNavigate: (page: Page) => void }) {
  const [trainingJobs, setTrainingJobs] = useState<TrainingJob[]>([])
  const [preprocessingJobs, setPreprocessingJobs] = useState<PreprocessingJobRecord[]>([])
  const [models, setModels] = useState<SavedModel[]>([])
  const [datasets, setDatasets] = useState<DatasetRecord[]>([])
  const [events, setEvents] = useState<OperationalEvent[]>([])
  const [notifications, setNotifications] = useState<OperationalEvent[]>([])
  const [driftReports, setDriftReports] = useState<DriftReport[]>([])
  const [algorithmsByType, setAlgorithmsByType] = useState<{classification: string[]; regression: string[]}>({classification: [], regression: []})
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [actionError, setActionError] = useState('')
  const [actionSuccess, setActionSuccess] = useState('')
  const [selectedModelId, setSelectedModelId] = useState('')
  const [selectedAlgorithms, setSelectedAlgorithms] = useState<string[]>([])
  const [retrainTestSize, setRetrainTestSize] = useState(0.2)
  const [retrainRandomState, setRetrainRandomState] = useState(42)
  const [retrainPreprocessing, setRetrainPreprocessing] = useState(false)
  const [retraining, setRetraining] = useState(false)
  const [cancellingJobId, setCancellingJobId] = useState<string | null>(null)
  const [driftModelId, setDriftModelId] = useState('')
  const [driftDatasetId, setDriftDatasetId] = useState('')
  const [assessingDrift, setAssessingDrift] = useState(false)
  const [comparisons, setComparisons] = useState<Record<string, Awaited<ReturnType<typeof compareTrainingJob>>>>({})
  const loadingRef = useRef(false)
  const selectedModel = models.find((model) => model.id === selectedModelId)
  const selectedProblem = selectedModel?.problem_type === 'regression' ? 'regression' : 'classification'
  const retrainChoices = algorithmsByType[selectedProblem]

  async function loadMonitoring(initial = false) {
    if (loadingRef.current || !token) return
    loadingRef.current = true
    if (initial) setLoading(true)
    setError('')
    try {
      const [jobResult, prepResult, modelResult, datasetResult, eventResult, notificationResult, driftResult, algorithmResult] = await Promise.all([
        getMonitoringJobs(token), getPreprocessingJobs(token), getSavedModels(token), getDatasets(token),
        getMonitoringEvents(token), getMonitoringNotifications(token), getDriftReports(token), getTrainingAlgorithms(token),
      ])
      setTrainingJobs(jobResult.items)
      setPreprocessingJobs(prepResult.items)
      setModels(modelResult.items)
      setDatasets(datasetResult.items)
      setEvents(eventResult.items)
      setNotifications(notificationResult.items)
      setDriftReports(driftResult.items)
      setAlgorithmsByType((current) => JSON.stringify(current) === JSON.stringify(algorithmResult) ? current : algorithmResult)
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason)
      else setError(reason instanceof Error ? reason.message : 'Monitoring information could not be loaded.')
    } finally { loadingRef.current = false; setLoading(false); setRefreshing(false) }
  }

  useEffect(() => {
    void loadMonitoring(true)
    const timer = window.setInterval(() => { void loadMonitoring(false) }, 3500)
    return () => window.clearInterval(timer)
    // The token defines the monitoring session; polling uses the same loader for its lifetime.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token])

  useEffect(() => {
    if (!selectedModel) return
    const params = selectedModel.versions[0]?.training_parameters ?? {}
    const defaultAlgorithm = selectedModel.versions[0]?.algorithm
    setSelectedAlgorithms(defaultAlgorithm && retrainChoices.includes(defaultAlgorithm) ? [defaultAlgorithm] : retrainChoices.slice(0, 1))
    setRetrainTestSize(typeof params.test_size === 'number' ? Number(params.test_size.toPrecision(4)) : 0.2)
    setRetrainRandomState(typeof params.random_state === 'number' ? params.random_state : 42)
    setRetrainPreprocessing(typeof params.preprocessing_enabled === 'boolean' ? params.preprocessing_enabled : false)
  }, [selectedModelId, algorithmsByType])

  async function handleTrainingCancel(job: TrainingJob) {
    if (!window.confirm(`Cancel ${job.job_type} job ${job.id.slice(0, 8)}?`)) return
    setCancellingJobId(job.id)
    try { await cancelTrainingJob(token, job.id); await loadMonitoring() }
    catch (reason) { if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason); else setActionError(reason instanceof Error ? reason.message : 'Could not cancel training job.') }
    finally { setCancellingJobId(null) }
  }

  async function handlePreprocessingCancel(job: PreprocessingJobRecord) {
    if (!window.confirm(`Cancel preprocessing job ${job.id.slice(0, 8)}?`)) return
    try { await cancelPreprocessingJob(token, job.id); await loadMonitoring() }
    catch (reason) { if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason); else setActionError(reason instanceof Error ? reason.message : 'Could not cancel preprocessing job.') }
  }

  async function handlePreprocessingRetry(job: PreprocessingJobRecord) {
    try { await retryPreprocessingJob(token, job.id); await loadMonitoring() }
    catch (reason) { if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason); else setActionError(reason instanceof Error ? reason.message : 'Could not retry preprocessing job.') }
  }

  async function handleRetraining(event: React.FormEvent) {
    event.preventDefault()
    if (!selectedModel || !selectedAlgorithms.length) return
    setRetraining(true); setActionError('')
    try {
      const params = selectedModel.versions[0]?.training_parameters ?? {}
      const job = await retrainSavedModel(token, selectedModel.id, {
        algorithms: selectedAlgorithms, test_size: retrainTestSize, random_state: retrainRandomState,
        preprocessing_enabled: retrainPreprocessing,
        preprocessing_config: (params.preprocessing_config as Record<string, unknown> | undefined) ?? {},
      })
      setActionSuccess(`Retraining job ${job.id.slice(0, 8)} was created. A completed job makes candidates available for review; a new model version is created only after you save one.`)
      await loadMonitoring()
    } catch (reason) { if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason); else setActionError(reason instanceof Error ? reason.message : 'Retraining could not be started.') }
    finally { setRetraining(false) }
  }

  async function handleCompare(job: TrainingJob) {
    setActionError('')
    try { const result = await compareTrainingJob(token, job.id); setComparisons((old) => ({...old, [job.id]: result})) }
    catch (reason) { if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason); else setActionError(reason instanceof Error ? reason.message : 'Candidate comparison could not be loaded.') }
  }

  async function handleSaveCandidate(job: TrainingJob, candidateId: string, algorithm: string) {
    const model = job.job_type === 'retraining' ? models.find((item) => item.id === job.source_model_id) : undefined
    const suggestedName = model?.name ?? `${algorithm} model`
    const name = window.prompt(model ? `Save as a new version of “${model.name}”` : 'Name this saved model', suggestedName)
    if (!name?.trim()) return
    try {
      const saved = await saveTrainingCandidate(token, candidateId, name.trim(), model?.id)
      const newestVersion = saved.versions[0]?.version_number
      setActionSuccess(model
        ? `${model.name} v${newestVersion ?? 'new'} is saved and available in Models. Previous versions were preserved.`
        : `${saved.name} was saved and is available in Models.`)
      await loadMonitoring()
    }
    catch (reason) { if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason); else setActionError(reason instanceof Error ? reason.message : 'Candidate could not be saved.') }
  }

  async function handleReadNotification(event: OperationalEvent) {
    try {
      const updated = await markMonitoringNotificationRead(token, event.id)
      setNotifications((current) => current.map((item) => item.id === updated.id ? updated : item))
      setEvents((current) => current.map((item) => item.id === updated.id ? updated : item))
    } catch (reason) { if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason); else setActionError(reason instanceof Error ? reason.message : 'Notification could not be updated.') }
  }

  async function handleClearJobs() {
    const terminalCount = trainingJobs.filter((job) => !['pending','running','cancelling'].includes(job.status)).length
    if (!window.confirm(`Clear ${terminalCount} completed/failed training job(s) from this monitoring view? Training results, saved models, versions, datasets and MLflow artifacts will be preserved.`)) return
    setActionError(''); setActionSuccess('')
    try {
      const result = await clearMonitoringJobHistory(token)
      setActionSuccess(`${result.cleared_count} terminal job(s) were cleared from monitoring history.${result.active_count ? ` ${result.active_count} active job(s) were kept because they are still running.` : ''}`)
      await loadMonitoring()
    } catch (reason) { if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason); else setActionError(reason instanceof Error ? reason.message : 'Could not clear job history.') }
  }

  async function handleClearNotifications() {
    if (!window.confirm('Clear all notifications from this account? Training jobs, saved models and model versions will remain unchanged.')) return
    setActionError(''); setActionSuccess('')
    try {
      const result = await clearMonitoringNotifications(token)
      setNotifications([])
      setActionSuccess(`${result.cleared_count} notification(s) cleared.`)
      await loadMonitoring()
    } catch (reason) { if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason); else setActionError(reason instanceof Error ? reason.message : 'Could not clear notifications.') }
  }

  async function handleClearNotification(event: OperationalEvent) {
    if (!window.confirm(`Clear notification “${event.title}”? This will not affect the related job or model.`)) return
    try {
      await clearMonitoringNotification(token, event.id)
      setNotifications((current) => current.filter((item) => item.id !== event.id))
      setActionSuccess('Notification cleared.')
    } catch (reason) { if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason); else setActionError(reason instanceof Error ? reason.message : 'Could not clear notification.') }
  }

  async function handleClearActivity() {
    if (!window.confirm('Clear this account’s activity history? Training results, jobs, saved models, versions and notifications will be preserved.')) return
    setActionError(''); setActionSuccess('')
    try {
      const result = await clearMonitoringActivity(token)
      setEvents([])
      setActionSuccess(`${result.cleared_count} activity record(s) cleared.`)
      await loadMonitoring()
    } catch (reason) { if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason); else setActionError(reason instanceof Error ? reason.message : 'Could not clear activity history.') }
  }

  async function handleDriftAssessment(event: React.FormEvent) {
    event.preventDefault()
    if (!driftModelId || !driftDatasetId) return
    setAssessingDrift(true); setActionError('')
    try {
      const report = await createDriftAssessment(token, driftModelId, driftDatasetId)
      setDriftReports((current) => [report, ...current.filter((item) => item.id !== report.id)])
      await loadMonitoring()
    } catch (reason) { if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason); else setActionError(reason instanceof Error ? reason.message : 'Drift assessment failed.') }
    finally { setAssessingDrift(false) }
  }

  const activeJobs = trainingJobs.filter((job) => isActiveTrainingStatus(job.status)).length
  const completedJobs = trainingJobs.filter((job) => job.status === 'completed').length
  const failedJobs = trainingJobs.filter((job) => ['failed','partially_completed'].includes(job.status)).length
  return <>
    <Heading eyebrow="06 — OPERATIONS" title="System activity" description="Monitor training runs, model quality, drift, and operational events." action={
      <button className="secondary-button" onClick={() => { setRefreshing(true); void loadMonitoring() }} disabled={refreshing || loading}>
        <Icon name="refresh" size={14} /> {refreshing ? 'Refreshing…' : 'Refresh'}
      </button>
    } />
    {error && <div className="inline-alert" role="alert">{error}<button className="text-action" onClick={() => void loadMonitoring(true)}>Retry</button></div>}
    {actionError && <div className="inline-alert" role="alert">{actionError}<button className="text-action" onClick={() => setActionError('')}>Dismiss</button></div>}
    {actionSuccess && <div className="inline-success" role="status">{actionSuccess}<button className="text-action" onClick={() => setActionSuccess('')}>Dismiss</button>{actionSuccess.includes('available in Models') && <button className="text-action" onClick={() => onNavigate('Models')}>Open Models</button>}</div>}
    {loading ? <section className="workspace-panel"><p role="status">Loading operational data…</p></section> : <>
      <div className="metric-grid"><Metric label="ACTIVE TRAINING" value={String(activeJobs)}/><Metric label="COMPLETED JOBS" value={String(completedJobs)}/><Metric label="FAILED / PARTIAL" value={String(failedJobs)}/><Metric label="UNREAD ALERTS" value={String(notifications.filter((item) => !item.is_read).length)}/></div>

      <section className="workspace-panel monitoring-panel">
        <div className="panel-title"><div><h2>Training and retraining jobs</h2><p>Progress, candidate outcomes, persisted logs, and user-owned job details. Refreshes automatically while open.</p>{activeJobs > 0 && <small className="config-note">{activeJobs} active job(s) cannot be cleared while pending, running, or cancelling.</small>}</div><button className="text-action danger" disabled={!trainingJobs.some((job) => !['pending','running','cancelling'].includes(job.status))} onClick={() => void handleClearJobs()}>Clear history</button></div>
        {!trainingJobs.length ? <EmptyState icon="activity" title="No training jobs yet" text="Start an initial model training run from Pipeline or retrain a saved model below."/> : <div className="monitoring-job-list">{trainingJobs.map((job) => {
          const dataset = datasets.find((item) => item.id === job.dataset_id)
          const sourceModel = models.find((item) => item.id === job.source_model_id)
          const comparison = comparisons[job.id]
          const recommended = comparison?.recommended_candidate_id
          return <article className="monitoring-job-card" key={job.id}>
            <div className="monitoring-job-top"><div><strong>{job.job_type === 'retraining' ? `Retraining · ${sourceModel?.name ?? 'Saved model'}` : 'Initial training'}</strong><small>{dataset?.name ?? `Dataset ${job.dataset_id.slice(0, 8)}`} · {job.problem_type} · {new Date(job.created_at).toLocaleString()}</small></div><span className={`monitor-status status-${job.status}`}>{job.status.replaceAll('_', ' ')}</span></div>
            <div className="monitoring-job-meta"><span>Job <code>{job.id.slice(0, 8)}</code></span><span>Algorithms: {job.algorithms.join(', ')}</span>{job.current_algorithm && <span>Running: {job.current_algorithm}</span>}<span>{job.elapsed_seconds != null ? `${job.elapsed_seconds.toFixed(1)}s elapsed` : 'Duration pending'}</span></div>
            <div className="monitoring-progress"><progress max="100" value={job.progress_percentage}/><span>{job.progress_percentage}%</span>{['pending','running','cancelling'].includes(job.status) && <button className="text-action danger" disabled={cancellingJobId === job.id} onClick={() => void handleTrainingCancel(job)}>{cancellingJobId === job.id ? 'Cancelling…' : job.status === 'cancelling' ? 'Retry cancel' : 'Cancel'}</button>}</div>
            {job.error_message && <p className="candidate-error">{job.error_message}</p>}
            {job.job_type === 'retraining' && ['completed','partially_completed'].includes(job.status) && <p className="config-note">Retraining finished. Successful candidates are ready below. No new model version exists until you explicitly save a candidate.</p>}
            <details className="monitoring-details"><summary>Job details, logs, and {job.experiments.length} candidate(s)</summary>
      <div className="table-scroll"><table className="data-table"><thead><tr><th>Candidate</th><th>Status</th><th>Duration</th><th>Evaluation</th><th>Action</th></tr></thead><tbody>{job.experiments.map((candidate) => <tr key={candidate.id}><td>{candidate.algorithm}{candidate.mlflow_run_id && <small>MLflow {candidate.mlflow_run_id.slice(0, 8)}</small>}</td><td><strong>{candidate.status.replaceAll('_', ' ')}</strong>{candidate.error_message && <small className="candidate-error">{candidate.error_message}</small>}</td><td>{formatMetric(candidate.execution_seconds, 'seconds')}</td><td>{candidate.status === 'completed' ? <CandidateMetrics metrics={candidate.metrics} problemType={job.problem_type} algorithm={candidate.algorithm} status={candidate.status} duration={candidate.execution_seconds} /> : <span>{candidate.error_message || `No evaluation available for this ${candidate.status.replaceAll('_', ' ')} candidate.`}</span>}</td><td>{candidate.status === 'completed' && <button className="secondary-button" onClick={() => void handleSaveCandidate(job, candidate.id, candidate.algorithm)}>Save{job.job_type === 'retraining' ? ' new version' : ' model'}</button>}</td></tr>)}</tbody></table></div>
              {job.execution_logs.length > 0 && <div className="monitoring-logs"><strong>Execution log</strong>{job.execution_logs.map((entry, index) => <p key={`${entry.time}-${index}`}><time>{new Date(entry.time).toLocaleTimeString()}</time> {entry.message}</p>)}</div>}
              <button className="text-action" onClick={() => void handleCompare(job)}>Compare candidates</button>
              {comparison && <div className="comparison-summary"><strong>Recommendation: {comparison.recommended_candidate_id ? comparison.candidates.find((item) => item.id === recommended)?.algorithm : 'Unavailable'}</strong><span>{comparison.primary_metric} · {comparison.direction === 'maximize' ? 'higher is better' : 'lower is better'} · recommendation only</span><div className="table-scroll"><table className="data-table"><thead><tr><th>Algorithm</th><th>Status</th><th>{comparison.primary_metric}</th><th>Result</th></tr></thead><tbody>{comparison.candidates.map((candidate) => <tr key={candidate.id}><td>{candidate.algorithm}</td><td>{candidate.status.replaceAll('_', ' ')}</td><td>{formatMetric(candidate.metrics[comparison.primary_metric], ['accuracy','precision','recall','f1','roc_auc'].includes(comparison.primary_metric) ? 'percent' : 'number')}</td><td>{candidate.id === recommended ? 'Recommended' : candidate.error_message ?? '—'}</td></tr>)}</tbody></table></div></div>}
            </details>
          </article>
        })}</div>}
      </section>

      <section className="workspace-panel monitoring-panel">
        <div className="panel-title"><div><h2>Retrain a saved model</h2><p>Retraining creates a separate job. Saving a candidate adds a new version and preserves existing versions.</p></div></div>
        {!models.length ? <EmptyState icon="beaker" title="No saved models available" text="Save a completed candidate from Pipeline before starting operational retraining."/> : <form className="monitoring-form" onSubmit={(event) => void handleRetraining(event)}>
          <label className="form-field">Saved model<select required value={selectedModelId} onChange={(event) => setSelectedModelId(event.target.value)}><option value="">Choose a model</option>{models.map((model) => <option key={model.id} value={model.id}>{model.name} · {model.problem_type} · v{model.versions[0]?.version_number ?? '—'}</option>)}</select></label>
          {selectedModel && <><p className="config-note">Source: {datasets.find((item) => item.id === selectedModel.source_dataset_id)?.name ?? selectedModel.source_dataset_id} · Task: {selectedModel.problem_type} · Target: {String(selectedModel.versions[0]?.training_parameters.target_column ?? 'stored source configuration')}</p><div className="algorithm-grid">{retrainChoices.map((algorithm) => <label className={`algorithm-option ${selectedAlgorithms.includes(algorithm) ? 'selected' : ''}`} key={algorithm}><input type="checkbox" checked={selectedAlgorithms.includes(algorithm)} onChange={() => setSelectedAlgorithms((current) => current.includes(algorithm) ? current.filter((item) => item !== algorithm) : [...current, algorithm])}/><span>{algorithm}</span></label>)}</div><div className="training-options"><label className="form-field">Test size<input type="number" min="0.1" max="0.5" step="0.05" value={retrainTestSize} onChange={(event) => setRetrainTestSize(Number(event.target.value))}/></label><label className="form-field">Random state<input type="number" min="0" step="1" value={retrainRandomState} onChange={(event) => setRetrainRandomState(Number(event.target.value))}/></label><label className="preprocessing-toggle"><input type="checkbox" checked={retrainPreprocessing} onChange={(event) => setRetrainPreprocessing(event.target.checked)}/> Reuse saved preprocessing setting</label></div><button className="primary-button" disabled={retraining || !selectedAlgorithms.length}>{retraining ? 'Starting retraining…' : 'Start retraining'}</button></>}
        </form>}
      </section>

      <section className="workspace-panel monitoring-panel">
        <div className="panel-title"><div><h2>Model performance</h2><p>Evaluation metrics persisted with saved model versions.</p></div></div>
        {!models.length ? <EmptyState icon="chart" title="No saved model metrics" text="Metrics appear after a candidate is explicitly saved from a training run."/> : <div className="model-performance-list">{models.map((model) => <article key={model.id}><div><strong>{model.name}</strong><small>{model.problem_type} · {datasets.find((item) => item.id === model.source_dataset_id)?.name ?? 'Source dataset'} · {model.versions.length} version(s)</small></div>{model.versions.map((version) => <details key={version.id}><summary>v{version.version_number} · {version.algorithm} · {new Date(version.created_at).toLocaleDateString()}</summary><div className="performance-metrics">{(model.problem_type === 'classification' ? ['accuracy','precision','recall','f1','roc_auc'] : ['mae','mse','rmse','r2']).map((name) => <span key={name}><small>{name.toUpperCase()}</small><strong>{formatMetric(version.metrics[name], model.problem_type === 'classification' && ['accuracy','precision','recall','f1','roc_auc'].includes(name) ? 'percent' : 'number')}</strong></span>)}</div></details>)}</article>)}</div>}
      </section>

      <section className="workspace-panel monitoring-panel">
        <div className="panel-title"><div><h2>Data drift assessment</h2><p>Compare an owned dataset against the exact training data for a saved model. Reports use real per-feature statistical tests.</p></div></div>
        {!models.length || !datasets.length ? <EmptyState icon="activity" title="Drift assessment needs a model and data" text="Save a model and upload a current dataset to compare distributions."/> : <form className="monitoring-form monitoring-inline-form" onSubmit={(event) => void handleDriftAssessment(event)}><label className="form-field">Model<select required value={driftModelId} onChange={(event) => setDriftModelId(event.target.value)}><option value="">Select saved model</option>{models.map((model) => <option key={model.id} value={model.id}>{model.name}</option>)}</select></label><label className="form-field">Current dataset<select required value={driftDatasetId} onChange={(event) => setDriftDatasetId(event.target.value)}><option value="">Select comparison dataset</option>{datasets.map((dataset) => <option key={dataset.id} value={dataset.id}>{dataset.name}</option>)}</select></label><button className="secondary-button" disabled={assessingDrift || !driftModelId || !driftDatasetId}>{assessingDrift ? 'Assessing…' : 'Assess drift'}</button></form>}
        {!driftReports.length ? <EmptyState icon="chart" title="No drift assessments yet" text="No alert is shown until a statistical comparison has been run."/> : <div className="drift-report-list">{driftReports.map((report) => <details key={report.id}><summary><span className={`monitor-status status-${report.status}`}>{report.status.replaceAll('_', ' ')}</span> · {report.severity} · {new Date(report.created_at).toLocaleString()} · {report.result.drifted_feature_count}/{report.result.evaluated_feature_count} features</summary>{report.result.compatibility?.message && <p className={report.result.compatibility.compatible ? 'config-note' : 'candidate-error'}>{report.result.compatibility.message}</p>}<div className="table-scroll"><table className="data-table"><thead><tr><th>Feature</th><th>Method</th><th>Statistic</th><th>p-value</th><th>Drift</th></tr></thead><tbody>{report.result.features.map((feature) => <tr key={feature.feature}><td>{feature.feature}</td><td>{feature.method}</td><td>{feature.statistic == null ? 'Unavailable' : feature.statistic.toFixed(4)}</td><td>{feature.p_value == null ? 'Unavailable' : feature.p_value.toPrecision(3)}</td><td>{feature.drifted == null ? feature.message ?? 'Not evaluated' : feature.drifted ? 'Detected' : 'Not detected'}</td></tr>)}</tbody></table></div><p className="config-note">Model prediction drift: {report.result.model_prediction_drift?.available ? report.result.model_prediction_drift.drifted ? `Detected (p=${report.result.model_prediction_drift.p_value?.toPrecision(3) ?? "unavailable"})` : `Not detected (p=${report.result.model_prediction_drift.p_value?.toPrecision(3) ?? "unavailable"})` : report.result.model_prediction_drift?.message ?? "Unavailable"}</p><small>{report.result.limitations}</small></details>)}</div>}
      </section>

      <div className="monitoring-columns">
        <section className="workspace-panel monitoring-panel"><div className="panel-title"><div><h2>Notifications</h2><p>Persistent training and drift alerts · {notifications.filter((item) => !item.is_read).length} unread.</p></div><button className="text-action danger" disabled={!notifications.length} onClick={() => void handleClearNotifications()}>Clear all</button></div>{!notifications.length ? <EmptyState icon="bell" title="No notifications" text="Training lifecycle and detected drift events will appear here."/> : <div className="operational-event-list">{notifications.map((item) => <article className={item.is_read ? '' : 'unread'} key={item.id}><span className={`event-marker severity-${item.severity}`}/><div><strong>{item.title}</strong><p>{item.description}</p><small>{new Date(item.created_at).toLocaleString()} · {item.status}</small></div>{item.entity_type === 'model_version' && <button className="text-action" onClick={() => onNavigate('Models')}>Open model</button>}{!item.is_read && <button className="text-action" onClick={() => void handleReadNotification(item)}>Mark read</button>}<button className="text-action danger" onClick={() => void handleClearNotification(item)}>Clear</button></article>)}</div>}</section>
        <section className="workspace-panel monitoring-panel"><div className="panel-title"><div><h2>Activity history</h2><p>Persistent events for this account.</p></div><button className="text-action danger" disabled={!events.length} onClick={() => void handleClearActivity()}>Clear history</button></div>{!events.length ? <EmptyState icon="clock" title="No activity recorded" text="New training, retraining, notification, and drift events will be recorded here."/> : <div className="operational-event-list">{events.map((item) => <article key={item.id}><span className={`event-marker severity-${item.severity}`}/><div><strong>{item.title}</strong><p>{item.description}</p><small>{new Date(item.created_at).toLocaleString()} · {item.status}</small></div></article>)}</div>}</section>
      </div>

      {!!preprocessingJobs.length && <section className="workspace-panel monitoring-panel"><details><summary>Preprocessing jobs ({preprocessingJobs.length})</summary><div className="table-scroll"><table className="data-table"><thead><tr><th>Job</th><th>Dataset</th><th>Mode</th><th>Status</th><th>Progress</th><th>Started</th><th>Actions</th></tr></thead><tbody>{preprocessingJobs.map((job) => <tr key={job.id}><td><code>{job.id.slice(0, 8)}</code></td><td>{datasets.find((item) => item.id === job.dataset_id)?.name ?? job.dataset_id.slice(0, 8)}</td><td>{job.mode}</td><td>{job.status}</td><td>{job.progress_percentage}%</td><td>{new Date(job.start_time).toLocaleString()}</td><td>{['queued','running'].includes(job.status) ? <button className="text-action danger" onClick={() => void handlePreprocessingCancel(job)}>Cancel</button> : ['failed','cancelled'].includes(job.status) ? <button className="text-action" onClick={() => void handlePreprocessingRetry(job)}>Retry</button> : '—'}</td></tr>)}</tbody></table></div></details></section>}
    </>}
  </>
}

type AuthUser = ApiUser

type AuthMode = 'signin' | 'signup'

type ExperienceState =
  | 'LANDING_IDLE'
  | 'AUTH_ENTERING'
  | 'AUTH_IDLE'
  | 'AUTH_READING'
  | 'AUTH_SUBMITTING'
  | 'AUTH_ERROR'
  | 'AUTH_SUCCESS'
  | 'AUTH_EXITING'
  | 'WELCOME_SPEAKING'
  | 'WELCOME_COMPLETE'
  | 'FIGURE_EXITING'
  | 'WORKSPACE_ENTERING'
  | 'WORKSPACE_READY'

const authEmailPattern = /^[^\s@]+@[^\s@]+\.[^\s@]+$/

function passwordStrength(password: string) {
  if (password.length < 8) return 0
  let score = 1
  if (password.length >= 12) score += 1
  if (/[a-z]/.test(password) && /[A-Z]/.test(password)) score += 1
  if (/[\d\W_]/.test(password)) score += 1
  return Math.min(score, 4)
}

function TypewriterWelcome({ onComplete }: { onComplete: () => void }) {
  const [visibleText, setVisibleText] = useState('')
  const completeRef = useRef(onComplete)
  completeRef.current = onComplete
  const message = "Let's turn curiosity into intelligence."

  useEffect(() => {
    let index = 0
    let timer = 0
    let active = true
    const typeNext = () => {
      if (!active) return
      index += 1
      setVisibleText(message.slice(0, index))
      if (index >= message.length) {
        completeRef.current()
        return
      }
      const typedCharacter = message[index - 1]
      const punctuationPause = typedCharacter === ',' ? 190 : typedCharacter === '.' ? 280 : 0
      timer = window.setTimeout(typeNext, 47 + punctuationPause)
    }
    timer = window.setTimeout(typeNext, 100)
    return () => { active = false; window.clearTimeout(timer) }
  }, [message])

  const finished = visibleText.length === message.length
  return <div className="welcome-message-reserve">
    <p className="welcome-typewriter" aria-hidden="true">{visibleText}{!finished && <span className="welcome-caret"/>}</p>
    {finished && <span className="sr-only" role="status">{message}</span>}
  </div>
}

function AuthDialog({ onAuthenticate, initialMode = 'signin', active, onActivity, onModeChange, onBackHome, transitionState, onFormExited }: { onAuthenticate: (mode: 'signin' | 'signup', username: string, email: string, password: string) => Promise<void>; initialMode?: AuthMode; active: boolean; onActivity: (activity: 'reading' | 'thinking' | 'error' | 'idle') => void; onModeChange: (mode: AuthMode) => void; onBackHome: () => void; transitionState: ExperienceState; onFormExited: () => void }) {
  const [mode, setMode] = useState<AuthMode>(initialMode)
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [showConfirmPassword, setShowConfirmPassword] = useState(false)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const submitting = useRef(false)
  const formExiting = transitionState === 'AUTH_EXITING'
  const formLocked = loading || formExiting || transitionState === 'AUTH_SUCCESS'
  useEffect(() => { setMode(initialMode) }, [initialMode])
  const score = passwordStrength(password)
  const strengthHint = score === 0
    ? 'Use 8 or more characters with a mix of letters, numbers, and symbols.'
    : score === 1 ? 'Weak password — add more characters or variety.'
    : score === 2 ? 'Fair password — add a number or symbol.'
    : score === 3 ? 'Good password.'
    : 'Strong password.'
  const heading = mode === 'signin' ? 'Welcome back' : 'Build something intelligent'
  const subtitle = mode === 'signin' ? 'Sign in to your ML workspace.' : 'Your journey from data to discovery starts here.'
  const eyebrow = mode === 'signin' ? 'YOUR ML WORKSPACE' : 'GET STARTED'
  const submitLabel = mode === 'signin' ? 'Sign in' : 'Create account'
  const busyLabel = mode === 'signin' ? 'Signing in…' : 'Creating account…'

  function changeMode(next: AuthMode) {
    onActivity('idle')
    onModeChange(next)
    setMode(next)
    setError('')
    setPassword('')
    setConfirmPassword('')
    setShowPassword(false)
    setShowConfirmPassword(false)
    if (next !== 'signup') setUsername('')
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault()
    if (submitting.current || formLocked) return
    setError('')
    const trimmedEmail = email.trim()
    if (mode === 'signup' && !username.trim()) { setError('Enter your full name.'); onActivity('error'); return }
    if (!trimmedEmail) { setError('Enter your email address.'); onActivity('error'); return }
    if (!authEmailPattern.test(trimmedEmail)) { setError('Enter a valid email address.'); onActivity('error'); return }
    if (!password) { setError('Enter your password.'); onActivity('error'); return }
    if (mode === 'signup' && password.length < 8) { setError('Password must be at least 8 characters.'); onActivity('error'); return }
    if (mode === 'signup' && password !== confirmPassword) { setError('Passwords do not match.'); onActivity('error'); return }
    submitting.current = true
    setLoading(true)
    onActivity('thinking')
    try {
      await onAuthenticate(mode, username.trim(), trimmedEmail, password)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Authentication failed. Please try again.')
      onActivity('error')
    } finally {
      submitting.current = false
      setLoading(false)
    }
  }

  return <div className={`auth-backdrop ${active ? 'auth-active' : ''} ${formExiting ? 'auth-exiting' : ''}`} aria-hidden={!active}>
    <div className="auth-shell">
      <section className="auth-brand-panel"><BrandLogo variant="white" size="auth" label="Autonomous ML orbital sphere"/><span className="auth-brand-wordmark">Autonomous ML<br/>Engineer</span><span className="auth-brand-description">A shared workspace for data, models, and the work between them.</span><span className="auth-brand-index">ENGINEERING INTELLIGENCE · 001</span></section>
      <section className={`auth-card${error ? ' has-auth-error' : ''}`} role="region" aria-labelledby="auth-title" aria-busy={loading} inert={!active || formLocked} onTransitionEnd={(event) => { if (event.target === event.currentTarget && event.propertyName === 'transform' && formExiting) onFormExited() }}>
        <div className="auth-public-top"><BrandLogo variant="white" size="sidebar" label="Autonomous ML Engineer"/><button type="button" onClick={onBackHome} disabled={formLocked}>← Back to home</button></div>
        <div className="auth-content" key={mode}>
        <div className="auth-heading">
          <div className="eyebrow">{eyebrow}</div>
          <h1 id="auth-title">{heading}<span className="heading-period">.</span></h1>
          <p className="auth-subtitle">{subtitle}</p>
        </div>
        <form className="auth-form" onSubmit={submit} noValidate>
          {mode === 'signup' && <AuthInput id="auth-name" label="Full name" icon="user" value={username} onChange={(value) => { setUsername(value); setError(''); onActivity('reading') }} autoComplete="name" maxLength={80} placeholder="Ada Lovelace"/>}
          <AuthInput id="auth-email" label="Email address" icon="mail" type="email" value={email} onChange={(value) => { setEmail(value); setError(''); onActivity('reading') }} autoComplete="email" placeholder="Enter your email"/>
          <div className="auth-field">
            <div className="auth-label-row">
              <label htmlFor="auth-password">Password</label>
            </div>
            <AuthInput id="auth-password" label="" icon="lock" type={showPassword ? 'text' : 'password'} value={password} onChange={(value) => { setPassword(value); setError(''); onActivity('reading') }} autoComplete={mode === 'signin' ? 'current-password' : 'new-password'} placeholder={mode === 'signin' ? 'Enter your password' : 'Create a password'} trailing={<button type="button" className="auth-reveal" onClick={() => setShowPassword((visible) => !visible)} aria-label={showPassword ? 'Hide password' : 'Show password'} aria-pressed={showPassword}><Icon name={showPassword ? 'eye-off' : 'eye'} size={17}/></button>}/>
            {mode === 'signup' && <div className="password-strength" data-level={score}>
              <div className="strength-bars" aria-hidden="true"><span/><span/><span/><span/></div>
              <p className="strength-meta" aria-live="polite">{strengthHint}</p>
            </div>}
          </div>
          {mode === 'signin' && <p className="auth-recovery-note">For a password reset, contact your workspace administrator.</p>}
          {mode === 'signup' && <AuthInput id="auth-confirm-password" label="Confirm password" icon="lock" type={showConfirmPassword ? 'text' : 'password'} value={confirmPassword} onChange={(value) => { setConfirmPassword(value); setError(''); onActivity('reading') }} autoComplete="new-password" placeholder="Re-enter your password" trailing={<button type="button" className="auth-reveal" onClick={() => setShowConfirmPassword((visible) => !visible)} aria-label={showConfirmPassword ? 'Hide password' : 'Show password'} aria-pressed={showConfirmPassword}><Icon name={showConfirmPassword ? 'eye-off' : 'eye'} size={17}/></button>}/>}
          {error && <div className="auth-alert auth-alert-error" role="alert">{error}</div>}
          <button className="primary-button auth-submit" type="submit" disabled={formLocked}>
            {loading ? <><span className="auth-spinner" aria-hidden="true"/>{busyLabel}</> : <>{submitLabel}<Icon name="arrow" size={16}/></>}
          </button>
        </form>
        {mode === 'signin' ? <div className="auth-switch">Don't have an account? <button type="button" disabled={formLocked} onClick={() => changeMode('signup')}>Create account</button></div> : <div className="auth-switch">Already have an account? <button type="button" disabled={formLocked} onClick={() => changeMode('signin')}>Sign in</button></div>}
        <p className="auth-footnote"><Icon name="lock" size={13}/>Your sign-in stays available in this browser tab.</p>
        </div>
      </section>
    </div>
  </div>
}

function PublicLanding({ view, onAuthenticate, activity, onActivity, onModeChange, onBackHome, onAuthenticateRequest, transitionState, onAuthFormExited, onFigureCentered, onWelcomeComplete, onWelcomeFadeComplete, onSkipIntro, onRendererUnavailable }: { view: AuthMode | null; onAuthenticate: (mode: AuthMode) => void; activity: 'idle' | 'reading' | 'thinking' | 'error'; onActivity: (activity: 'reading' | 'thinking' | 'error' | 'idle') => void; onModeChange: (mode: AuthMode) => void; onBackHome: () => void; onAuthenticateRequest: (mode: 'signin' | 'signup', username: string, email: string, password: string) => Promise<void>; transitionState: ExperienceState; onAuthFormExited: () => void; onFigureCentered: () => void; onWelcomeComplete: () => void; onWelcomeFadeComplete: () => void; onSkipIntro: () => void; onRendererUnavailable: () => void }) {
  const particlePointer = useRef({ x: 0, y: 0, on: false })
  const positionRef = useRef(0.5)

  const welcomeActive = transitionState === 'WELCOME_SPEAKING' || transitionState === 'WELCOME_COMPLETE' || transitionState === 'FIGURE_EXITING'
  const authSceneActive = Boolean(view) || transitionState === 'WORKSPACE_ENTERING'
  const authDialogVisible = Boolean(view) && ['AUTH_ENTERING', 'AUTH_IDLE', 'AUTH_READING', 'AUTH_SUBMITTING', 'AUTH_ERROR', 'AUTH_SUCCESS', 'AUTH_EXITING'].includes(transitionState)
  const particleState = welcomeActive ? (transitionState === 'WELCOME_SPEAKING' ? 'speaking' : 'idle') : activity
  const skipVisible = transitionState === 'AUTH_EXITING' || welcomeActive
  const figureCentered = ['AUTH_EXITING', 'WELCOME_SPEAKING', 'WELCOME_COMPLETE', 'FIGURE_EXITING', 'WORKSPACE_ENTERING'].includes(transitionState)
  const figurePositionClass = view && !figureCentered ? 'is-auth-right' : 'is-centered'

  return <main className={`public-landing public-experience ${authSceneActive ? 'public-auth-active' : ''} ${transitionState === 'WORKSPACE_ENTERING' ? 'public-workspace-entering' : ''} ${transitionState === 'FIGURE_EXITING' || transitionState === 'WORKSPACE_ENTERING' ? 'public-figure-exiting' : ''}`} onPointerMove={(event) => { if (event.pointerType !== 'touch') particlePointer.current = { x: event.clientX, y: event.clientY, on: true } }} onPointerLeave={() => { particlePointer.current = { ...particlePointer.current, on: false } }}>
    <div className="public-particle-layer" aria-hidden="true">
      <div className={`public-particle-position ${figurePositionClass}`} onTransitionEnd={(event) => {
        if (event.target === event.currentTarget && event.propertyName === 'transform' && transitionState === 'AUTH_EXITING') onFigureCentered()
      }}>
        <div className={`public-particle-visual ${transitionState === 'FIGURE_EXITING' || transitionState === 'WORKSPACE_ENTERING' ? 'is-exiting' : ''}`} onTransitionEnd={(event) => {
          if (event.target === event.currentTarget && event.propertyName === 'opacity' && transitionState === 'FIGURE_EXITING') onWelcomeFadeComplete()
        }}>
          <ParticleAgent state={particleState} followCursor={true} pointerRef={particlePointer} positionRef={positionRef} onRendererUnavailable={onRendererUnavailable} className="public-particle-agent"/>
        </div>
      </div>
    </div>
    <div className="landing-content-layer" aria-hidden={authSceneActive} inert={authSceneActive}>
    <header className="landing-header">
      <div className="landing-brand" aria-label="Autonomous ML Engineer">
        <BrandLogo variant="white" size="sidebar" label="" />
        <span>Autonomous ML<br/><small>ENGINEER</small></span>
      </div>
      <div className="landing-auth-actions">
      <button className="landing-login" type="button" onClick={() => onAuthenticate('signin')}>Log in</button>
        <button className="landing-signup" type="button" onClick={() => onAuthenticate('signup')}>Sign up <Icon name="arrow" size={15}/></button>
      </div>
    </header>

    <section className="landing-hero" aria-label="Meet your ML engineer"
      >
      <div className="hero-text-layer">
        <div className="landing-side-copy landing-copy-left">
          <div className="landing-label">01 / THE QUESTION</div>
          <h1>Wanna<br/>build ML?</h1>
          <p>Start with curiosity.<br/>We’ll handle the workflow.</p>
        </div>
        <div className="landing-side-copy landing-copy-right">
          <div className="landing-label">02 / THE POSSIBILITY</div>
          <h2>What if data<br/>could do more?</h2>
          <p>Train. Discover. Predict.<br/>Make intelligence yours.</p>
        </div>
        <div className="landing-figure-caption">MEET YOUR ML ENGINEER</div>
      </div>
    </section>

    <section className="landing-bottom">
      <h2>From curiosity to intelligence.</h2>
      <p>One workspace. From raw data to trained models.</p>
      <button className="landing-start" type="button" onClick={() => onAuthenticate('signin')}>Get started <Icon name="arrow" size={16}/></button>
    </section>
    <div className="landing-footer"><span>DATA · MODELS · DISCOVERY</span><span>AUTONOMOUS ML ENGINEER <i>·</i> 001</span></div>
    </div>
    {welcomeActive && <div className={`welcome-message-layer ${transitionState === 'FIGURE_EXITING' ? 'welcome-message-exiting' : ''}`}>
      <TypewriterWelcome onComplete={onWelcomeComplete}/>
    </div>}
    {skipVisible && <button className="skip-intro" type="button" onClick={onSkipIntro}>Skip intro <Icon name="arrow" size={13}/></button>}
    <AuthDialog active={authDialogVisible} initialMode={view ?? 'signin'} onAuthenticate={onAuthenticateRequest} onActivity={onActivity} onModeChange={onModeChange} onBackHome={onBackHome} transitionState={transitionState} onFormExited={onAuthFormExited}/>
  </main>
}

function App() {
  const [page, setPage] = useState<Page>(readWorkspacePage)
  const [mobileNav, setMobileNav] = useState(false)
  const [datasets, setDatasets] = useState<Dataset[]>([])
  const [datasetsState, setDatasetsState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [datasetsError, setDatasetsError] = useState<string | null>(null)
  const [reloadDatasets, setReloadDatasets] = useState(0)
  const [previewDataset, setPreviewDataset] = useState<Dataset | null>(null)
  const [deleteDataset, setDeleteDataset] = useState<Dataset | null>(null)
  const [toast, setToast] = useState('')
  const [user, setUser] = useState<AuthUser | null>(null)
  const [token, setToken] = useState<string | null>(readSessionToken)
  const [restoringSession, setRestoringSession] = useState(() => Boolean(readSessionToken()))
  const [routeRevision, setRouteRevision] = useState(0)
  const authMode: AuthMode | null = routeRevision >= 0 && window.location.pathname === '/signup' ? 'signup' : window.location.pathname === '/login' ? 'signin' : null
  const [agentActivity, setAgentActivity] = useState<'idle' | 'reading' | 'thinking' | 'error'>('idle')
  const [experienceState, setExperienceState] = useState<ExperienceState>(() => readSessionToken() ? 'WORKSPACE_READY' : (window.location.pathname === '/login' || window.location.pathname === '/signup' ? 'AUTH_IDLE' : 'LANDING_IDLE'))
  const [particleAvailable, setParticleAvailable] = useState(true)
  const [reducedMotion, setReducedMotion] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  const activityTimer = useRef<number | null>(null)
  const activityGeneration = useRef(0)
  const activityState = useRef<'idle' | 'reading' | 'thinking' | 'error'>('idle')
  const authRouteActive = useRef(Boolean(authMode))
  const publicMounted = useRef(false)
  const authenticationPromise = useRef<Promise<void> | null>(null)
  const exitParts = useRef({ form: false, figure: false })
  const transitionTimer = useRef<number | null>(null)
  const experienceStateRef = useRef(experienceState)
  experienceStateRef.current = experienceState
  const navigatePublic = useCallback((mode: AuthMode | null, replace = false, entering = mode !== null) => {
    const path = mode === 'signup' ? '/signup' : mode === 'signin' ? '/login' : '/'
    if (window.location.pathname !== path) window.history[replace ? 'replaceState' : 'pushState']({ public: true }, '', path)
    activityGeneration.current += 1
    if (activityTimer.current) window.clearTimeout(activityTimer.current)
    activityTimer.current = null
    activityState.current = 'idle'
    setAgentActivity('idle')
    authRouteActive.current = mode !== null
    setExperienceState(mode ? entering ? 'AUTH_ENTERING' : 'AUTH_IDLE' : 'LANDING_IDLE')
    setRouteRevision((revision) => revision + 1)
  }, [])

  const navigateToWorkspace = useCallback((skipReveal = false) => {
    if (!token || !user) return
    if (window.location.pathname !== '/') window.history.replaceState({ workspace: true }, '', '/')
    activityGeneration.current += 1
    if (activityTimer.current) window.clearTimeout(activityTimer.current)
    activityTimer.current = null
    activityState.current = 'idle'
    authRouteActive.current = false
    setAgentActivity('idle')
    setPage('Home')
    saveWorkspacePage('Home')
    setRouteRevision((revision) => revision + 1)
    setExperienceState(skipReveal ? 'WORKSPACE_READY' : 'WORKSPACE_ENTERING')
  }, [token, user])

  const controlActivity = useCallback((next: 'reading' | 'thinking' | 'error' | 'idle') => {
    if (next !== 'idle' && !authRouteActive.current) return
    if (next === 'reading' && (activityState.current === 'thinking' || activityState.current === 'error')) return
    const generation = ++activityGeneration.current
    if (activityTimer.current) window.clearTimeout(activityTimer.current)
    activityTimer.current = null
    if (next === 'reading') {
      activityState.current = 'reading'
      setAgentActivity('reading')
      setExperienceState('AUTH_READING')
      activityTimer.current = window.setTimeout(() => { if (activityGeneration.current === generation) { activityState.current = 'idle'; setAgentActivity('idle'); setExperienceState('AUTH_IDLE') } }, 1350)
    } else if (next === 'error') {
      setExperienceState('AUTH_ERROR')
      if (activityState.current === 'error') {
        activityState.current = 'idle'; setAgentActivity('idle')
        window.requestAnimationFrame(() => { if (activityGeneration.current === generation) { activityState.current = 'error'; setAgentActivity('error') } })
      } else { activityState.current = 'error'; setAgentActivity('error') }
      activityTimer.current = window.setTimeout(() => { if (activityGeneration.current === generation) { activityState.current = 'idle'; setAgentActivity('idle'); setExperienceState('AUTH_IDLE') } }, 1800)
    } else {
      activityState.current = next
      setAgentActivity(next)
      setExperienceState(next === 'thinking' ? 'AUTH_SUBMITTING' : authRouteActive.current ? 'AUTH_IDLE' : 'LANDING_IDLE')
    }
  }, [])

  const noteAuthExitPart = useCallback((part: 'form' | 'figure') => {
    if (experienceStateRef.current !== 'AUTH_EXITING') return
    exitParts.current[part] = true
    if (exitParts.current.form && exitParts.current.figure) setExperienceState('WELCOME_SPEAKING')
  }, [])
  const handleAuthFormExited = useCallback(() => noteAuthExitPart('form'), [noteAuthExitPart])
  const handleFigureCentered = useCallback(() => noteAuthExitPart('figure'), [noteAuthExitPart])

  const handleRendererUnavailable = useCallback(() => {
    setParticleAvailable(false)
    const state = experienceStateRef.current
    if (state === 'AUTH_EXITING' || state === 'WELCOME_SPEAKING' || state === 'WELCOME_COMPLETE' || state === 'FIGURE_EXITING') navigateToWorkspace()
  }, [navigateToWorkspace])

  const handleWelcomeComplete = useCallback(() => {
    setExperienceState((state) => state === 'WELCOME_SPEAKING' ? 'WELCOME_COMPLETE' : state)
  }, [])

  const skipIntro = useCallback(() => { navigateToWorkspace(true) }, [navigateToWorkspace])

  useEffect(() => {
    const query = window.matchMedia('(prefers-reduced-motion: reduce)')
    const update = () => setReducedMotion(query.matches)
    query.addEventListener('change', update)
    return () => query.removeEventListener('change', update)
  }, [])

  useEffect(() => {
    const onPopState = () => {
      if (user && token) { navigateToWorkspace(); return }
      const mode = window.location.pathname === '/signup' ? 'signup' : window.location.pathname === '/login' ? 'signin' : null
      activityGeneration.current += 1
      if (activityTimer.current) window.clearTimeout(activityTimer.current)
      activityTimer.current = null
      activityState.current = 'idle'
      authRouteActive.current = mode !== null
      setRouteRevision((revision) => revision + 1)
      setAgentActivity('idle')
      setExperienceState(mode ? 'AUTH_IDLE' : 'LANDING_IDLE')
    }
    window.addEventListener('popstate', onPopState)
    if (!publicMounted.current) { publicMounted.current = true; if (window.location.pathname !== '/' && !authMode) navigatePublic(null, true) }
    return () => window.removeEventListener('popstate', onPopState)
  }, [routeRevision, navigatePublic, navigateToWorkspace, user, token])

  useEffect(() => () => {
    if (activityTimer.current) window.clearTimeout(activityTimer.current)
    if (transitionTimer.current) window.clearTimeout(transitionTimer.current)
  }, [])

  useEffect(() => {
    if (transitionTimer.current) window.clearTimeout(transitionTimer.current)
    transitionTimer.current = null
    if (experienceState === 'AUTH_SUCCESS') {
      if (reducedMotion || !particleAvailable) navigateToWorkspace()
      else setExperienceState('AUTH_EXITING')
    } else if (experienceState === 'AUTH_ENTERING') {
      const enterDuration = window.matchMedia('(max-width: 760px)').matches ? 800 : 1750
      transitionTimer.current = window.setTimeout(() => {
        if (experienceStateRef.current === 'AUTH_ENTERING') setExperienceState('AUTH_IDLE')
      }, reducedMotion ? 40 : enterDuration)
    } else if (experienceState === 'AUTH_EXITING') {
      exitParts.current = { form: false, figure: false }
      transitionTimer.current = window.setTimeout(() => {
        if (experienceStateRef.current === 'AUTH_EXITING') setExperienceState('WELCOME_SPEAKING')
      }, reducedMotion ? 80 : 1450)
    } else if (experienceState === 'WELCOME_COMPLETE') {
      transitionTimer.current = window.setTimeout(() => {
        if (experienceStateRef.current === 'WELCOME_COMPLETE') setExperienceState('FIGURE_EXITING')
      }, reducedMotion ? 40 : 600)
    } else if (experienceState === 'WORKSPACE_ENTERING') {
      transitionTimer.current = window.setTimeout(() => {
        if (experienceStateRef.current === 'WORKSPACE_ENTERING') setExperienceState('WORKSPACE_READY')
      }, reducedMotion ? 80 : 450)
    }
    return () => {
      if (transitionTimer.current) window.clearTimeout(transitionTimer.current)
      transitionTimer.current = null
    }
  }, [experienceState, reducedMotion, particleAvailable, navigateToWorkspace])
  const [allVersions, setAllVersions] = useState<PreprocessedDatasetRecord[]>([])
  const [profileOpen, setProfileOpen] = useState(false)
  const [unreadCount, setUnreadCount] = useState<number | null>(null)
  const updateUnreadCount = useCallback((count: number) => setUnreadCount(count), [])

  useEffect(() => {
    const storedToken = readSessionToken()
    if (!storedToken) { setRestoringSession(false); return }
    let active = true
    getCurrentUser(storedToken).then((currentUser) => {
      if (active) {
        setUser(currentUser)
        if (window.location.pathname === '/login' || window.location.pathname === '/signup') {
          window.history.replaceState({ workspace: true }, '', '/')
          setRouteRevision((revision) => revision + 1)
        }
      }
    }).catch(() => {
      try { window.sessionStorage.removeItem('autonomous-ml-access-token') } catch { /* storage may be unavailable */ }
      if (active) setToken(null)
    }).finally(() => { if (active) setRestoringSession(false) })
    return () => { active = false }
  }, [])

  function navigate(next: Page) { setPage(next); saveWorkspacePage(next); setMobileNav(false); window.scrollTo({ top: 0, behavior: 'smooth' }) }
  function notify(message: string) { setToast(message); window.setTimeout(() => setToast(''), 2800) }

  useEffect(() => {
    if (!token || !user) return
    let active = true
    setDatasetsState('loading')
    setDatasetsError(null)
    getDatasets(token).then((response) => {
      if (!active) return
      setDatasets(response.items.map((record) => mapDataset(record)))
      setDatasetsState('ready')
    }).catch((reason: unknown) => {
      if (!active) return
      if (reason instanceof ApiError && reason.status === 401) {
        navigatePublic(null, true)
        setToken(null)
        setUser(null)
        setDatasets([])
        notify('Your session expired. Please sign in again.')
        return
      }
      setDatasetsError(reason instanceof Error ? reason.message : 'Could not load datasets.')
      setDatasetsState('error')
    })
    return () => { active = false }
  }, [token, user, reloadDatasets, navigatePublic])

  async function authenticate(mode: 'signin' | 'signup', username: string, email: string, password: string) {
    if (authenticationPromise.current) return authenticationPromise.current
    const request = (async () => {
      if (mode === 'signup') await registerUser(username, email, password)
      const session = await loginUser(email, password)
      const currentUser = await getCurrentUser(session.access_token)
      try { window.sessionStorage.setItem('autonomous-ml-access-token', session.access_token) } catch { /* memory session remains available in this tab */ }
      setDatasets([])
      setDatasetsError(null)
      setDatasetsState('loading')
      setToken(session.access_token)
      setUser(currentUser)
      setPage('Home')
      saveWorkspacePage('Home')
      activityGeneration.current += 1
      if (activityTimer.current) window.clearTimeout(activityTimer.current)
      activityTimer.current = null
      setExperienceState('AUTH_SUCCESS')
    })()
    authenticationPromise.current = request
    try {
      await request
    } finally {
      if (authenticationPromise.current === request) authenticationPromise.current = null
    }
  }

  function expireSessionOnUnauthorized(reason: unknown) {
    if (reason instanceof ApiError && reason.status === 401) {
      signOut()
      notify('Your session expired. Please sign in again.')
    }
  }

  function signOut() {
    try { window.sessionStorage.removeItem('autonomous-ml-access-token') } catch { /* storage may be unavailable */ }
    setToken(null)
    setUser(null)
    setDatasets([])
    setDatasetsError(null)
    setDatasetsState('loading')
    setPreviewDataset(null)
    setDeleteDataset(null)
    setProfileOpen(false)
    navigatePublic(null, true)
    setPage('Home')
    saveWorkspacePage('Home')
  }

  async function loadDatasetRows(dataset: Dataset): Promise<Dataset> {
    if (dataset.rows !== null) return dataset
    if (!token) throw new Error('Sign in to download this dataset.')
    let csv: string
    try {
      csv = await downloadDatasetFile(token, dataset.id)
    } catch (reason) {
      expireSessionOnUnauthorized(reason)
      throw reason
    }
    const parsed = parseCsv(csv)
    if (!parsed.headers.length) throw new Error('The stored CSV has no header row.')
    const loaded = { ...dataset, headers: parsed.headers, rows: parsed.rows }
    setDatasets((current) => current.map((item) => item.id === loaded.id ? loaded : item))
    return loaded
  }

  async function uploadDataset(file: File) {
    if (!token) throw new Error('Sign in to upload a dataset.')
    let record: DatasetRecord
    try {
      record = await uploadDatasetApi(token, file)
    } catch (reason) {
      expireSessionOnUnauthorized(reason)
      throw reason
    }
    const dataset = mapDataset(record)
    setDatasets((current) => [dataset, ...current.filter((item) => item.id !== dataset.id)])
    setDatasetsState('ready')
    notify(`${dataset.name} uploaded to your account.`)
    try {
      await loadDatasetRows(dataset)
    } catch (reason) {
      notify(`Dataset is saved, but its preview could not be loaded: ${reason instanceof Error ? reason.message : 'download failed'}`)
    }
  }

  async function deleteDatasetAndVersions(dataset: Dataset) {
    if (!token) throw new Error('Sign in to delete a dataset.')
    try {
      await deleteDatasetApi(token, dataset.id)
    } catch (reason) {
      expireSessionOnUnauthorized(reason)
      throw reason
    }
    setDatasets((current) => current.filter((item) => item.id !== dataset.id))
    setDeleteDataset(null)
    notify('Dataset deleted from your account.')
  }

  async function previewDatasetFile(dataset: Dataset) {
    const loaded = await loadDatasetRows(dataset)
    setPreviewDataset(loaded)
  }

  async function confirmDatasetDelete() {
    if (!deleteDataset) return
    try {
      await deleteDatasetAndVersions(deleteDataset)
    } catch (reason) {
      notify(reason instanceof Error ? reason.message : 'Dataset could not be deleted.')
    }
  }

  const publicExperience = <PublicLanding
    view={authMode}
    onAuthenticate={(mode) => { controlActivity('idle'); navigatePublic(mode) }}
    activity={agentActivity}
    onActivity={controlActivity}
    onModeChange={(mode) => navigatePublic(mode, false, false)}
    onBackHome={() => navigatePublic(null)}
    onAuthenticateRequest={authenticate}
    transitionState={experienceState}
    onAuthFormExited={handleAuthFormExited}
    onFigureCentered={handleFigureCentered}
    onWelcomeComplete={handleWelcomeComplete}
    onWelcomeFadeComplete={navigateToWorkspace}
    onSkipIntro={skipIntro}
    onRendererUnavailable={handleRendererUnavailable}
  />
  if (restoringSession) return <main className="session-restore" role="status"><BrandLogo variant="white" size="sidebar" label=""/><span>Returning to your workspace…</span></main>
  if (!user || !token) return <>{null}{publicExperience}</>
  const workspace = <div className="app-shell">
    {mobileNav && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileNav(false)}/>}
    <aside className={`sidebar ${mobileNav ? 'sidebar-open' : ''}`}>
      <button className="brand brand-button" onClick={() => navigate('Home')}><BrandLogo variant="white" size="sidebar" label="Go to Autonomous ML home"/><span className="brand-name">Autonomous ML</span><span className="brand-version">ENGINEER</span></button>
      <div className="workspace-switcher"><span className="workspace-avatar">{user.username.charAt(0).toUpperCase()}</span><span className="workspace-copy"><strong>{user.username}'s workspace</strong><small>Shared account</small></span></div>
      <div className="nav-label">WORKSPACE</div><TreeNav items={navigation} activeId={page} onSelect={(id) => { const destination = navigation.find((item) => item.id === id); if (destination) navigate(destination.id) }}/>
      <div className="sidebar-bottom"><div className="profile-container"><button className="profile-row profile-trigger" aria-expanded={profileOpen} onClick={() => setProfileOpen((open) => !open)}><div className="profile-avatar">{user.username.charAt(0).toUpperCase()}</div><div className="profile-info"><strong>{user.username}</strong><span>{user.email}</span></div><Icon name="chevron" size={15}/></button>{profileOpen && <div className="profile-menu"><strong>{user.username}</strong><span>{user.email}</span><button onClick={() => setProfileOpen(false)}>Account <small>Profile settings coming soon</small></button><button className="signout-button" onClick={signOut}>Sign out</button></div>}</div></div>
    </aside>
    <main className="main-area"><header className="topbar"><button className="mobile-menu" aria-label="Open navigation" onClick={() => setMobileNav(true)}><Icon name="menu"/></button><div className="breadcrumbs"><button onClick={() => navigate('Home')}>Workspace</button><Icon name="chevron" size={13}/><strong>{page === 'Home' ? 'Overview' : page}</strong></div><div className="topbar-actions"><button className="icon-button notification-button" aria-label={unreadCount == null ? 'Notifications' : `${unreadCount} unread notifications`} onClick={() => navigate('System Monitoring')}><Icon name="bell" size={18}/>{unreadCount != null && unreadCount > 0 && <span className="notification-count">{unreadCount > 99 ? '99+' : unreadCount}</span>}</button><span className="topbar-divider"/><span className="topbar-date">{user.username}</span><span className="topbar-user-avatar">{user.username.charAt(0).toUpperCase()}</span></div></header>
      <div className="content">
        {page === 'Home' && <HomePage datasets={datasets} datasetState={datasetsState} datasetError={datasetsError} onRetry={() => setReloadDatasets((current) => current + 1)} onNavigate={navigate} token={token ?? ''} onSessionExpired={expireSessionOnUnauthorized} onUnreadCount={updateUnreadCount}/>}
        {page === 'Datasets' && <DatasetPage datasets={datasets} state={datasetsState} error={datasetsError} onRetry={() => setReloadDatasets((current) => current + 1)} onUpload={uploadDataset} onDelete={setDeleteDataset} onPreview={previewDatasetFile} onPreviewVersion={(dataset) => setPreviewDataset(dataset)} onSelectVersion={(version) => { notify(`Selected ${version.name} (v${version.version_number ?? '—'}). It can be previewed here; pipeline integration is a next step.`); }} token={token} onSessionExpired={expireSessionOnUnauthorized} onVersionsLoaded={(versions) => setAllVersions(versions)}/>}
        {page === 'Visualize' && <VisualizationPage datasets={datasets} datasetState={datasetsState} datasetError={datasetsError} token={token} onRetry={() => setReloadDatasets((current) => current + 1)} onGoToDatasets={() => navigate('Datasets')} onSessionExpired={expireSessionOnUnauthorized}/>}
        {page === 'Pipeline' && <PipelinePage datasets={datasets} datasetState={datasetsState} datasetError={datasetsError} versions={allVersions} onRetry={() => setReloadDatasets((current) => current + 1)} onNavigate={navigate} token={token ?? ''} onSessionExpired={expireSessionOnUnauthorized}/>}
        {page === 'Models' && <ModelsPage token={token ?? ''} onSessionExpired={expireSessionOnUnauthorized}/>}
        {page === 'Preprocessing' && <PreprocessingPage datasets={datasets} datasetState={datasetsState} datasetError={datasetsError} token={token} onRetry={() => setReloadDatasets((current) => current + 1)} onNavigate={navigate} onSessionExpired={expireSessionOnUnauthorized} notify={notify}/>}
        {page === 'System Monitoring' && <MonitoringPage token={token ?? ''} onSessionExpired={expireSessionOnUnauthorized} onNavigate={navigate}/>}
        <footer className="footer"><span><span className="footer-mark">✳</span> Built for the work behind the model.</span><span>AUTONOMOUS ML ENGINEER <i>·</i> 2026</span></footer>
      </div>
    </main>
    {previewDataset && <PreviewDialog dataset={previewDataset} onClose={() => setPreviewDataset(null)}/>}
    {deleteDataset && <DeleteDialog dataset={deleteDataset} onCancel={() => setDeleteDataset(null)} onConfirm={() => void confirmDatasetDelete()}/>}
    {toast && <div className="toast-message" role="status">{toast}</div>}
  </div>
  if (experienceState === 'WORKSPACE_READY') return workspace
  return <>
    <div className={`workspace-stage ${experienceState === 'WORKSPACE_ENTERING' ? 'workspace-stage-entering' : 'workspace-stage-hidden'}`} aria-hidden="true" inert>
      {workspace}
    </div>
    {publicExperience}
  </>
}

export default App
