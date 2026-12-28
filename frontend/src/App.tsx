import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, type ApiUser, type DatasetRecord, type DatasetPreviewResponse, type PreprocessedDatasetRecord, type PreprocessingJobRecord, type TrainingJob, type SavedModel, type SavedModelVersion, type ModelPredictionSchema, type DriftReport, type OperationalEvent, cancelPreprocessingJob, cancelTrainingJob, clearMonitoringActivity, clearMonitoringJobHistory, clearMonitoringNotification, clearMonitoringNotifications, compareTrainingJob, createDriftAssessment, createTrainingJob, deleteDataset as deleteDatasetApi, deleteSavedModel, deleteSavedModelVersion, getCurrentUser, getDatasetPreview, getDatasets, getDriftReports, getModelPredictionSchema, getMonitoringEvents, getMonitoringJobs, getMonitoringNotifications, getPreprocessingJobs, getPreprocessedVersions, getPreprocessingProfile, getRetrainingCompatibility, getSavedModels, getTrainingJobs, loginUser, markMonitoringNotificationRead, predictWithModel, registerUser, retrainSavedModel, retryPreprocessingJob, saveTrainingCandidate, uploadDataset as uploadDatasetApi } from './api'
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
type DatasetPreviewTarget = DatasetRecord & { version_id?: string; version_number?: number | null }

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
    <nav className="home-shortcuts" aria-label="Workspace shortcuts">{actions.map((item) => <button className="workspace-primary-action" key={item.page} onClick={() => onNavigate(item.page)}><Icon name={item.icon} size={17}/><span>{item.title}</span><Icon name="arrow" size={13}/></button>)}</nav>
  </>
}

function DatasetPage({ datasets, state, error, onRetry, onUpload, onDelete, onPreview, onPreviewVersion, onSelectVersion, token, onSessionExpired, onVersionsLoaded }: { datasets: Dataset[]; state: 'loading' | 'ready' | 'error'; error: string | null; onRetry: () => void; onUpload: (file: File) => Promise<void>; onDelete: (dataset: Dataset) => void; onPreview: (dataset: Dataset) => Promise<void>; onPreviewVersion: (version: PreprocessedDatasetRecord) => void; onSelectVersion: (version: PreprocessedDatasetRecord) => void; token: string; onSessionExpired: (reason: unknown) => void; onVersionsLoaded: (versions: PreprocessedDatasetRecord[]) => void }) {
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
  function previewVersion(version: PreprocessedDatasetRecord) {
    setPreviewError('')
    onPreviewVersion(version)
  }
  const uploadControl = <label className={`primary-button upload-button workspace-primary-action ${uploading ? 'is-loading' : ''}`}><Icon name={uploading ? 'refresh' : 'plus'} size={16}/> {uploading ? 'Reading CSV…' : 'Upload dataset'}<input type="file" accept=".csv,text/csv" disabled={uploading} onChange={(event) => { void chooseFile(event.target.files?.[0]); event.currentTarget.value = '' }}/></label>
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
          <tr key={dataset.id}><td><button type="button" className="dataset-name dataset-name-button" aria-label={`Open preview for ${dataset.name}`} onClick={() => void preview(dataset)}><Icon name="database" size={16}/><span>{dataset.name}</span></button><small className="parent-note">Original CSV · {(dataset.fileSize / 1024).toFixed(1)} KB</small></td><td>{dataset.rowCount.toLocaleString()}</td><td>{dataset.columnCount}</td><td>{dataset.columnTypes.filter((_, index) => isNumericColumn(dataset, dataset.headers[index])).length} numeric · {dataset.columnTypes.filter((_, index) => !isNumericColumn(dataset, dataset.headers[index])).length} other</td><td>{formatDate(dataset.createdAt)}</td><td><div className="table-actions"><button className="icon-action" title="Preview dataset" aria-label={`Preview ${dataset.name}`} disabled={workingId === dataset.id} onClick={() => void preview(dataset)}><Icon name="eye" size={16}/></button><button className="icon-action" title="Show processed versions" aria-label={`Show versions for ${dataset.name}`} onClick={() => void toggleVersions(dataset)}><Icon name="clock" size={16}/></button><button className="icon-action danger" title="Delete dataset" aria-label={`Delete ${dataset.name}`} disabled={workingId === dataset.id} onClick={() => onDelete(dataset)}><Icon name="trash" size={16}/></button></div></td></tr>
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
      {state === 'ready' && visible.length === 0 && <EmptyState icon="database" title={query ? 'No matching datasets' : 'No datasets uploaded yet'} text={query ? 'Try a different search.' : 'Uploaded datasets will appear here and remain available when you sign in again. They are private to your account.'} action={!query ? <label className={`secondary-button upload-button workspace-primary-action ${uploading ? 'is-loading' : ''}`}><Icon name="plus" size={15}/> Upload dataset<input type="file" accept=".csv,text/csv" disabled={uploading} onChange={(event) => { void chooseFile(event.target.files?.[0]); event.currentTarget.value = '' }}/></label> : undefined}/>}
    </section>
  </>
}

