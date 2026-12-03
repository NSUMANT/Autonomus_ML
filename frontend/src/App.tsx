import { useEffect, useMemo, useState } from 'react'
import { ApiError, type ApiUser, type DatasetRecord, deleteDataset as deleteDatasetApi, downloadDatasetFile, getCurrentUser, getDatasets, loginUser, registerUser, uploadDataset as uploadDatasetApi } from './api'

type IconName = 'grid' | 'database' | 'workflow' | 'beaker' | 'activity' | 'chart' | 'settings' | 'search' | 'bell' | 'plus' | 'arrow' | 'spark' | 'clock' | 'chevron' | 'menu' | 'close' | 'trash' | 'eye' | 'download' | 'check' | 'refresh'
type Page = 'Home' | 'Datasets' | 'Visualize' | 'Pipeline' | 'Models' | 'System Monitoring'
type Dataset = { id: string; name: string; originalFilename: string; fileSize: number; rowCount: number; columnCount: number; headers: string[]; columnTypes: string[]; rows: string[][] | null; createdAt: string }
type ChartType = 'Bar chart' | 'Pie chart' | 'Histogram' | 'Scatter plot' | 'Line chart' | 'Box plot' | 'Heatmap'

const navigation: { label: Page; icon: IconName }[] = [
  { label: 'Home', icon: 'grid' },
  { label: 'Datasets', icon: 'database' },
  { label: 'Visualize', icon: 'chart' },
  { label: 'Pipeline', icon: 'workflow' },
  { label: 'Models', icon: 'beaker' },
  { label: 'System Monitoring', icon: 'activity' },
]

const visualizationTypes: ChartType[] = ['Bar chart', 'Pie chart', 'Histogram', 'Scatter plot', 'Line chart', 'Box plot', 'Heatmap']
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
    download: <><path d="M12 3v12m-5-5 5 5 5-5M4 20h16"/></>,
    check: <path d="m5 12 4 4L19 6"/>,
    refresh: <><path d="M20 7v5h-5M4 17v-5h5"/><path d="M5.5 9A7 7 0 0 1 18 6l2 2M4 16l2 2a7 7 0 0 0 12.5-3"/></>,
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

function Heading({ eyebrow, title, description, action }: { eyebrow: string; title: string; description: string; action?: React.ReactNode }) {
  return <div className="page-heading"><div><div className="eyebrow"><span className="live-dot" /> {eyebrow}</div><h1>{title}<span className="heading-period">.</span></h1><p className="page-subtitle">{description}</p></div>{action}</div>
}

function EmptyState({ icon, title, text, action }: { icon: IconName; title: string; text: string; action?: React.ReactNode }) {
  return <div className="empty-state"><span className="empty-state-icon"><Icon name={icon} size={21} /></span><h3>{title}</h3><p>{text}</p>{action}</div>
}

function Metric({ label, value }: { label: string; value: string }) {
  return <div className="metric-tile"><span>{label}</span><strong>{value}</strong></div>
}

function HomePage({ datasets, datasetState, datasetError, onRetry, onNavigate, username }: { datasets: Dataset[]; datasetState: 'loading' | 'ready' | 'error'; datasetError: string | null; onRetry: () => void; onNavigate: (page: Page) => void; username: string }) {
  const actions: { page: Page; icon: IconName; title: string; description: string; action: string }[] = [
    { page: 'Datasets', icon: 'database', title: 'Manage datasets', description: 'Upload, preview, and organize original and processed data.', action: 'Open datasets' },
    { page: 'Visualize', icon: 'chart', title: 'Explore data', description: 'Build visualizations directly from dataset features.', action: 'Open Visualize' },
    { page: 'Pipeline', icon: 'workflow', title: 'Train models', description: 'Configure a pipeline and compare selected algorithms.', action: 'Open Pipeline' },
    { page: 'Models', icon: 'beaker', title: 'Saved models', description: 'Review models you have explicitly chosen to save.', action: 'Open Models' },
    { page: 'System Monitoring', icon: 'activity', title: 'System monitoring', description: 'Track jobs, alerts, and model retraining activity.', action: 'Open monitoring' },
  ]
  return <>
    <Heading eyebrow="YOUR WORKSPACE" title="Home" description={`Welcome back, ${username}! A clear view of your machine learning work, from data to deployment.`} />
    <section className="welcome-banner home-welcome"><div className="welcome-copy"><div className="welcome-eyebrow"><Icon name="spark" size={14} /> AUTONOMOUS ML ENGINEER</div><h2>Good work starts<br/>with <span>good data.</span></h2><p>Your workspace is ready. Bring in a dataset to explore it, then configure a training workflow when you are ready.</p><button className="welcome-button" onClick={() => onNavigate('Datasets')}>Add a dataset <Icon name="arrow" size={16}/></button></div><div className="banner-art" aria-hidden="true"><div className="art-glow"/><div className="art-ring ring-one"/><div className="art-ring ring-two"/><div className="art-ring ring-three"/><div className="art-core"><span>ML</span><i/><i/><i/><i/></div><div className="art-node node-top"><span className="node-glyph">⌘</span></div><div className="art-node node-right"><span className="node-glyph">↗</span></div><div className="art-node node-bottom"><span className="node-glyph">◉</span></div><div className="art-node node-left"><span className="node-glyph">✳</span></div><div className="art-caption">INTELLIGENCE, IN MOTION <span>·</span> 001</div></div><div className="banner-index">A<span>/</span>01</div></section>
    <div className="metric-grid"><Metric label="DATASETS" value={datasetState === 'loading' ? '…' : datasetState === 'error' ? '—' : String(datasets.length)}/><Metric label="SAVED MODELS" value="—"/><Metric label="ACTIVE TRAINING JOBS" value="—"/><Metric label="NOTIFICATIONS" value="—"/></div><p className="muted-note">Dataset count is loaded from your account. Model, job, and notification services are not implemented yet.</p>
    {datasetState === 'error' && <div className="inline-alert" role="alert">{datasetError ?? 'Could not load your datasets.'} <button className="text-action" onClick={onRetry}>Retry</button></div>}
    <div className="section-heading"><div><div className="eyebrow">WORKSPACE</div><h2>Go to a section</h2></div><span className="section-note"><Icon name="arrow" size={14}/> Choose a workspace</span></div>
    <div className="workspace-link-grid">{actions.map((item) => <button className="workspace-link-card" key={item.page} onClick={() => onNavigate(item.page)}><span className="workspace-link-icon"><Icon name={item.icon}/></span><strong>{item.title}</strong><span>{item.description}</span><i>{item.action}<Icon name="arrow" size={14}/></i></button>)}</div>
    <section className="home-activity"><div className="section-heading"><div><div className="eyebrow">LATEST ACTIVITY</div><h2>Recent activity</h2></div><button className="text-action" onClick={() => onNavigate('System Monitoring')}>View monitoring <Icon name="arrow" size={13}/></button></div><EmptyState icon="clock" title="Activity data unavailable" text="The backend does not yet provide activity history, so no server activity has been queried."/></section>
  </>
}