function DatasetPreviewDialog({ dataset, token, onSessionExpired, onClose }: { dataset: DatasetPreviewTarget; token: string | null; onSessionExpired: (reason: unknown) => void; onClose: () => void }) {
  const [activeTab, setActiveTab] = useState<'rows' | 'columns'>('rows')
  const [pageSize, setPageSize] = useState(25)
  const [offset, setOffset] = useState(0)
  const [preview, setPreview] = useState<DatasetPreviewResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [retry, setRetry] = useState(0)
  const [profileColumns, setProfileColumns] = useState<{name: string; dtype: string; missing_count: number; unique_count: number}[] | null>(null)
  const [profileLoading, setProfileLoading] = useState(false)
  const [profileError, setProfileError] = useState('')
  const [profileRetry, setProfileRetry] = useState(0)
  const profileRequested = useRef(false)
  const closeRef = useRef<HTMLButtonElement>(null)
  const closeAction = useRef(onClose)
  closeAction.current = onClose
  useEffect(() => {
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    closeRef.current?.focus()
    function onKeyDown(event: KeyboardEvent) { if (event.key === 'Escape') closeAction.current() }
    document.addEventListener('keydown', onKeyDown)
    return () => { document.removeEventListener('keydown', onKeyDown); previousFocus?.focus() }
  }, [])
  useEffect(() => {
    let live = true
    if (!token) { setError('Sign in to preview this dataset.'); setLoading(false); return () => { live = false } }
    setLoading(true); setError('')
    void getDatasetPreview(token, dataset.id, offset, pageSize, dataset.version_id).then((value) => {
      if (live) setPreview(value)
    }).catch((reason) => {
      if (!live) return
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason)
      setError(reason instanceof Error ? reason.message : 'Dataset preview could not be loaded.')
    }).finally(() => { if (live) setLoading(false) })
    return () => { live = false }
  }, [token, dataset.id, dataset.version_id, offset, pageSize, retry, onSessionExpired])
  const sourceColumns = preview?.columns ?? dataset.columns
  const needsColumnProfile = sourceColumns.some((column) => column.missing_count == null || column.unique_count == null)
  useEffect(() => {
    let live = true
    if (activeTab !== 'columns' || !needsColumnProfile || !token || profileRequested.current) return () => { live = false }
    profileRequested.current = true
    setProfileLoading(true); setProfileError('')
    void getPreprocessingProfile(token, dataset.id, dataset.version_id).then((profile) => {
      if (live) setProfileColumns(profile.columns.map((column) => ({name: column.name, dtype: column.dtype, missing_count: column.missing_count, unique_count: column.unique_count})))
    }).catch((reason) => {
      if (!live) return
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason)
      setProfileError(reason instanceof Error ? reason.message : 'Column statistics could not be loaded.')
    }).finally(() => { if (live) setProfileLoading(false) })
    return () => { live = false }
  }, [activeTab, needsColumnProfile, token, dataset.id, dataset.version_id, profileRetry, onSessionExpired])
  const columns = sourceColumns.map((column) => {
    const stats = profileColumns?.find((item) => item.name === column.name)
    return {...column, missing_count: column.missing_count ?? stats?.missing_count, unique_count: column.unique_count ?? stats?.unique_count}
  })
  const totalRows = preview?.total_rows ?? dataset.row_count
  const currentRows = preview?.rows ?? []
  const startRow = currentRows.length ? offset + 1 : 0
  const endRow = offset + currentRows.length
  return <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose() }}><section className="modal-card dataset-preview-modal" role="dialog" aria-modal="true" aria-labelledby="dataset-preview-title">
    <div className="modal-heading"><div><div className="eyebrow">{dataset.version_id ? `PROCESSED VERSION${dataset.version_number ? ` · V${dataset.version_number}` : ''}` : 'DATASET INSPECTION'}</div><h2 id="dataset-preview-title">{dataset.original_filename}</h2></div><button ref={closeRef} className="icon-action" aria-label="Close dataset preview" onClick={onClose}><Icon name="close"/></button></div>
    <div className="dataset-summary"><Metric label="ROWS" value={totalRows.toLocaleString()}/><Metric label="COLUMNS" value={String(preview?.total_columns ?? dataset.column_count)}/><Metric label="FILE SIZE" value={`${((preview?.file_size ?? dataset.file_size) / 1024).toFixed(1)} KB`}/></div>
    <div className="dataset-preview-tabs" role="tablist" aria-label="Dataset information"><button type="button" role="tab" aria-selected={activeTab === 'rows'} className={activeTab === 'rows' ? 'selected' : ''} onClick={() => setActiveTab('rows')}>Data preview</button><button type="button" role="tab" aria-selected={activeTab === 'columns'} className={activeTab === 'columns' ? 'selected' : ''} onClick={() => setActiveTab('columns')}>Column information</button></div>
    {error && <div className="inline-alert" role="alert">{error}<button className="text-action" onClick={() => setRetry((current) => current + 1)}>Retry</button></div>}
    {activeTab === 'rows' && <>
      <div className="dataset-preview-toolbar"><span>{loading ? 'Loading rows…' : `Rows ${startRow.toLocaleString()}–${endRow.toLocaleString()} of ${totalRows.toLocaleString()}`}</span><label>Rows per page<select aria-label="Rows per page" value={pageSize} onChange={(event) => { setPageSize(Number(event.target.value)); setOffset(0) }}><option value={25}>25</option><option value={50}>50</option><option value={100}>100</option></select></label></div>
      <div className="table-scroll dataset-preview-table" aria-busy={loading}><table className="data-table"><thead><tr><th className="dataset-row-number">#</th>{columns.map((column, index) => <th key={`${column.name}-${index}`}>{column.name}<small>{column.data_type || 'Unknown type'}</small></th>)}</tr></thead><tbody>{currentRows.map((row, rowIndex) => <tr key={`${offset + rowIndex}-${rowIndex}`}><th className="dataset-row-number" scope="row">{(offset + rowIndex + 1).toLocaleString()}</th>{columns.map((column, index) => <td key={`${column.name}-${index}`} title={row[index] ?? 'Missing value'}>{row[index] ?? <span className="missing-value">Missing</span>}</td>)}</tr>)}</tbody></table>{!loading && !error && !currentRows.length && <div className="dataset-preview-empty">This dataset has no rows to preview.</div>}</div>
      <div className="dataset-preview-pagination"><button className="secondary-button" disabled={loading || offset === 0} onClick={() => setOffset((current) => Math.max(0, current - pageSize))}>Previous</button><span>{totalRows ? `Page ${Math.floor(offset / pageSize) + 1} of ${Math.ceil(totalRows / pageSize)}` : 'No pages'}</span><button className="secondary-button" disabled={loading || !preview?.has_more} onClick={() => setOffset((current) => current + pageSize)}>Next</button></div>
    </>}
    {activeTab === 'columns' && <>{profileLoading && <p className="muted-note" role="status">Loading actual column statistics…</p>}{profileError && <div className="inline-alert" role="alert">{profileError}<button className="text-action" onClick={() => { profileRequested.current = false; setProfileError(''); setProfileRetry((current) => current + 1) }}>Retry</button></div>}<div className="dataset-columns-scroll"><table className="data-table"><thead><tr><th>Column</th><th>Data type</th><th>Missing values</th><th>Unique values</th></tr></thead><tbody>{columns.map((column, index) => <tr key={`${column.name}-${index}`}><td>{column.name}</td><td>{column.data_type || 'Unavailable'}</td><td>{column.missing_count == null ? 'Unavailable' : column.missing_count.toLocaleString()}</td><td>{column.unique_count == null ? 'Unavailable' : column.unique_count.toLocaleString()}</td></tr>)}</tbody></table>{!columns.length && <div className="dataset-preview-empty">Column details are unavailable.</div>}</div></>}
  </section></div>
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
       <section className="workspace-panel pipeline-step start-step"><div className="step-heading"><span>06</span><div><h2>Training options & review</h2><p>{selectedOption ? `${selectedOption.name} · Target: ${target || 'not selected'} · ${preprocessing ? 'Preprocessing enabled' : 'Original data'} · ${algorithms.length} algorithms selected` : 'Select a dataset and algorithms to review.'}</p></div></div><div className="training-options"><label className="form-field">Test size<input type="number" min="0.1" max="0.5" step="0.05" value={testSize} onChange={(event) => setTestSize(Number(event.target.value))}/><small>Fraction reserved for evaluation (0.1–0.5).</small></label><label className="form-field">Random state<input type="number" min="0" step="1" value={randomState} onChange={(event) => setRandomState(Number(event.target.value))}/><small>Use the same seed to reproduce the split.</small></label></div><button className={`primary-button workspace-primary-action ${busy ? 'is-loading' : ''}`} disabled={!datasetId || !target || !algorithms.length || testSize < 0.1 || testSize > 0.5 || randomState < 0} onClick={() => void startTraining()}><Icon name="workflow" size={16}/>{busy ? 'Starting training…' : 'Start training'}</button>{trainingError && <p className="inline-alert" role="alert">{trainingError}</p>}</section>
       {job && <section id="pipeline-job-details" className="workspace-panel pipeline-step"><h2>Training run · {job.status.replaceAll('_', ' ')}</h2><p>{job.error_message ?? `Job ${job.id} · ${job.elapsed_seconds ?? 0}s elapsed${job.current_algorithm ? ` · Running ${job.current_algorithm}` : ''}`}</p><progress max="100" value={job.progress_percentage}>{job.progress_percentage}%</progress><span>{job.progress_percentage}%</span>{['pending','running','cancelling'].includes(job.status) && <button className="text-action" disabled={cancellingJobId === job.id} onClick={() => void cancelExistingJob(job.id)}>{cancellingJobId === job.id ? 'Cancelling…' : job.status === 'cancelling' ? 'Retry cancel' : 'Cancel training'}</button>}<div className="table-scroll"><table><thead><tr><th>Candidate</th><th>Status</th><th>Duration</th><th>Metrics</th><th>Action</th></tr></thead><tbody>{job.experiments.map((candidate) => <tr key={candidate.id}><td>{candidate.algorithm}{candidate.mlflow_run_id && <small>MLflow run {candidate.mlflow_run_id.slice(0, 8)}</small>}</td><td><strong>{candidate.status}</strong>{candidate.error_message && <small className="candidate-error">{candidate.error_message}</small>}{candidate.parameters.saved_model_version_deleted === true && <small className="config-note">Saved version v{String(candidate.parameters.deleted_saved_model_version_number ?? '—')} was deleted; training history remains.</small>}</td><td>{candidate.execution_seconds != null ? `${candidate.execution_seconds.toFixed(2)}s` : '—'}</td><td><CandidateMetrics metrics={candidate.metrics} problemType={job.problem_type} algorithm={candidate.algorithm} status={candidate.status} duration={candidate.execution_seconds} /></td><td>{candidate.status === 'completed' && candidate.parameters.saved_model_version_deleted !== true && <button className="secondary-button workspace-primary-action" onClick={async () => { const name = window.prompt('Model name', candidate.algorithm); if (!name) return; try { await saveTrainingCandidate(token, candidate.id, name); window.alert('Model saved') } catch (e) { setTrainingError(e instanceof Error ? e.message : 'Could not save model') } }}>Save model</button>}</td></tr>)}</tbody></table></div><h3>Candidate comparison</h3><p>Recommended by {job.problem_type === 'classification' ? 'F1 score (higher is better)' : 'RMSE (lower is better)'}. Recommendations never save a model automatically.</p><ol>{[...job.experiments].filter((c) => c.status === 'completed').sort((a,b) => job.problem_type === 'classification' ? Number(b.metrics.f1 ?? -1) - Number(a.metrics.f1 ?? -1) : Number(a.metrics.rmse ?? Infinity) - Number(b.metrics.rmse ?? Infinity)).map((c) => <li key={c.id}>{c.algorithm}: {job.problem_type === 'classification' ? `F1 ${formatMetric(metricValue(c.metrics, 'f1'), 'percent')}` : `RMSE ${formatMetric(metricValue(c.metrics, 'rmse'))}`}</li>)}</ol></section>}
    </div>
  </>
}

function ModelsPage({ token, datasets, onSessionExpired, onNavigate }: { token: string; datasets: Dataset[]; onSessionExpired: (reason: unknown) => void; onNavigate: (page: Page) => void }) {
  const [models, setModels] = useState<SavedModel[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [query, setQuery] = useState('')
  const [schema, setSchema] = useState<ModelPredictionSchema | null>(null)
  const [predictionModel, setPredictionModel] = useState<SavedModel | null>(null)
  const [predictionVersionId, setPredictionVersionId] = useState('')
  const [predictionError, setPredictionError] = useState('')
  const [values, setValues] = useState<Record<string, string>>({})
  const [result, setResult] = useState<Awaited<ReturnType<typeof predictWithModel>> | null>(null)
  const [predicting, setPredicting] = useState(false)
  const [schemaLoading, setSchemaLoading] = useState(false)
  const [deleteTarget, setDeleteTarget] = useState<SavedModel | null>(null)
  const [deleting, setDeleting] = useState(false)
  const [deleteError, setDeleteError] = useState('')
  const [versionDeleteTarget, setVersionDeleteTarget] = useState<{model: SavedModel; version: SavedModelVersion} | null>(null)
  const [deletingVersion, setDeletingVersion] = useState(false)
  const [versionDeleteError, setVersionDeleteError] = useState('')
  const [retrainModel, setRetrainModel] = useState<SavedModel | null>(null)
  const [retrainDatasetId, setRetrainDatasetId] = useState('')
  const [retrainTestSize, setRetrainTestSize] = useState(0.2)
  const [retrainRandomState, setRetrainRandomState] = useState(42)
  const [retrainPreprocessing, setRetrainPreprocessing] = useState(false)
  const [retrainPreprocessingMode, setRetrainPreprocessingMode] = useState<'reuse_saved' | 'configure'>('reuse_saved')
  const [retrainImputeMissing, setRetrainImputeMissing] = useState(true)
  const [retrainRemoveDuplicates, setRetrainRemoveDuplicates] = useState(false)
  const [retraining, setRetraining] = useState(false)
  const [retrainError, setRetrainError] = useState('')
  const [retrainSuccess, setRetrainSuccess] = useState('')
  const [driftReports, setDriftReports] = useState<DriftReport[]>([])
  const [driftModelId, setDriftModelId] = useState('')
  const [driftVersionId, setDriftVersionId] = useState('')
  const [driftDatasetId, setDriftDatasetId] = useState('')
  const [assessingDrift, setAssessingDrift] = useState(false)
  const [driftError, setDriftError] = useState('')
  const predictionSequence = useRef(0)
  const predictionInFlight = useRef(false)
  const retrainingInFlight = useRef(false)
  const versionDeleteInFlight = useRef(false)
  const driftInFlight = useRef(false)
  const driftModel = models.find((model) => model.id === driftModelId)
  const datasetName = (id: string) => datasets.find((item) => item.id === id)?.name ?? 'Dataset details unavailable'
  const visibleModels = models.filter((model) => {
    const version = model.versions[0]
    const versionDatasetId = typeof version?.training_parameters.dataset_id === 'string' ? version.training_parameters.dataset_id : model.source_dataset_id
    const versionDataset = typeof version?.training_parameters.dataset_name === 'string' ? version.training_parameters.dataset_name : datasetName(versionDatasetId)
    const haystack = [model.name, model.problem_type, version?.algorithm, versionDataset].join(' ').toLowerCase()
    return haystack.includes(query.trim().toLowerCase())
  })

  useEffect(() => {
    let live = true
    setLoading(true)
    void getSavedModels(token).then((response) => { if (live) setModels(response.items) }).catch((reason) => {
      if (!live) return
      setError(reason instanceof Error ? reason.message : 'Could not load saved models.')
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason)
    }).finally(() => { if (live) setLoading(false) })
    void getDriftReports(token).then((response) => { if (live) setDriftReports(response.items) }).catch((reason) => {
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason)
      else if (live) setDriftError(reason instanceof Error ? reason.message : 'Drift history could not be loaded.')
    })
    return () => { live = false }
  }, [token, onSessionExpired])

  async function loadPredictionSchema(model: SavedModel, versionId?: string) {
    const sequence = ++predictionSequence.current
    const requestedVersion = versionId ?? model.versions[0]?.id
    setPredictionModel(model); setPredictionVersionId(requestedVersion ?? ''); setSchema(null); setResult(null); setValues({}); setPredictionError(''); setSchemaLoading(true)
    try {
      const nextSchema = await getModelPredictionSchema(token, model.id, requestedVersion)
      if (sequence === predictionSequence.current) { setSchema(nextSchema); setPredictionVersionId(nextSchema.version_id) }
    } catch (reason) {
      if (sequence !== predictionSequence.current) return
      setPredictionError(reason instanceof Error ? reason.message : 'Could not load model features.')
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason)
    } finally { if (sequence === predictionSequence.current) setSchemaLoading(false) }
  }

  function closePrediction() {
    predictionSequence.current += 1
    setPredictionModel(null); setSchema(null); setSchemaLoading(false); setPredicting(false); setPredictionError(''); setResult(null)
  }

  async function submitPrediction() {
    if (!schema || predictionInFlight.current) return
    const missing = schema.features.filter((feature) => feature.required && (values[feature.name] ?? '').trim() === '')
    if (missing.length) { setPredictionError(`Enter values for: ${missing.map((feature) => feature.name).join(', ')}`); return }
    const row: Record<string, unknown> = {}
    for (const feature of schema.features) {
      const value = values[feature.name]
      if (feature.type === 'number') {
        const number = Number(value)
        if (!Number.isFinite(number)) { setPredictionError(`${feature.name} must be a valid number`); return }
        row[feature.name] = number
      } else if (feature.type === 'boolean') row[feature.name] = value === 'true'
      else row[feature.name] = value
    }
    predictionInFlight.current = true; setPredicting(true); setPredictionError('')
    try { setResult(await predictWithModel(token, schema.model_id, [row], schema.version_id)) }
    catch (reason) {
      setPredictionError(reason instanceof Error ? reason.message : 'Prediction failed.')
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason)
    } finally { predictionInFlight.current = false; setPredicting(false) }
  }

  function openRetraining(model: SavedModel) {
    if (!model.versions.length) return
    const latest = model.versions[0]
    const params = latest.training_parameters ?? {}
    const sourceDatasetId = typeof params.dataset_id === 'string' ? params.dataset_id : model.source_dataset_id
    setRetrainModel(model)
    setRetrainDatasetId(datasets.some((item) => item.id === sourceDatasetId) ? sourceDatasetId : model.source_dataset_id)
    setRetrainTestSize(typeof params.test_size === 'number' ? Number(params.test_size.toPrecision(4)) : 0.2)
    setRetrainRandomState(typeof params.random_state === 'number' ? params.random_state : 42)
    setRetrainPreprocessing(typeof params.preprocessing_enabled === 'boolean' ? params.preprocessing_enabled : false)
    setRetrainPreprocessingMode('reuse_saved')
    setRetrainImputeMissing((params.preprocessing_config as Record<string, unknown> | undefined)?.impute_missing !== false)
    setRetrainRemoveDuplicates(Boolean((params.preprocessing_config as Record<string, unknown> | undefined)?.remove_duplicates))
    setRetrainError(''); setRetrainSuccess('')
  }

  async function submitRetraining(event: React.FormEvent, options: {datasetId: string; preprocessingMode: 'reuse_saved' | 'configure'; preprocessingConfig: Record<string, unknown>}) {
    event.preventDefault()
    if (!retrainModel || !retrainModel.versions[0]?.algorithm || retrainingInFlight.current) return
    retrainingInFlight.current = true; setRetraining(true); setRetrainError(''); setRetrainSuccess('')
    try {
      const params = retrainModel.versions[0]?.training_parameters ?? {}
      const job = await retrainSavedModel(token, retrainModel.id, {
        algorithms: [retrainModel.versions[0].algorithm], dataset_id: options.datasetId,
        preprocessing_mode: options.preprocessingMode, test_size: retrainTestSize, random_state: retrainRandomState,
        preprocessing_enabled: options.preprocessingMode === 'configure' ? true : retrainPreprocessing,
        preprocessing_config: options.preprocessingMode === 'configure' ? options.preprocessingConfig : (params.preprocessing_config as Record<string, unknown> | undefined) ?? {},
      })
      setRetrainSuccess(`Retraining job ${job.id.slice(0, 8)} was created. Saving a completed candidate from System Monitoring adds a new model version and preserves existing versions.`)
    } catch (reason) {
      setRetrainError(reason instanceof Error ? reason.message : 'Retraining could not be started.')
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason)
    } finally { retrainingInFlight.current = false; setRetraining(false) }
  }

  async function confirmModelDelete() {
    if (!deleteTarget || deleting) return
    setDeleting(true); setDeleteError('')
    try {
      await deleteSavedModel(token, deleteTarget.id)
      setModels((current) => current.filter((model) => model.id !== deleteTarget.id))
      setDriftReports((current) => current.filter((report) => report.model_id !== deleteTarget.id))
      if (driftModelId === deleteTarget.id) { setDriftModelId(''); setDriftVersionId('') }
      setDeleteTarget(null)
    } catch (reason) {
      setDeleteError(reason instanceof Error ? reason.message : 'Saved model could not be deleted.')
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason)
    } finally { setDeleting(false) }
  }

  function applyModelVersionRefresh(updatedModel: SavedModel) {
    setModels((current) => current.map((model) => model.id === updatedModel.id ? updatedModel : model))
    setRetrainModel((current) => current?.id === updatedModel.id ? updatedModel : current)
    if (driftModelId === updatedModel.id && !updatedModel.versions.some((version) => version.id === driftVersionId)) {
      setDriftVersionId(updatedModel.versions[0]?.id ?? '')
    }
    if (predictionModel?.id === updatedModel.id) {
      setPredictionModel(updatedModel)
      if (predictionVersionId && !updatedModel.versions.some((version) => version.id === predictionVersionId)) {
        if (updatedModel.versions.length) void loadPredictionSchema(updatedModel, updatedModel.versions[0].id)
        else {
          predictionSequence.current += 1
          setPredictionVersionId(''); setSchema(null); setSchemaLoading(false)
          setPredictionError('This saved model has no remaining versions. Save a new candidate before running prediction.')
        }
      }
    }
  }

  async function confirmVersionDelete() {
    const target = versionDeleteTarget
    if (!target || versionDeleteInFlight.current) return
    versionDeleteInFlight.current = true
    setDeletingVersion(true); setVersionDeleteError('')
    try {
      const updatedModel = await deleteSavedModelVersion(token, target.model.id, target.version.id)
      applyModelVersionRefresh(updatedModel)
      setVersionDeleteTarget(null)
    } catch (reason) {
      if (reason instanceof ApiError && reason.status === 404) {
        try {
          const refreshed = await getSavedModels(token)
          setModels(refreshed.items)
          const currentModel = refreshed.items.find((model) => model.id === target.model.id)
          if (!currentModel || !currentModel.versions.some((version) => version.id === target.version.id)) {
            if (currentModel) applyModelVersionRefresh(currentModel)
            setVersionDeleteTarget(null)
            setError(`Version v${target.version.version_number} was no longer available. Model history has been refreshed.`)
          } else setVersionDeleteError(reason.message)
        } catch (refreshReason) {
          setVersionDeleteError(refreshReason instanceof Error ? refreshReason.message : 'Saved model version could not be deleted.')
          if (refreshReason instanceof ApiError && refreshReason.status === 401) onSessionExpired(refreshReason)
        }
      } else {
        setVersionDeleteError(reason instanceof Error ? reason.message : 'Saved model version could not be deleted.')
        if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason)
      }
    } finally {
      versionDeleteInFlight.current = false
      setDeletingVersion(false)
    }
  }

  async function assessDrift(event: React.FormEvent) {
    event.preventDefault()
    if (!driftModelId || !driftVersionId || !driftDatasetId || driftInFlight.current) return
    driftInFlight.current = true; setAssessingDrift(true); setDriftError('')
    try {
      const report = await createDriftAssessment(token, driftModelId, driftDatasetId, driftVersionId)
      setDriftReports((current) => [report, ...current.filter((item) => item.id !== report.id)])
    } catch (reason) {
      setDriftError(reason instanceof Error ? reason.message : 'Drift assessment failed.')
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason)
    } finally { driftInFlight.current = false; setAssessingDrift(false) }
  }

  const predictionVisible = Boolean(predictionModel)
  return <>
    <Heading eyebrow="05 — MODELS" title="Saved models" description="Manage saved model versions, inference, retraining, and drift assessments." action={<span className="count-badge">{models.length} models</span>} />
    {error && <div className="inline-alert" role="alert">{error}<button className="text-action" onClick={() => setError('')}>Dismiss</button></div>}
    {retrainSuccess && <div className="inline-success" role="status">{retrainSuccess}<button className="text-action" onClick={() => setRetrainSuccess('')}>Dismiss</button><button className="text-action" onClick={() => { setRetrainModel(null); onNavigate('System Monitoring') }}>Open System Monitoring</button></div>}
    <div className="panel-toolbar models-toolbar"><label className="search-field"><Icon name="search" size={16}/><input aria-label="Search models" placeholder="Search models" value={query} onChange={(event) => setQuery(event.target.value)}/></label><span className="demo-badge">Saved model versions</span></div>
    {loading ? <section className="workspace-panel"><p role="status">Loading saved models…</p></section> : !models.length ? <section className="workspace-panel"><EmptyState icon="beaker" title="No saved models yet" text="Save a completed training candidate from Pipeline to add it here."/></section> : !visibleModels.length ? <EmptyState icon="search" title="No matching models" text="Try another model, algorithm, dataset, or task name."/> : <section className="model-grid">{visibleModels.map((model) => {
      const latest = model.versions[0]
      const latestDatasetId = typeof latest?.training_parameters.dataset_id === 'string' ? latest.training_parameters.dataset_id : model.source_dataset_id
      const sourceName = typeof latest?.training_parameters.dataset_name === 'string' ? latest.training_parameters.dataset_name : datasetName(latestDatasetId)
      const algorithmDiffers = latest && latest.algorithm.trim().toLowerCase() !== model.name.trim().toLowerCase()
      return <article className="workspace-panel model-card" key={model.id}>
        <div className="model-card-heading"><div><div className="eyebrow">SAVED MODEL</div><h2>{model.name}</h2></div><span className="model-task-label">{model.problem_type}</span></div>
        <dl className="model-meta-grid"><div><dt>Dataset</dt><dd>{sourceName}</dd></div><div><dt>Versions</dt><dd>{model.versions.length}</dd></div>{algorithmDiffers && <div><dt>Algorithm</dt><dd>{latest.algorithm}</dd></div>}<div><dt>Latest</dt><dd>{latest ? `v${latest.version_number} · ${latest.algorithm}` : 'No saved version'}</dd></div></dl>
        {latest && <div className="model-version-latest"><span>Latest version · v{latest.version_number}</span><small>{formatDate(latest.created_at)}</small></div>}
        {model.versions.length > 0 ? <details className="model-version-history"><summary>Version history <span>{model.versions.length}</span></summary><div className="model-version-list">{model.versions.map((version) => {
          const versionDatasetId = typeof version.training_parameters.dataset_id === 'string' ? version.training_parameters.dataset_id : model.source_dataset_id
          const versionDatasetName = typeof version.training_parameters.dataset_name === 'string' ? version.training_parameters.dataset_name : datasetName(versionDatasetId)
          const sourceVersion = typeof version.training_parameters.source_model_version_id === 'string' ? model.versions.find((item) => item.id === version.training_parameters.source_model_version_id) : undefined
          return <details key={version.id}><summary>v{version.version_number} · {version.algorithm}{version.id === latest?.id ? ' · latest' : ''}</summary><div className="model-version-entry-actions"><span>{version.algorithm} · {versionDatasetName} · {formatDate(version.created_at)}</span><button className="model-version-delete-action" type="button" aria-label={`Delete version ${version.version_number} of ${model.name}`} disabled={deletingVersion} onClick={() => { setVersionDeleteError(''); setVersionDeleteTarget({model, version}) }}><Icon name="trash" size={13}/>Delete Version</button></div>{sourceVersion && <p>Retrained from v{sourceVersion.version_number}</p>}<p>Preprocessing: {version.training_parameters.preprocessing_enabled ? 'enabled' : 'default safe transforms'} · {JSON.stringify(version.training_parameters.preprocessing_config ?? {})}</p><CandidateMetrics metrics={version.metrics} problemType={model.problem_type} algorithm={version.algorithm} status="saved"/></details>
        })}</div></details> : null}
        {model.versions.length === 0 && <p className="model-no-versions" role="status">No saved versions. Run Prediction and Retrain are unavailable until a new candidate is saved.</p>}
        <div className="model-card-actions"><button className="primary-button workspace-primary-action" disabled={!latest} onClick={() => void loadPredictionSchema(model)}>Run Prediction</button><button className="secondary-button workspace-primary-action" disabled={!latest} onClick={() => openRetraining(model)}>Retrain</button><button className="text-action danger model-delete-action" disabled={deleting} onClick={() => { setDeleteError(''); setDeleteTarget(model) }}>Delete</button></div>
      </article>
    })}</section>}

    <section className="workspace-panel model-drift-panel">
      <div className="panel-title"><div><div className="eyebrow">MODEL QUALITY</div><h2>Data Drift Assessment</h2><p>Compare a dataset against the exact source data and version used by a saved model.</p></div></div>
      {!models.length || !datasets.length ? <EmptyState icon="activity" title="Drift assessment needs a model and data" text="Save a model and upload a comparison dataset to run a statistical assessment."/> : <form className="monitoring-form monitoring-inline-form" onSubmit={(event) => void assessDrift(event)}>
        <label className="form-field">Saved model<select required value={driftModelId} onChange={(event) => { const next = models.find((item) => item.id === event.target.value); setDriftModelId(event.target.value); setDriftVersionId(next?.versions[0]?.id ?? '') }}><option value="">Select saved model</option>{models.map((model) => <option key={model.id} value={model.id}>{model.name}</option>)}</select></label>
        <label className="form-field">Source model version<select required value={driftVersionId} onChange={(event) => setDriftVersionId(event.target.value)} disabled={!driftModel?.versions.length}><option value="">Select version</option>{driftModel?.versions.map((version) => <option key={version.id} value={version.id}>v{version.version_number} · {version.algorithm}</option>)}</select></label>
        <label className="form-field">Comparison dataset<select required value={driftDatasetId} onChange={(event) => setDriftDatasetId(event.target.value)}><option value="">Select dataset</option>{datasets.map((dataset) => <option key={dataset.id} value={dataset.id}>{dataset.name}</option>)}</select></label>
        <button className="secondary-button workspace-primary-action" disabled={assessingDrift || !driftModelId || !driftVersionId || !driftDatasetId}>{assessingDrift ? 'Assessing…' : 'Assess Drift'}</button>
      </form>}
      {driftError && <div className="inline-alert" role="alert">{driftError}</div>}
      <details className="drift-history"><summary>Assessment history <span>{driftReports.length}</span></summary>{!driftReports.length ? <EmptyState icon="chart" title="No drift assessments yet" text="Assessments are created only when you submit a comparison."/> : <div className="drift-report-list">{driftReports.map((report) => {
        const failed = report.status === 'assessment_failed'
        const sourceModel = models.find((item) => item.id === report.model_id)
        const currentDataset = datasetName(report.current_dataset_id)
        return <details key={report.id} className="drift-report-entry"><summary><span className={`monitor-status status-${report.status}`}>{failed ? 'Assessment failed' : report.status.replaceAll('_', ' ')}</span> · {sourceModel?.name ?? 'Saved model'} v{report.result.model_version_number ?? '—'} · {currentDataset} · {new Date(report.created_at).toLocaleString()}</summary>
          {failed ? <p className="candidate-error">{report.result.compatibility?.message ?? report.result.model_prediction_drift?.message ?? 'The assessment could not evaluate any distributions.'}</p> : <><p className="config-note">{report.result.drifted_feature_count} of {report.result.evaluated_feature_count} evaluated distributions show drift.</p>{report.result.compatibility?.message && <p className={report.result.compatibility.compatible ? 'config-note' : 'candidate-error'}>{report.result.compatibility.message}</p>}<div className="table-scroll"><table className="data-table"><thead><tr><th>Feature</th><th>Method</th><th>Statistic</th><th>p-value</th><th>Drift</th></tr></thead><tbody>{report.result.features.map((feature, index) => <tr key={`${feature.feature}-${index}`}><td>{feature.feature}</td><td>{feature.method}</td><td>{feature.statistic == null ? 'Unavailable' : feature.statistic.toFixed(4)}</td><td>{feature.p_value == null ? 'Unavailable' : feature.p_value.toPrecision(3)}</td><td>{feature.drifted == null ? feature.message ?? 'Not evaluated' : feature.drifted ? 'Detected' : 'Not detected'}</td></tr>)}</tbody></table></div><p className="config-note">Model prediction drift: {report.result.model_prediction_drift?.available ? report.result.model_prediction_drift.drifted ? `Detected (p=${report.result.model_prediction_drift.p_value?.toPrecision(3) ?? 'unavailable'})` : `Not detected (p=${report.result.model_prediction_drift.p_value?.toPrecision(3) ?? 'unavailable'})` : report.result.model_prediction_drift?.message ?? 'Unavailable'}</p><small>{report.result.limitations}</small></>}
        </details>
      })}</div>}</details>
    </section>

    {predictionVisible && <div className="prediction-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !predicting) closePrediction() }}><section className="prediction-panel workspace-panel" role="dialog" aria-modal="true" aria-labelledby="prediction-title"><button className="prediction-close text-action" disabled={predicting} onClick={closePrediction}>Close</button>{schemaLoading ? <p role="status">Loading model feature schema…</p> : schema ? <><div className="eyebrow">MODEL INFERENCE</div><h2 id="prediction-title">Run prediction</h2><div className="prediction-model-meta"><strong>{schema.model_name}</strong><span>{schema.problem_type} · {schema.dataset_name}</span><label className="form-field">Model version<select aria-label="Model version" disabled={predicting || schemaLoading} value={schema.version_id} onChange={(event) => { const versionId = event.target.value; if (predictionModel) void loadPredictionSchema(predictionModel, versionId) }}>{predictionModel?.versions.map((version) => <option key={version.id} value={version.id}>v{version.version_number} · {version.algorithm}{version.id === predictionModel.versions[0]?.id ? ' · latest (default)' : ''}</option>)}</select></label><small>Prediction requests use the selected saved version.</small></div><form onSubmit={(event) => { event.preventDefault(); void submitPrediction() }}><div className="prediction-fields">{schema.features.map((feature) => <label className="form-field" key={feature.name}>{feature.name}{feature.type === 'categorical' && feature.categories.length > 0 ? <><select required={feature.required && !feature.allow_custom} value={values[feature.name] ?? ''} onChange={(event) => setValues((old) => ({...old, [feature.name]: event.target.value}))}><option value="">Select {feature.name}</option>{feature.categories.map((choice) => <option key={choice} value={choice}>{choice}</option>)}</select>{feature.allow_custom && <input aria-label={`Custom ${feature.name}`} placeholder="Or enter another category" value={values[feature.name] && !feature.categories.includes(values[feature.name]) ? values[feature.name] : ''} onChange={(event) => setValues((old) => ({...old, [feature.name]: event.target.value}))}/>}</> : feature.type === 'boolean' ? <select required={feature.required} value={values[feature.name] ?? ''} onChange={(event) => setValues((old) => ({...old, [feature.name]: event.target.value}))}><option value="">Choose…</option><option value="true">True</option><option value="false">False</option></select> : <input required={feature.required} type={feature.type === 'number' ? 'number' : 'text'} step={feature.type === 'number' ? 'any' : undefined} value={values[feature.name] ?? ''} onChange={(event) => setValues((old) => ({...old, [feature.name]: event.target.value}))}/>}</label>)}</div>{predictionError && <div className="inline-alert" role="alert">{predictionError}</div>}<div className="prediction-actions"><button type="button" className="secondary-button" disabled={predicting} onClick={() => { setValues({}); setResult(null); setPredictionError('') }}>Clear inputs</button><button type="submit" className={`primary-button workspace-primary-action ${predicting ? 'is-loading' : ''}`} disabled={predicting || !schema.features.length}>{predicting ? 'Predicting…' : 'Run Prediction'}</button></div></form>{result && <div className="prediction-result" role="status"><div className="eyebrow">PREDICTION RESULT</div><strong>Predicted {schema.target_column || (schema.problem_type === 'classification' ? 'class' : 'value')}: {schema.problem_type === 'classification' ? displayClassLabel(result.predicted_label ?? result.predictions[0]) : String(result.predictions[0])}</strong><span>{schema.algorithm} · {schema.model_name} v{result.version}</span>{(result.probability_pairs?.[0] || result.probabilities?.[0]) && <><div className="probability-list">{result.probability_pairs?.[0] ? result.probability_pairs[0].map(({class_label, probability}, index) => <span key={`${String(class_label)}-${index}`}>{displayClassLabel(class_label)}: {(probability * 100).toFixed(1)}%</span>) : Object.entries(result.probabilities![0]).map(([label, probability]) => <span key={label}>{displayClassLabel(label)}: {(probability * 100).toFixed(1)}%</span>)}</div><small>Probabilities are model confidence estimates, not guarantees of correctness.</small></>}{result.warnings.map((warning, index) => <div className="prediction-warning" key={`${warning.row}-${warning.feature}-${index}`} role="status">{warning.message}</div>)}</div>}</> : predictionError ? <div className="inline-alert" role="alert">{predictionError}<button className="text-action" onClick={() => predictionModel && void loadPredictionSchema(predictionModel, predictionVersionId)}>Retry</button></div> : <p role="status">No saved version is available for this model.</p>}</section></div>}
    {retrainModel && <RetrainModelDialog key={retrainModel.id} token={token} model={retrainModel} datasets={datasets} selectedDatasetId={retrainDatasetId} onDatasetChange={setRetrainDatasetId} preprocessingMode={retrainPreprocessingMode} onPreprocessingModeChange={setRetrainPreprocessingMode} imputeMissing={retrainImputeMissing} onImputeMissingChange={setRetrainImputeMissing} removeDuplicates={retrainRemoveDuplicates} onRemoveDuplicatesChange={setRetrainRemoveDuplicates} testSize={retrainTestSize} onTestSizeChange={setRetrainTestSize} randomState={retrainRandomState} onRandomStateChange={setRetrainRandomState} onSessionExpired={onSessionExpired} busy={retraining} error={retrainError} success={retrainSuccess} onSubmit={(event, options) => void submitRetraining(event, options)} onClose={() => { if (!retraining) setRetrainModel(null) }} onMonitoring={() => { setRetrainModel(null); onNavigate('System Monitoring') }}/ >}
    {deleteTarget && <DeleteSavedModelDialog model={deleteTarget} deleting={deleting} error={deleteError} onCancel={() => { if (!deleting) setDeleteTarget(null) }} onConfirm={() => void confirmModelDelete()}/>}
    {versionDeleteTarget && <DeleteSavedModelVersionDialog model={versionDeleteTarget.model} version={versionDeleteTarget.version} datasetName={typeof versionDeleteTarget.version.training_parameters.dataset_name === 'string' ? versionDeleteTarget.version.training_parameters.dataset_name : datasetName(typeof versionDeleteTarget.version.training_parameters.dataset_id === 'string' ? versionDeleteTarget.version.training_parameters.dataset_id : versionDeleteTarget.model.source_dataset_id)} deleting={deletingVersion} error={versionDeleteError} onCancel={() => { if (!deletingVersion) setVersionDeleteTarget(null) }} onConfirm={() => void confirmVersionDelete()}/>}
  </>
}