function DatasetPage({ datasets, state, error, onRetry, onUpload, onDelete, onPreview }: { datasets: Dataset[]; state: 'loading' | 'ready' | 'error'; error: string | null; onRetry: () => void; onUpload: (file: File) => Promise<void>; onDelete: (dataset: Dataset) => void; onPreview: (dataset: Dataset) => Promise<void> }) {
  const [query, setQuery] = useState('')
  const [uploadError, setUploadError] = useState('')
  const [previewError, setPreviewError] = useState('')
  const [uploading, setUploading] = useState(false)
  const [workingId, setWorkingId] = useState<string | null>(null)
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
  const uploadControl = <label className={`primary-button upload-button ${uploading ? 'is-loading' : ''}`}><Icon name={uploading ? 'refresh' : 'plus'} size={16}/> {uploading ? 'Reading CSV…' : 'Upload dataset'}<input type="file" accept=".csv,text/csv" disabled={uploading} onChange={(event) => { void chooseFile(event.target.files?.[0]); event.currentTarget.value = '' }}/></label>
  return <>
    <Heading eyebrow="DATA MANAGEMENT" title="Datasets" description="Upload, inspect, and visualize your account's original CSV files." action={uploadControl} />
    <div className="dataset-summary"><Metric label="DATASETS" value={state === 'loading' ? '…' : state === 'error' ? '—' : String(datasets.length)}/><Metric label="TOTAL ROWS" value={state === 'ready' ? datasets.reduce((sum, dataset) => sum + dataset.rowCount, 0).toLocaleString() : '—'}/><Metric label="TOTAL COLUMNS" value={state === 'ready' ? datasets.reduce((sum, dataset) => sum + dataset.columnCount, 0).toLocaleString() : '—'}/></div>
    <div className="panel-toolbar"><label className="search-field"><Icon name="search" size={16}/><input aria-label="Search datasets" placeholder="Search datasets" value={query} onChange={(event) => setQuery(event.target.value)}/></label><span className="demo-badge">Account data · PostgreSQL</span></div>
    {state === 'loading' && <div className="upload-loading" role="status">Loading your datasets…</div>}
    {state === 'error' && <div className="inline-alert" role="alert">{error ?? 'Could not load datasets.'} <button className="text-action" onClick={onRetry}>Retry</button></div>}
    {uploading && <div className="upload-loading" role="status">Uploading the original CSV…</div>}
    {uploadError && <div className="inline-alert" role="alert">{uploadError}</div>}
    {previewError && <div className="inline-alert" role="alert">{previewError}</div>}
    <section className="workspace-panel dataset-panel">
      <div className="panel-title"><div><h2>Your datasets</h2><p>Original files are stored by the shared backend and owned by your account.</p></div><span className="count-badge">{state === 'ready' ? visible.length : '—'}</span></div>
      {state === 'ready' && visible.length > 0 && <div className="table-scroll"><table className="data-table"><thead><tr><th>Dataset</th><th>Rows</th><th>Columns</th><th>Data types</th><th>Added</th><th>Actions</th></tr></thead><tbody>{visible.map((dataset) => <tr key={dataset.id}><td><strong className="dataset-name"><Icon name="database" size={16}/>{dataset.name}</strong><small className="parent-note">Original CSV · {(dataset.fileSize / 1024).toFixed(1)} KB</small></td><td>{dataset.rowCount.toLocaleString()}</td><td>{dataset.columnCount}</td><td>{dataset.columnTypes.filter((_, index) => isNumericColumn(dataset, dataset.headers[index])).length} numeric · {dataset.columnTypes.filter((_, index) => !isNumericColumn(dataset, dataset.headers[index])).length} other</td><td>{formatDate(dataset.createdAt)}</td><td><div className="table-actions"><button className="icon-action" title="Preview dataset" aria-label={`Preview ${dataset.name}`} disabled={workingId === dataset.id} onClick={() => void preview(dataset)}><Icon name="eye" size={16}/></button><button className="icon-action danger" title="Delete dataset" aria-label={`Delete ${dataset.name}`} disabled={workingId === dataset.id} onClick={() => onDelete(dataset)}><Icon name="trash" size={16}/></button></div></td></tr>)}</tbody></table></div>}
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

function VisualizationPage({ datasets, datasetState, datasetError, onRetry, onNavigate, onLoadDataset }: { datasets: Dataset[]; datasetState: 'loading' | 'ready' | 'error'; datasetError: string | null; onRetry: () => void; onNavigate: (page: Page) => void; onLoadDataset: (dataset: Dataset) => Promise<Dataset> }) {
  const [datasetId, setDatasetId] = useState('')
  const [chartType, setChartType] = useState<ChartType>('Bar chart')
  const [xFeature, setXFeature] = useState('')
  const [yFeature, setYFeature] = useState('')
  const [generated, setGenerated] = useState(false)
  const [loadedDataset, setLoadedDataset] = useState<Dataset | null>(null)
  const [loadingData, setLoadingData] = useState(false)
  const [error, setError] = useState('')
  const dataset = loadedDataset?.id === datasetId ? loadedDataset : datasets.find((item) => item.id === datasetId)
  const numeric = dataset?.headers.filter((header) => isNumericColumn(dataset, header)) ?? []
  const xOptions = dataset?.headers ?? []
  function chooseDataset(value: string) {
    setDatasetId(value)
    setLoadedDataset(null)
    setError('')
    setGenerated(false)
    const next = datasets.find((item) => item.id === value)
    setXFeature(next?.headers[0] ?? '')
    setYFeature(next?.headers.find((header) => isNumericColumn(next, header)) ?? next?.headers[1] ?? '')
  }
  async function generate() {
    if (!dataset) return
    setLoadingData(true)
    setError('')
    try {
      const loaded = dataset.rows ? dataset : await onLoadDataset(dataset)
      setLoadedDataset(loaded)
      setGenerated(true)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not download the original CSV.')
    } finally {
      setLoadingData(false)
    }
  }
  const numericRequired = ['Histogram', 'Box plot', 'Scatter plot', 'Line chart'].includes(chartType)
  const validConfiguration = Boolean(dataset && (chartType === 'Heatmap' ? numeric.length > 1 : xFeature && (!numericRequired || numeric.includes(xFeature))) && (!['Scatter plot', 'Line chart'].includes(chartType) || numeric.includes(yFeature)))
  return <>
    <Heading eyebrow="DATA EXPLORATION" title="Visualize" description="Download your original dataset securely to build a visualization." action={<span className="demo-badge">ACCOUNT DATA</span>} />
    <div className="visualization-layout"><section className="workspace-panel chart-controls"><div className="panel-title"><div><h2>Build a visualization</h2><p>Select a dataset and configure a chart.</p></div></div>
      {datasetState === 'loading' && <div className="upload-loading" role="status">Loading your datasets…</div>}
      {datasetState === 'error' && <div className="inline-alert" role="alert">{datasetError ?? 'Could not load datasets.'} <button className="text-action" onClick={onRetry}>Retry</button></div>}
      {datasetState === 'ready' && datasets.length > 0 ? <>
        <label className="form-field">Dataset<select value={datasetId} onChange={(event) => chooseDataset(event.target.value)}><option value="">Select a dataset</option>{datasets.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
        {dataset && <>
          <label className="form-field">Chart type<select value={chartType} onChange={(event) => { const nextType = event.target.value as ChartType; setChartType(nextType); if (['Histogram', 'Box plot', 'Scatter plot', 'Line chart'].includes(nextType) && !numeric.includes(xFeature)) setXFeature(numeric[0] ?? ''); setGenerated(false) }}>{visualizationTypes.map((type) => <option key={type}>{type}</option>)}</select></label>
          {chartType !== 'Heatmap' && <label className="form-field">{chartType === 'Pie chart' ? 'Category' : chartType === 'Histogram' || chartType === 'Box plot' ? 'Feature' : 'X-axis'}<select value={numericRequired && !numeric.includes(xFeature) ? numeric[0] ?? '' : xFeature} onChange={(event) => { setXFeature(event.target.value); setGenerated(false) }}>{(numericRequired ? numeric : xOptions).map((feature) => <option key={feature}>{feature}</option>)}</select></label>}
          {chartType === 'Bar chart' && <label className="form-field">Value (optional)<select value={yFeature} onChange={(event) => { setYFeature(event.target.value); setGenerated(false) }}><option value="">Count by category</option>{numeric.map((feature) => <option key={feature}>{feature}</option>)}</select></label>}
          {['Scatter plot', 'Line chart'].includes(chartType) && <label className="form-field">Y-axis<select value={yFeature} onChange={(event) => { setYFeature(event.target.value); setGenerated(false) }}>{numeric.map((feature) => <option key={feature}>{feature}</option>)}</select></label>}
          {chartType === 'Pie chart' && <label className="form-field">Value (optional)<select value={yFeature} onChange={(event) => { setYFeature(event.target.value); setGenerated(false) }}><option value="">Count by category</option>{numeric.map((feature) => <option key={feature}>{feature}</option>)}</select></label>}
          {chartType === 'Heatmap' && <p className="config-note">A correlation heatmap uses all {numeric.length} numerical columns.</p>}
          {error && <div className="inline-alert" role="alert">{error}</div>}
          <button className="primary-button full-button" disabled={!validConfiguration || loadingData} onClick={() => void generate()}>{loadingData ? 'Downloading original CSV…' : <><Icon name="chart" size={16}/> Generate visualization</>}</button>
        </>}
      </> : datasetState === 'ready' ? <EmptyState icon="database" title="No datasets available" text="Upload a dataset before creating a visualization." action={<button className="secondary-button" onClick={() => onNavigate('Datasets')}>Go to Datasets <Icon name="arrow" size={14}/></button>}/> : null}
    </section><section className="workspace-panel chart-workspace"><div className="panel-title"><div><h2>Visualization</h2><p>{generated && dataset ? `${dataset.name} · ${chartType}` : 'Your configured chart will appear here.'}</p></div>{generated && <span className="status-pill">Generated from original CSV</span>}</div>{generated && dataset?.rows ? <ChartPreview dataset={dataset as Dataset & { rows: string[][] }} type={chartType} x={xFeature} y={yFeature}/> : <div className="chart-empty"><span className="chart-empty-icon"><Icon name="chart" size={24}/></span><strong>Ready when you are</strong><p>Choose a dataset and chart configuration, then generate your visualization.</p></div>}</section></div>
  </>
}

function ChartPreview({ dataset, type, x, y }: { dataset: Dataset & { rows: string[][] }; type: ChartType; x: string; y: string }) {
  const xIndex = dataset.headers.indexOf(x)
  const yIndex = dataset.headers.indexOf(y)
  const grouped = useMemo(() => {
    if (type === 'Heatmap' || type === 'Histogram' || type === 'Box plot') return []
    if (type === 'Pie chart' || type === 'Bar chart') {
      const tally = new Map<string, number>()
      dataset.rows.forEach((row) => { const key = row[xIndex] || '(blank)'; const amount = y && isNumericColumn(dataset, y) ? Number(row[yIndex]) || 0 : 1; tally.set(key, (tally.get(key) ?? 0) + amount) })
      return Array.from(tally, ([label, value]) => ({ label, value })).slice(0, 12)
    }
    return dataset.rows.slice(0, 32).map((row, index) => ({ label: row[xIndex] || String(index + 1), value: Number(row[yIndex]) || 0 }))
  }, [dataset, type, x, y, xIndex, yIndex])
  const numerical = dataset.headers.filter((header) => isNumericColumn(dataset, header))
  const color = '#70a681'
  if (type === 'Heatmap') {
    const cells = numerical.flatMap((a, row) => numerical.map((b, column) => {
      const ai = dataset.headers.indexOf(a); const bi = dataset.headers.indexOf(b)
      const pairs = dataset.rows.map((entry) => [Number(entry[ai]), Number(entry[bi])]).filter(([left, right]) => Number.isFinite(left) && Number.isFinite(right))
      const meanLeft = pairs.reduce((sum, pair) => sum + pair[0], 0) / (pairs.length || 1)
      const meanRight = pairs.reduce((sum, pair) => sum + pair[1], 0) / (pairs.length || 1)
      const numerator = pairs.reduce((sum, pair) => sum + (pair[0] - meanLeft) * (pair[1] - meanRight), 0)
      const denomLeft = Math.sqrt(pairs.reduce((sum, pair) => sum + (pair[0] - meanLeft) ** 2, 0)); const denomRight = Math.sqrt(pairs.reduce((sum, pair) => sum + (pair[1] - meanRight) ** 2, 0))
      const correlation = row === column ? 1 : denomLeft && denomRight ? numerator / (denomLeft * denomRight) : 0
      return { a, b, row, column, correlation }
    }))
    return <div className="heatmap-wrap"><div className="heatmap-grid" style={{ gridTemplateColumns: `repeat(${numerical.length}, minmax(40px, 1fr))` }}>{cells.map((cell) => <div key={`${cell.row}-${cell.column}`} className="heatmap-cell" title={`${cell.a} / ${cell.b}: ${cell.correlation.toFixed(2)}`} style={{ backgroundColor: `rgba(76, 139, 91, ${Math.min(.9, .12 + Math.abs(cell.correlation) * .75)})` }}>{cell.correlation.toFixed(2)}</div>)}</div><div className="heatmap-labels">{numerical.map((feature) => <span key={feature}>{feature}</span>)}</div></div>
  }
  if (type === 'Box plot') {
    const values = dataset.rows.map((row) => Number(row[xIndex])).filter(Number.isFinite).sort((a, b) => a - b)
    const q = (fraction: number) => values[Math.floor((values.length - 1) * fraction)] ?? 0
    const min = values[0] ?? 0; const max = values[values.length - 1] ?? 0; const range = max - min || 1
    return <div className="boxplot-chart"><div className="boxplot-label">{x}</div><div className="boxplot-track"><span className="boxplot-whisker" style={{ left: '4%', width: '92%' }}/><span className="boxplot-box" style={{ left: `${8 + ((q(.25) - min) / range) * 84}%`, width: `${Math.max(5, ((q(.75) - q(.25)) / range) * 84)}%` }}/><i className="boxplot-median" style={{ left: `${8 + ((q(.5) - min) / range) * 84}%` }}/></div><div className="boxplot-range"><span>{min}</span><span>Median {q(.5)}</span><span>{max}</span></div></div>
  }
  if (type === 'Pie chart') {
    const total = grouped.reduce((sum, item) => sum + item.value, 0) || 1
    let offset = 0
    const circumference = 188
    return <div className="pie-chart-wrap"><svg viewBox="0 0 100 100" role="img" aria-label={`Pie chart of ${x}`}>{grouped.map((item, index) => { const dash = item.value / total * circumference; const currentOffset = offset; offset += dash; return <circle key={item.label} cx="50" cy="50" r="30" fill="none" stroke={`hsl(${138 + index * 28} 34% ${45 + (index % 3) * 8}%)`} strokeWidth="20" strokeDasharray={`${dash} ${circumference}`} strokeDashoffset={-currentOffset} transform="rotate(-90 50 50)"/> })}</svg><div className="chart-legend">{grouped.map((item, index) => <span key={item.label}><i style={{ background: `hsl(${138 + index * 28} 34% ${45 + (index % 3) * 8}%)` }}/>{item.label} <b>{item.value}</b></span>)}</div></div>
  }
  const max = Math.max(1, ...grouped.map((item) => item.value))
  if (type === 'Scatter plot') return <svg className="plot-svg" viewBox="0 0 600 260" role="img" aria-label={`Scatter plot of ${x} and ${y}`}><path d="M45 10v210h535" className="plot-axis"/>{grouped.map((point, index) => <circle key={index} cx={50 + (Number(dataset.rows[index]?.[xIndex]) - Math.min(...dataset.rows.map((row) => Number(row[xIndex]) || 0))) / (Math.max(1, ...dataset.rows.map((row) => Number(row[xIndex]) || 0)) - Math.min(...dataset.rows.map((row) => Number(row[xIndex]) || 0)) || 1) * 520} cy={210 - point.value / max * 190} r="4" fill={color} opacity=".8"/>)}</svg>
  if (type === 'Line chart') return <svg className="plot-svg" viewBox="0 0 600 260" role="img" aria-label={`Line chart of ${y}`}><path d="M45 10v210h535" className="plot-axis"/><polyline fill="none" stroke={color} strokeWidth="3" points={grouped.map((point, index) => `${50 + index * (520 / Math.max(1, grouped.length - 1))},${210 - point.value / max * 190}`).join(' ')}/></svg>
  const buckets = type === 'Histogram' ? (() => {
    const values = dataset.rows.map((row) => Number(row[xIndex])).filter(Number.isFinite)
    const lo = Math.min(...values); const hi = Math.max(...values); const step = (hi - lo || 1) / 8
    return Array.from({ length: 8 }, (_, index) => ({ label: `${(lo + index * step).toFixed(1)}`, value: values.filter((value) => value >= lo + index * step && (index === 7 ? value <= hi : value < lo + (index + 1) * step)).length }))
  })() : grouped
  const plotMax = Math.max(1, ...buckets.map((item) => item.value))
  return <div className="bar-chart" role="img" aria-label={`${type} for ${x}`}><div className="bar-columns">{buckets.map((item, index) => <div className="bar-column" key={`${item.label}-${index}`}><span className="bar-value">{item.value.toFixed(type === 'Histogram' ? 0 : 1)}</span><i style={{ height: `${Math.max(2, item.value / plotMax * 100)}%`, background: color }}/><small>{item.label}</small></div>)}</div></div>
}

function PipelinePage({ datasets, datasetState, datasetError, onRetry, onNavigate }: { datasets: Dataset[]; datasetState: 'loading' | 'ready' | 'error'; datasetError: string | null; onRetry: () => void; onNavigate: (page: Page) => void }) {
  const [datasetId, setDatasetId] = useState('')
  const [preprocessing, setPreprocessing] = useState(true)
  const [problem, setProblem] = useState<'Classification' | 'Regression'>('Classification')
  const [algorithms, setAlgorithms] = useState<string[]>([])
  const [impute, setImpute] = useState(true)
  const [removeDuplicates, setRemoveDuplicates] = useState(false)
  const availableDatasets = datasets
  const dataset = availableDatasets.find((item) => item.id === datasetId)
  const availableAlgorithms = problem === 'Classification' ? classificationAlgorithms : regressionAlgorithms
  const toggleAlgorithm = (algorithm: string) => setAlgorithms((current) => current.includes(algorithm) ? current.filter((value) => value !== algorithm) : [...current, algorithm])
  if (datasetState === 'loading') return <><Heading eyebrow="INITIAL TRAINING" title="Pipeline" description="Loading your account datasets."/><div className="upload-loading" role="status">Loading your datasets…</div></>
  if (datasetState === 'error') return <><Heading eyebrow="INITIAL TRAINING" title="Pipeline" description="Could not load the datasets required for initial training."/><div className="inline-alert" role="alert">{datasetError ?? 'Could not load datasets.'} <button className="text-action" onClick={onRetry}>Retry</button></div></>
  if (!availableDatasets.length) return <>
    <Heading eyebrow="INITIAL TRAINING" title="Pipeline" description="Configure an initial training workflow after uploading a dataset." />
    <section className="workspace-panel"><EmptyState icon="database" title="A dataset is required" text="Upload a dataset before configuring an initial training run." action={<button className="primary-button" onClick={() => onNavigate('Datasets')}>Go to Datasets <Icon name="arrow" size={14}/></button>}/></section>
  </>
  return <>
    <Heading eyebrow="INITIAL TRAINING" title="Pipeline" description="Configure an initial training workflow. Training is unavailable until a backend training service is implemented." action={<span className="demo-badge">TRAINING UNAVAILABLE</span>} />
    <div className="pipeline-flow"><section className="workspace-panel pipeline-step"><div className="step-heading"><span>01</span><div><h2>Select dataset</h2><p>Choose one of your uploaded CSV datasets.</p></div></div><label className="form-field">Training dataset<select value={datasetId} onChange={(event) => setDatasetId(event.target.value)}><option value="">Select a dataset</option>{availableDatasets.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label></section>
      <section className="workspace-panel pipeline-step"><div className="step-heading"><span>02</span><div><h2>Preprocessing</h2><p>Original data stays unchanged; preprocessing creates a separate dataset version.</p></div></div><div className="choice-row"><label className={`choice-card ${preprocessing ? 'selected' : ''}`}><input type="radio" checked={preprocessing} onChange={() => setPreprocessing(true)}/><span><strong>Yes, include preprocessing</strong><small>Fit transformations on training data only.</small></span></label><label className={`choice-card ${!preprocessing ? 'selected' : ''}`}><input type="radio" checked={!preprocessing} onChange={() => setPreprocessing(false)}/><span><strong>No, use the original dataset</strong><small>Only validation and safe preparation.</small></span></label></div>{preprocessing && <div className="preprocessing-options"><label><input type="checkbox" checked={impute} onChange={(event) => setImpute(event.target.checked)}/> Fill missing values</label><label><input type="checkbox" checked={removeDuplicates} onChange={(event) => setRemoveDuplicates(event.target.checked)}/> Remove duplicate rows</label></div>}</section>
      <section className="workspace-panel pipeline-step"><div className="step-heading"><span>03</span><div><h2>Problem type</h2><p>Select the task for this training run.</p></div></div><div className="choice-row"><label className={`choice-card ${problem === 'Classification' ? 'selected' : ''}`}><input type="radio" checked={problem === 'Classification'} onChange={() => { setProblem('Classification'); setAlgorithms([]) }}/><span><strong>Classification</strong><small>Predict a category or class.</small></span></label><label className={`choice-card ${problem === 'Regression' ? 'selected' : ''}`}><input type="radio" checked={problem === 'Regression'} onChange={() => { setProblem('Regression'); setAlgorithms([]) }}/><span><strong>Regression</strong><small>Predict a numerical value.</small></span></label></div></section>
      <section className="workspace-panel pipeline-step"><div className="step-heading"><span>04</span><div><h2>Select algorithms</h2><p>Choose one or more {problem.toLowerCase()} candidates.</p></div></div><div className="algorithm-grid">{availableAlgorithms.map((algorithm) => <label className={`algorithm-option ${algorithms.includes(algorithm) ? 'selected' : ''}`} key={algorithm}><input type="checkbox" checked={algorithms.includes(algorithm)} onChange={() => toggleAlgorithm(algorithm)}/><span><Icon name={algorithms.includes(algorithm) ? 'check' : 'beaker'} size={16}/>{algorithm}</span></label>)}</div></section>
       <section className="workspace-panel pipeline-step start-step"><div className="step-heading"><span>05</span><div><h2>Review configuration</h2><p>{dataset ? `${dataset.name} · ${preprocessing ? 'Preprocessing enabled' : 'Original data'} · ${algorithms.length} algorithms selected` : 'Select a dataset and algorithms to review.'}</p></div></div><button className="primary-button" disabled><Icon name="workflow" size={16}/> Training unavailable</button><p className="config-note">Configuration is not submitted. The shared backend does not yet provide a training API, so no jobs, experiments, metrics, or models can be created.</p></section>
    </div>
  </>
}

function ModelsPage() {
  return <>
    <Heading eyebrow="SAVED MODEL COLLECTION" title="Models" description="Only candidates explicitly saved after real training appear here." action={<span className="count-badge">Unavailable</span>} />
    <section className="workspace-panel"><EmptyState icon="beaker" title="Model data unavailable" text="The backend does not yet provide saved-model APIs. No model records have been queried."/></section>
  </>
}

function MonitoringPage() {
  return <>
    <Heading eyebrow="OPERATIONAL CONTROL CENTER" title="System Monitoring" description="Monitoring information appears here when shared backend services are available." action={<span className="demo-badge">BACKEND UNAVAILABLE</span>} />
    <div className="metric-grid"><Metric label="ACTIVE JOBS" value="—"/><Metric label="COMPLETED JOBS" value="—"/><Metric label="FAILED JOBS" value="—"/><Metric label="DRIFT ALERTS" value="—"/></div>
    <p className="muted-note">Job and monitoring services are not implemented; no server counts are available.</p>
    <section className="workspace-panel monitoring-panel"><div className="panel-title"><div><h2>Training jobs</h2><p>Initial training and retraining execution history.</p></div></div><EmptyState icon="activity" title="Job data unavailable" text="The backend does not yet provide a job-list API. No job query has been made."/></section>
    <section className="workspace-panel monitoring-panel"><div className="panel-title"><div><h2>Model performance</h2><p>Performance information for saved models.</p></div></div><EmptyState icon="chart" title="Performance data unavailable" text="Model and monitoring APIs are not implemented; no performance records have been queried."/></section>
    <section className="workspace-panel monitoring-panel"><div className="panel-title"><div><h2>Drift alerts</h2><p>Data drift information from operational monitoring.</p></div></div><EmptyState icon="activity" title="Drift monitoring unavailable" text="The backend does not yet provide drift detection or alert APIs."/></section>
    <section className="workspace-panel monitoring-panel"><div className="panel-title"><div><h2>Notifications</h2><p>Training and system notifications.</p></div></div><EmptyState icon="bell" title="Notifications unavailable" text="The backend does not yet provide a notification API; notification records have not been queried."/></section>
    <section className="workspace-panel monitoring-panel"><div className="panel-title"><div><h2>Activity history</h2><p>Recent operational events.</p></div></div><EmptyState icon="clock" title="Activity history unavailable" text="The backend does not yet provide an activity API."/></section>
  </>
}

type AuthUser = ApiUser

function AuthDialog({ onAuthenticate }: { onAuthenticate: (mode: 'signin' | 'signup', username: string, email: string, password: string) => Promise<void> }) {
  const [mode, setMode] = useState<'signin' | 'signup'>('signin')
  const [username, setUsername] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  async function submit(event: React.FormEvent) {
    event.preventDefault()
    setError('')
    if (!email.trim() || !password || (mode === 'signup' && (!username.trim() || !confirmPassword))) { setError('Please complete all required fields.'); return }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) { setError('Enter a valid email address.'); return }
    if (mode === 'signup' && password !== confirmPassword) { setError('Passwords do not match.'); return }
    setLoading(true)
    try {
      await onAuthenticate(mode, username.trim(), email.trim(), password)
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Authentication failed. Please try again.')
    } finally {
      setLoading(false)
    }
  }
  return <div className="auth-backdrop"><section className="auth-card" role="dialog" aria-modal="true" aria-labelledby="auth-title"><div className="auth-brand"><span className="brand-mark"><span/><span/><span/><span/></span><span className="brand-name">autonomous<span className="brand-light">ml</span></span></div><div className="eyebrow">YOUR ML WORKSPACE</div><h1 id="auth-title">{mode === 'signin' ? 'Welcome back' : 'Create your account'}<span className="heading-period">.</span></h1><p className="auth-subtitle">{mode === 'signin' ? 'Sign in to continue to your workspace.' : 'Get started with your Autonomous ML workspace.'}</p><form onSubmit={submit} noValidate>
    {mode === 'signup' && <label className="form-field">Username<input autoComplete="username" value={username} onChange={(event) => setUsername(event.target.value)} placeholder="Your name"/></label>}
    <label className="form-field">Email address<input type="email" autoComplete="email" value={email} onChange={(event) => setEmail(event.target.value)} placeholder="you@example.com"/></label>
    <label className="form-field">Password<input type="password" autoComplete={mode === 'signin' ? 'current-password' : 'new-password'} value={password} onChange={(event) => setPassword(event.target.value)} placeholder="Enter your password"/></label>
    {mode === 'signup' ? <label className="form-field">Confirm password<input type="password" autoComplete="new-password" value={confirmPassword} onChange={(event) => setConfirmPassword(event.target.value)} placeholder="Re-enter your password"/></label> : <button type="button" className="auth-forgot" onClick={() => setError('Password recovery is not available yet.')}>Forgot password?</button>}
    {error && <div className="inline-alert" role="alert">{error}</div>}<button className="primary-button auth-submit" disabled={loading}>{loading ? 'Please wait…' : mode === 'signin' ? 'Sign in' : 'Create account'} <Icon name="arrow" size={16}/></button>
    </form><div className="auth-switch">{mode === 'signin' ? <>New to Autonomous ML? <button onClick={() => { setMode('signup'); setError('') }}>Create account</button></> : <>Already have an account? <button onClick={() => { setMode('signin'); setError('') }}>Sign in</button></>}</div><p className="auth-demo-note">Your account uses shared backend authentication. Access tokens remain in memory for this session; sign in again after reloading.</p></section></div>
}

function App() {
  const [page, setPage] = useState<Page>('Home')
  const [mobileNav, setMobileNav] = useState(false)
  const [datasets, setDatasets] = useState<Dataset[]>([])
  const [datasetsState, setDatasetsState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [datasetsError, setDatasetsError] = useState<string | null>(null)
  const [reloadDatasets, setReloadDatasets] = useState(0)
  const [previewDataset, setPreviewDataset] = useState<Dataset | null>(null)
  const [deleteDataset, setDeleteDataset] = useState<Dataset | null>(null)
  const [toast, setToast] = useState('')
  const [user, setUser] = useState<AuthUser | null>(null)
  const [token, setToken] = useState<string | null>(null)
  const [profileOpen, setProfileOpen] = useState(false)
  const pageTitle = page === 'Home' ? 'Workspace' : page

  function navigate(next: Page) { setPage(next); setMobileNav(false); window.scrollTo({ top: 0, behavior: 'smooth' }) }
  function notify(message: string) { setToast(message); window.setTimeout(() => setToast(''), 2800) }

  useEffect(() => {
    if (!token) return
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
  }, [token, reloadDatasets])

  async function authenticate(mode: 'signin' | 'signup', username: string, email: string, password: string) {
    if (mode === 'signup') await registerUser(username, email, password)
    const session = await loginUser(email, password)
    const currentUser = await getCurrentUser(session.access_token)
    setDatasets([])
    setDatasetsError(null)
    setDatasetsState('loading')
    setToken(session.access_token)
    setUser(currentUser)
    setPage('Home')
  }

  function expireSessionOnUnauthorized(reason: unknown) {
    if (reason instanceof ApiError && reason.status === 401) {
      signOut()
      notify('Your session expired. Please sign in again.')
    }
  }

  function signOut() {
    setToken(null)
    setUser(null)
    setDatasets([])
    setDatasetsError(null)
    setDatasetsState('loading')
    setPreviewDataset(null)
    setDeleteDataset(null)
    setProfileOpen(false)
    setPage('Home')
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

  if (!user || !token) return <AuthDialog onAuthenticate={authenticate}/>
  return <div className="app-shell">
    {mobileNav && <button className="mobile-scrim" aria-label="Close navigation" onClick={() => setMobileNav(false)}/>}
    <aside className={`sidebar ${mobileNav ? 'sidebar-open' : ''}`}>
      <button className="brand brand-button" onClick={() => navigate('Home')}><span className="brand-mark"><span/><span/><span/><span/></span><span className="brand-name">autonomous<span className="brand-light">ml</span></span><span className="brand-version">ENGINEER</span></button>
      <div className="workspace-switcher"><span className="workspace-avatar">{user.username.charAt(0).toUpperCase()}</span><span className="workspace-copy"><strong>{user.username}'s workspace</strong><small>Shared account</small></span></div>
      <div className="nav-label">WORKSPACE</div><nav className="primary-nav" aria-label="Main navigation">{navigation.map((item) => <button key={item.label} className={`nav-item ${page === item.label ? 'nav-active' : ''}`} aria-current={page === item.label ? 'page' : undefined} onClick={() => navigate(item.label)}><Icon name={item.icon} size={17}/><span>{item.label}</span></button>)}</nav>
      <div className="sidebar-bottom"><div className="help-card"><div className="help-orbit"><Icon name="spark" size={16}/></div><strong>Your ML workspace<br/>starts with data.</strong><span>Bring in a dataset to explore it.</span><button onClick={() => navigate('Datasets')}>Explore datasets <Icon name="arrow" size={14}/></button></div><div className="profile-container"><button className="profile-row profile-trigger" aria-expanded={profileOpen} onClick={() => setProfileOpen((open) => !open)}><div className="profile-avatar">{user.username.charAt(0).toUpperCase()}</div><div className="profile-info"><strong>{user.username}</strong><span>{user.email}</span></div><Icon name="chevron" size={15}/></button>{profileOpen && <div className="profile-menu"><strong>{user.username}</strong><span>{user.email}</span><button onClick={() => setProfileOpen(false)}>Account <small>Profile settings coming soon</small></button><button className="signout-button" onClick={signOut}>Sign out</button></div>}</div></div>
    </aside>
    <main className="main-area"><header className="topbar"><button className="mobile-menu" aria-label="Open navigation" onClick={() => setMobileNav(true)}><Icon name="menu"/></button><div className="breadcrumbs"><button onClick={() => navigate('Home')}>Workspace</button><Icon name="chevron" size={13}/><strong>{pageTitle}</strong></div><div className="topbar-actions"><button className="icon-button notification-button" aria-label="Notifications" onClick={() => navigate('System Monitoring')}><Icon name="bell" size={18}/></button><span className="topbar-divider"/><span className="topbar-date">{user.username}</span><span className="topbar-user-avatar">{user.username.charAt(0).toUpperCase()}</span></div></header>
      <div className="content">
        {page === 'Home' && <HomePage datasets={datasets} datasetState={datasetsState} datasetError={datasetsError} onRetry={() => setReloadDatasets((current) => current + 1)} onNavigate={navigate} username={user.username}/>}
        {page === 'Datasets' && <DatasetPage datasets={datasets} state={datasetsState} error={datasetsError} onRetry={() => setReloadDatasets((current) => current + 1)} onUpload={uploadDataset} onDelete={setDeleteDataset} onPreview={previewDatasetFile}/>}
        {page === 'Visualize' && <VisualizationPage datasets={datasets} datasetState={datasetsState} datasetError={datasetsError} onRetry={() => setReloadDatasets((current) => current + 1)} onNavigate={navigate} onLoadDataset={loadDatasetRows}/>}
        {page === 'Pipeline' && <PipelinePage datasets={datasets} datasetState={datasetsState} datasetError={datasetsError} onRetry={() => setReloadDatasets((current) => current + 1)} onNavigate={navigate}/>}
        {page === 'Models' && <ModelsPage/>}
        {page === 'System Monitoring' && <MonitoringPage/>}
        <footer className="footer"><span><span className="footer-mark">✳</span> Built for the work behind the model.</span><span>AUTONOMOUS ML ENGINEER <i>·</i> 2026</span></footer>
      </div>
    </main>
    {previewDataset && <PreviewDialog dataset={previewDataset} onClose={() => setPreviewDataset(null)}/>}
    {deleteDataset && <DeleteDialog dataset={deleteDataset} onCancel={() => setDeleteDataset(null)} onConfirm={() => void confirmDatasetDelete()}/>}
    {toast && <div className="toast-message" role="status">{toast}</div>}
  </div>
}

export default App