function RetrainModelDialog({ token, model, datasets, selectedDatasetId, onDatasetChange, preprocessingMode, onPreprocessingModeChange, imputeMissing, onImputeMissingChange, removeDuplicates, onRemoveDuplicatesChange, testSize, onTestSizeChange, randomState, onRandomStateChange, onSessionExpired, busy, error, success, onSubmit, onClose, onMonitoring }: { token: string; model: SavedModel; datasets: Dataset[]; selectedDatasetId: string; onDatasetChange: (next: string) => void; preprocessingMode: 'reuse_saved' | 'configure'; onPreprocessingModeChange: (next: 'reuse_saved' | 'configure') => void; imputeMissing: boolean; onImputeMissingChange: (next: boolean) => void; removeDuplicates: boolean; onRemoveDuplicatesChange: (next: boolean) => void; testSize: number; onTestSizeChange: (next: number) => void; randomState: number; onRandomStateChange: (next: number) => void; onSessionExpired: (reason: unknown) => void; busy: boolean; error: string; success: string; onSubmit: (event: React.FormEvent, options: {datasetId: string; preprocessingMode: 'reuse_saved' | 'configure'; preprocessingConfig: Record<string, unknown>}) => void; onClose: () => void; onMonitoring: () => void }) {
  const latest = model.versions[0]
  const [compatibility, setCompatibility] = useState<Awaited<ReturnType<typeof getRetrainingCompatibility>> | null>(null)
  const [validating, setValidating] = useState(false)
  const [validationError, setValidationError] = useState('')
  const validationSequence = useRef(0)
  const selectedDataset = datasets.find((dataset) => dataset.id === selectedDatasetId)
  useEffect(() => {
    if (!selectedDatasetId) { setCompatibility(null); return }
    const sequence = ++validationSequence.current
    setValidating(true); setCompatibility(null); setValidationError('')
    void getRetrainingCompatibility(token, model.id, selectedDatasetId, preprocessingMode).then((result) => {
      if (sequence === validationSequence.current) setCompatibility(result)
    }).catch((reason) => {
      if (sequence !== validationSequence.current) return
      setValidationError(reason instanceof Error ? reason.message : 'Dataset compatibility could not be checked.')
      if (reason instanceof ApiError && reason.status === 401) onSessionExpired(reason)
    }).finally(() => { if (sequence === validationSequence.current) setValidating(false) })
    return () => { validationSequence.current += 1 }
  }, [token, model.id, selectedDatasetId, preprocessingMode, onSessionExpired])
  const sourcePreprocessing = latest?.training_parameters.preprocessing_config as Record<string, unknown> | undefined
  const compatible = compatibility?.status !== 'incompatible' && Boolean(compatibility) && !validating
  return <div className="modal-backdrop" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget && !busy) onClose() }}><section className="modal-card model-retrain-modal" role="dialog" aria-modal="true" aria-labelledby="retrain-model-title"><div className="modal-heading"><div><div className="eyebrow">NEW TRAINING JOB</div><h2 id="retrain-model-title">Retrain {model.name}</h2></div><button className="icon-action" aria-label="Close retraining" disabled={busy} onClick={onClose}><Icon name="close"/></button></div><p className="config-note">Source model version: v{latest?.version_number ?? '—'} · {latest?.algorithm ?? 'Unavailable'}<br/>Task: {model.problem_type} · Algorithm stays locked to this version.<br/>Retraining creates an independent job. Existing versions remain unchanged.</p>{success ? <div className="inline-success" role="status">{success}<button className="text-action" onClick={onMonitoring}>Open System Monitoring</button></div> : <form className="monitoring-form" onSubmit={(event) => onSubmit(event, {datasetId: selectedDatasetId, preprocessingMode, preprocessingConfig: {impute_missing: imputeMissing, remove_duplicates: removeDuplicates}})}><div className="retrain-dialog-section"><div className="eyebrow">1 — SELECT DATASET</div><label className="form-field">Training dataset<select required value={selectedDatasetId} disabled={busy || !datasets.length} onChange={(event) => onDatasetChange(event.target.value)}><option value="">Select dataset</option>{datasets.map((dataset) => <option key={dataset.id} value={dataset.id}>{dataset.name} · {dataset.rowCount.toLocaleString()} rows · {dataset.columnCount} columns</option>)}</select></label>{selectedDataset && <small className="config-note">{selectedDataset.name} · {selectedDataset.rowCount.toLocaleString()} rows · {selectedDataset.columnCount} columns</small>}</div><div className="retrain-dialog-section"><div className="eyebrow">2 — DATASET COMPATIBILITY</div>{validating && <p role="status">Checking required features, target, data types, and preprocessing…</p>}{validationError && <div className="inline-alert" role="alert">{validationError}</div>}{compatibility && <div className={`retraining-compatibility compatibility-${compatibility.status}`} role={compatibility.status === 'incompatible' ? 'alert' : 'status'}><strong>{compatibility.status === 'compatible' ? 'Compatible' : compatibility.status === 'compatible_with_changes' ? 'Compatible with changes' : 'Incompatible'}</strong>{compatibility.errors.map((message) => <p key={message}>{message}</p>)}{compatibility.warnings.map((message) => <p key={message}>{message}</p>)}{compatibility.required_features.length > 0 && <small>{compatibility.required_features.length} required feature(s) · target “{compatibility.target_column}”</small>}</div>}</div><div className="retrain-dialog-section"><div className="eyebrow">3 — MODEL CONFIGURATION</div><p className="config-note"><strong>{latest?.algorithm ?? 'Algorithm unavailable'}</strong> · locked to saved model v{latest?.version_number ?? '—'}.</p><label className="form-field">Preprocessing strategy<select value={preprocessingMode} disabled={busy} onChange={(event) => onPreprocessingModeChange(event.target.value as 'reuse_saved' | 'configure')}><option value="reuse_saved">Reuse saved preprocessing configuration</option><option value="configure">Configure for selected dataset</option></select></label><p className="config-note">Fitted imputers, scalers, and categorical encoders are refit using the new training split only. Validation and test rows use the fitted training transformations.</p>{preprocessingMode === 'configure' ? <div className="preprocessing-options"><label className="preprocessing-toggle"><input type="checkbox" checked={imputeMissing} onChange={(event) => onImputeMissingChange(event.target.checked)}/> Impute missing feature values</label><label className="preprocessing-toggle"><input type="checkbox" checked={removeDuplicates} onChange={(event) => onRemoveDuplicatesChange(event.target.checked)}/> Remove duplicate rows</label></div> : <small className="config-note">Saved settings: {JSON.stringify(sourcePreprocessing ?? {}) || 'default safe transforms'}</small>}</div><div className="retrain-dialog-section"><div className="eyebrow">4 — TRAINING PARAMETERS</div><div className="training-options"><label className="form-field">Test size<input type="number" min="0.1" max="0.5" step="0.05" value={testSize} disabled={busy} onChange={(event) => onTestSizeChange(Number(event.target.value))}/></label><label className="form-field">Random state<input type="number" min="0" step="1" value={randomState} disabled={busy} onChange={(event) => onRandomStateChange(Number(event.target.value))}/></label></div></div>{error && <div className="inline-alert" role="alert">{error}</div>}<div className="modal-actions"><button type="button" className="secondary-button" disabled={busy} onClick={onClose}>Cancel</button><button className="primary-button workspace-primary-action" disabled={busy || validating || !compatible || !selectedDatasetId}>{busy ? 'Starting retraining…' : validating ? 'Validating…' : 'Start retraining'}</button></div></form>}</section></div>
}

function DeleteSavedModelDialog({ model, deleting, error, onCancel, onConfirm }: { model: SavedModel; deleting: boolean; error: string; onCancel: () => void; onConfirm: () => void }) {
  const cancelRef = useRef<HTMLButtonElement>(null)
  const dialogRef = useRef<HTMLElement>(null)
  const cancelAction = useRef(onCancel)
  const deletingAction = useRef(deleting)
  cancelAction.current = onCancel
  deletingAction.current = deleting
  useEffect(() => {
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    cancelRef.current?.focus()
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape' && !deletingAction.current) { event.preventDefault(); cancelAction.current(); return }
      if (event.key !== 'Tab') return
      const dialog = dialogRef.current
      if (!dialog) return
      const focusable = [...dialog.querySelectorAll<HTMLElement>('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')]
      if (!focusable.length) { event.preventDefault(); dialog.focus(); return }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => { document.removeEventListener('keydown', onKeyDown); previousFocus?.focus() }
  }, [])
  useEffect(() => { if (deleting) dialogRef.current?.focus() }, [deleting])
  return <div className="modal-backdrop" role="presentation"><section ref={dialogRef} className="modal-card confirm-modal model-delete-modal" role="alertdialog" aria-modal="true" aria-labelledby="model-delete-title" aria-describedby="model-delete-description" tabIndex={-1}><span className="confirm-icon"><Icon name="trash"/></span><h2 id="model-delete-title">Delete {model.name}?</h2><p id="model-delete-description">This permanently deletes the saved model and its {model.versions.length} saved version record(s), along with drift assessment reports tied to this model. The action cannot be undone.</p><div className="model-delete-impact"><strong>Unaffected</strong><span>Source dataset, training jobs, and experiment history remain.</span><span>Model artifact files are retained; no shared artifact files are deleted.</span></div>{error && <div className="inline-alert" role="alert">{error}</div>}<div className="modal-actions"><button ref={cancelRef} className="secondary-button" disabled={deleting} onClick={onCancel}>Cancel</button><button className="danger-button" disabled={deleting} onClick={onConfirm}>{deleting ? 'Deleting…' : 'Delete saved model'}</button></div></section></div>
}

function DeleteSavedModelVersionDialog({ model, version, datasetName, deleting, error, onCancel, onConfirm }: { model: SavedModel; version: SavedModelVersion; datasetName: string; deleting: boolean; error: string; onCancel: () => void; onConfirm: () => void }) {
  const cancelRef = useRef<HTMLButtonElement>(null)
  const dialogRef = useRef<HTMLElement>(null)
  const cancelAction = useRef(onCancel)
  const deletingAction = useRef(deleting)
  cancelAction.current = onCancel
  deletingAction.current = deleting
  useEffect(() => {
    const previousFocus = document.activeElement instanceof HTMLElement ? document.activeElement : null
    cancelRef.current?.focus()
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === 'Escape' && !deletingAction.current) { event.preventDefault(); cancelAction.current(); return }
      if (event.key !== 'Tab') return
      const dialog = dialogRef.current
      if (!dialog) return
      const focusable = [...dialog.querySelectorAll<HTMLElement>('button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])')]
      if (!focusable.length) { event.preventDefault(); dialog.focus(); return }
      const first = focusable[0]
      const last = focusable[focusable.length - 1]
      if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last.focus() }
      else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first.focus() }
    }
    document.addEventListener('keydown', onKeyDown)
    return () => { document.removeEventListener('keydown', onKeyDown); previousFocus?.focus() }
  }, [])
  useEffect(() => { if (deleting) dialogRef.current?.focus() }, [deleting])
  return <div className="modal-backdrop" role="presentation"><section ref={dialogRef} className="modal-card confirm-modal model-delete-modal version-delete-modal" role="alertdialog" aria-modal="true" aria-labelledby="model-version-delete-title" aria-describedby="model-version-delete-description" tabIndex={-1}><span className="confirm-icon"><Icon name="trash"/></span><h2 id="model-version-delete-title">Delete v{version.version_number}?</h2><p id="model-version-delete-description">Delete version v{version.version_number} of “{model.name}” trained with {datasetName}. The saved version record and its version-specific information will be removed. The dataset and other versions will remain unchanged.</p><div className="model-delete-impact"><strong>Version artifacts</strong><span>Unshared model and preprocessing artifacts for v{version.version_number} will be deleted where safely owned by this version.</span><span>Training job and experiment history will remain for audit. This action cannot be undone.</span></div>{error && <div className="inline-alert" role="alert">{error}</div>}<div className="modal-actions"><button ref={cancelRef} className="secondary-button" disabled={deleting} onClick={onCancel}>Cancel</button><button className="danger-button" disabled={deleting} onClick={onConfirm}>{deleting ? 'Deleting version…' : 'Delete Version'}</button></div></section></div>
}

function MonitoringPage({ token, onSessionExpired, onNavigate }: { token: string; onSessionExpired: (reason: unknown) => void; onNavigate: (page: Page) => void }) {
  const [trainingJobs, setTrainingJobs] = useState<TrainingJob[]>([])
  const [preprocessingJobs, setPreprocessingJobs] = useState<PreprocessingJobRecord[]>([])
  const [models, setModels] = useState<SavedModel[]>([])
  const [datasets, setDatasets] = useState<DatasetRecord[]>([])
  const [events, setEvents] = useState<OperationalEvent[]>([])
  const [notifications, setNotifications] = useState<OperationalEvent[]>([])
  const [loading, setLoading] = useState(true)
  const [refreshing, setRefreshing] = useState(false)
  const [error, setError] = useState('')
  const [actionError, setActionError] = useState('')
  const [actionSuccess, setActionSuccess] = useState('')
  const [cancellingJobId, setCancellingJobId] = useState<string | null>(null)
  const [comparisons, setComparisons] = useState<Record<string, Awaited<ReturnType<typeof compareTrainingJob>>>>({})
  const loadingRef = useRef(false)

  async function loadMonitoring(initial = false) {
    if (loadingRef.current || !token) return
    loadingRef.current = true
    if (initial) setLoading(true)
    setError('')
    try {
      const [jobResult, prepResult, modelResult, datasetResult, eventResult, notificationResult] = await Promise.all([
        getMonitoringJobs(token), getPreprocessingJobs(token), getSavedModels(token), getDatasets(token),
        getMonitoringEvents(token), getMonitoringNotifications(token),
      ])
      setTrainingJobs(jobResult.items)
      setPreprocessingJobs(prepResult.items)
      setModels(modelResult.items)
      setDatasets(datasetResult.items)
      setEvents(eventResult.items)
      setNotifications(notificationResult.items)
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

  const activeJobs = trainingJobs.filter((job) => isActiveTrainingStatus(job.status)).length
  const completedJobs = trainingJobs.filter((job) => job.status === 'completed').length
  const failedJobs = trainingJobs.filter((job) => ['failed','partially_completed'].includes(job.status)).length
  return <>
    <Heading eyebrow="06 — OPERATIONS" title="System activity" description="Monitor active training, preprocessing, notifications, and account activity." action={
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
        {!trainingJobs.length ? <EmptyState icon="activity" title="No training jobs yet" text="Start an initial training run from Pipeline or retrain a saved model from Models."/> : <div className="monitoring-job-list">{trainingJobs.map((job) => {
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
              <div className="table-scroll"><table className="data-table"><thead><tr><th>Candidate</th><th>Status</th><th>Duration</th><th>Evaluation</th><th>Action</th></tr></thead><tbody>{job.experiments.map((candidate) => {
                const sourceVersionId = typeof candidate.parameters.source_model_version_id === 'string' ? candidate.parameters.source_model_version_id : ''
                const sourceVersion = sourceModel?.versions.find((version) => version.id === sourceVersionId)
                const candidateDatasetName = typeof candidate.parameters.dataset_name === 'string' ? candidate.parameters.dataset_name : dataset?.name
                return <tr key={candidate.id}><td>{candidate.algorithm}{candidate.mlflow_run_id && <small>MLflow {candidate.mlflow_run_id.slice(0, 8)}</small>}{job.job_type === 'retraining' && <small>Source: {sourceVersion ? `v${sourceVersion.version_number}` : candidate.parameters.saved_model_version_deleted === true ? `deleted v${String(candidate.parameters.deleted_saved_model_version_number ?? '—')}` : 'saved version'} · Dataset: {candidateDatasetName ?? 'Unavailable'}</small>}</td><td><strong>{candidate.status.replaceAll('_', ' ')}</strong>{candidate.error_message && <small className="candidate-error">{candidate.error_message}</small>}{candidate.parameters.saved_model_version_deleted === true && <small className="config-note">Saved version v{String(candidate.parameters.deleted_saved_model_version_number ?? '—')} was deleted; training history remains.</small>}</td><td>{formatMetric(candidate.execution_seconds, 'seconds')}</td><td>{candidate.status === 'completed' ? <><CandidateMetrics metrics={candidate.metrics} problemType={job.problem_type} algorithm={candidate.algorithm} status={candidate.status} duration={candidate.execution_seconds}/>{job.job_type === 'retraining' && sourceVersion && comparison && <small className="config-note">Compared with saved v{sourceVersion.version_number}: {comparison.primary_metric} {formatMetric(sourceVersion.metrics[comparison.primary_metric], ['accuracy','precision','recall','f1','roc_auc'].includes(comparison.primary_metric) ? 'percent' : 'number')} → candidate {formatMetric(candidate.metrics[comparison.primary_metric], ['accuracy','precision','recall','f1','roc_auc'].includes(comparison.primary_metric) ? 'percent' : 'number')}</small>}</> : <span>{candidate.error_message || `No evaluation available for this ${candidate.status.replaceAll('_', ' ')} candidate.`}</span>}</td><td>{candidate.status === 'completed' && candidate.parameters.saved_model_version_deleted !== true && <button className="secondary-button" onClick={() => void handleSaveCandidate(job, candidate.id, candidate.algorithm)}>Save{job.job_type === 'retraining' ? ' new version' : ' model'}</button>}</td></tr>
              })}</tbody></table></div>
              {job.execution_logs.length > 0 && <div className="monitoring-logs"><strong>Execution log</strong>{job.execution_logs.map((entry, index) => <p key={`${entry.time}-${index}`}><time>{new Date(entry.time).toLocaleTimeString()}</time> {entry.message}</p>)}</div>}
              <button className="text-action workspace-text-link" onClick={() => void handleCompare(job)}>Compare candidates</button>
              {comparison && <div className="comparison-summary"><strong>Recommendation: {comparison.recommended_candidate_id ? comparison.candidates.find((item) => item.id === recommended)?.algorithm : 'Unavailable'}</strong><span>{comparison.primary_metric} · {comparison.direction === 'maximize' ? 'higher is better' : 'lower is better'} · recommendation only</span><div className="table-scroll"><table className="data-table"><thead><tr><th>Algorithm</th><th>Status</th><th>{comparison.primary_metric}</th><th>Result</th></tr></thead><tbody>{comparison.candidates.map((candidate) => <tr key={candidate.id}><td>{candidate.algorithm}</td><td>{candidate.status.replaceAll('_', ' ')}</td><td>{formatMetric(candidate.metrics[comparison.primary_metric], ['accuracy','precision','recall','f1','roc_auc'].includes(comparison.primary_metric) ? 'percent' : 'number')}</td><td>{candidate.id === recommended ? 'Recommended' : candidate.error_message ?? '—'}</td></tr>)}</tbody></table></div></div>}
            </details>
          </article>
        })}</div>}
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
  const [previewDataset, setPreviewDataset] = useState<DatasetPreviewTarget | null>(null)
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
    setPreviewDataset({ id: dataset.id, name: dataset.name, original_filename: dataset.originalFilename, file_size: dataset.fileSize, row_count: dataset.rowCount, column_count: dataset.columnCount, columns: dataset.headers.map((name, index) => ({ name, data_type: dataset.columnTypes[index] ?? 'unknown' })), created_at: dataset.createdAt })
  }

  function previewProcessedDataset(version: PreprocessedDatasetRecord) {
    setPreviewDataset({
      id: version.source_dataset_id,
      name: version.name,
      original_filename: version.name,
      file_size: version.file_size,
      row_count: version.row_count,
      column_count: version.column_count,
      columns: version.columns,
      created_at: version.created_at,
      version_id: version.id,
      version_number: version.version_number,
    })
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
      <div className="nav-label">WORKSPACE</div><TreeNav items={navigation} activeId={page} onSelect={(id) => { const destination = navigation.find((item) => item.id === id); if (destination) navigate(destination.id) }}/>
      <div className="sidebar-bottom"><div className="profile-container"><button className="profile-row profile-trigger" aria-expanded={profileOpen} onClick={() => setProfileOpen((open) => !open)}><div className="profile-avatar">{user.username.charAt(0).toUpperCase()}</div><div className="profile-info"><strong>{user.username}</strong><span>{user.email}</span></div><Icon name="chevron" size={15}/></button>{profileOpen && <div className="profile-menu"><strong>{user.username}</strong><span>{user.email}</span><button onClick={() => setProfileOpen(false)}>Account <small>Profile settings coming soon</small></button><button className="signout-button" onClick={signOut}>Sign out</button></div>}</div></div>
    </aside>
    <main className="main-area"><header className="topbar"><button className="mobile-menu" aria-label="Open navigation" onClick={() => setMobileNav(true)}><Icon name="menu"/></button><div className="breadcrumbs"><button onClick={() => navigate('Home')}>Workspace</button><Icon name="chevron" size={13}/><strong>{page === 'Home' ? 'Overview' : page}</strong></div><div className="topbar-actions"><button className="icon-button notification-button" aria-label={unreadCount == null ? 'Notifications' : `${unreadCount} unread notifications`} onClick={() => navigate('System Monitoring')}><Icon name="bell" size={18}/>{unreadCount != null && unreadCount > 0 && <span className="notification-count">{unreadCount > 99 ? '99+' : unreadCount}</span>}</button><span className="topbar-divider"/><span className="topbar-date">{user.username}</span><span className="topbar-user-avatar">{user.username.charAt(0).toUpperCase()}</span></div></header>
      <div className="content">
        {page === 'Home' && <HomePage datasets={datasets} datasetState={datasetsState} datasetError={datasetsError} onRetry={() => setReloadDatasets((current) => current + 1)} onNavigate={navigate} token={token ?? ''} onSessionExpired={expireSessionOnUnauthorized} onUnreadCount={updateUnreadCount}/>}
        {page === 'Datasets' && <DatasetPage datasets={datasets} state={datasetsState} error={datasetsError} onRetry={() => setReloadDatasets((current) => current + 1)} onUpload={uploadDataset} onDelete={setDeleteDataset} onPreview={previewDatasetFile} onPreviewVersion={previewProcessedDataset} onSelectVersion={(version) => { notify(`Selected ${version.name} (v${version.version_number ?? '—'}). It can be previewed here; pipeline integration is a next step.`); }} token={token} onSessionExpired={expireSessionOnUnauthorized} onVersionsLoaded={(versions) => setAllVersions(versions)}/>}
        {page === 'Visualize' && <VisualizationPage datasets={datasets} datasetState={datasetsState} datasetError={datasetsError} token={token} onRetry={() => setReloadDatasets((current) => current + 1)} onGoToDatasets={() => navigate('Datasets')} onSessionExpired={expireSessionOnUnauthorized}/>}
        {page === 'Pipeline' && <PipelinePage datasets={datasets} datasetState={datasetsState} datasetError={datasetsError} versions={allVersions} onRetry={() => setReloadDatasets((current) => current + 1)} onNavigate={navigate} token={token ?? ''} onSessionExpired={expireSessionOnUnauthorized}/>}
        {page === 'Models' && <ModelsPage token={token ?? ''} datasets={datasets} onSessionExpired={expireSessionOnUnauthorized} onNavigate={navigate}/>}
        {page === 'Preprocessing' && <PreprocessingPage datasets={datasets} datasetState={datasetsState} datasetError={datasetsError} token={token} onRetry={() => setReloadDatasets((current) => current + 1)} onNavigate={navigate} onSessionExpired={expireSessionOnUnauthorized} notify={notify}/>}
        {page === 'System Monitoring' && <MonitoringPage token={token ?? ''} onSessionExpired={expireSessionOnUnauthorized} onNavigate={navigate}/>}
        <footer className="footer"><span><span className="footer-mark">✳</span> Built for the work behind the model.</span><span>AUTONOMOUS ML ENGINEER <i>·</i> 2026</span></footer>
      </div>
    </main>
    {previewDataset && <DatasetPreviewDialog dataset={previewDataset} token={token} onSessionExpired={expireSessionOnUnauthorized} onClose={() => setPreviewDataset(null)}/>}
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
