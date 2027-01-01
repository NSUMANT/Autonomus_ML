import { useEffect, useRef, useState } from 'react'
import {
  ApiError,
  generateVisualization,
  getPreprocessedVersions,
  getVisualizationColumns,
  type PreprocessedDatasetRecord,
  type VisualizationChartType,
  type VisualizationColumnsResponse,
  type VisualizationResult,
} from './api'
import { ChartRenderer } from './ChartRenderer'
import {
  aggregationOptions,
  barSortOptions,
  buildVisualizationRequest,
  categoricalColumns,
  chartTypeOptions,
  defaultConfig,
  formatNumber,
  chartPalettes,
  defaultAppearance,
  lineSortOptions,
  numericColumns,
  numericOrDateColumns,
  suggestedCategoryColor,
  validateConfig,
  type ChartConfig,
  type ChartAppearance,
} from './visualization'

type DatasetOption = {
  id: string
  name: string
  rowCount: number
  columnCount: number
  fileSize?: number
}

type VisualizationPageProps = {
  datasets: DatasetOption[]
  datasetState: 'loading' | 'ready' | 'error'
  datasetError: string | null
  token: string
  onRetry: () => void
  onGoToDatasets: () => void
  onSessionExpired: (reason: unknown) => void
}

const semanticLabels: Record<string, string> = {
  numerical: 'Number',
  categorical: 'Category',
  boolean: 'Boolean',
  datetime: 'Date/time',
  other: 'Other',
}

const STORAGE_DATASET_KEY = 'autonomousml.visualize.dataset'
const storageVersionKey = (datasetId: string) => `autonomousml.visualize.version.${datasetId}`

function readStoredDataset() {
  try { return window.sessionStorage.getItem(STORAGE_DATASET_KEY) ?? '' } catch { return '' }
}

function readStoredVersion(datasetId: string) {
  if (!datasetId) return ''
  try { return window.sessionStorage.getItem(storageVersionKey(datasetId)) ?? '' } catch { return '' }
}

function SelectField({
  label,
  value,
  options,
  onChange,
  disabled,
}: {
  label: string
  value: string
  options: { value: string; label: string }[]
  onChange: (value: string) => void
  disabled?: boolean
}) {
  return (
    <label className="form-field">
      {label}
      <select value={value} onChange={(event) => onChange(event.target.value)} disabled={disabled}>
        {options.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </label>
  )
}

function columnOptions(columns: { name: string }[], emptyLabel: string) {
  return [{ value: '', label: emptyLabel }, ...columns.map((column) => ({ value: column.name, label: column.name }))]
}

function fieldErrorMessage(reason: unknown, fallback: string) {
  return reason instanceof Error ? reason.message : fallback
}

function saveBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  window.setTimeout(() => URL.revokeObjectURL(url), 0)
}

function buildExportSvg(svg: SVGSVGElement, title: string, subtitle: string, appearance: ChartAppearance, legendItems: { label: string; color: string }[]) {
  const clone = svg.cloneNode(true) as SVGSVGElement
  const namespace = 'http://www.w3.org/2000/svg'
  const viewBox = svg.viewBox.baseVal
  const width = viewBox.width || svg.getBoundingClientRect().width || 900
  const height = viewBox.height || svg.getBoundingClientRect().height || 390
  clone.setAttribute('xmlns', namespace)
  clone.setAttribute('width', String(width))
  const exportHeight = height + 64 + (legendItems.length ? 28 : 0)
  clone.setAttribute('height', String(exportHeight))
  clone.setAttribute('viewBox', `0 0 ${width} ${exportHeight}`)
  clone.style.fontFamily = 'Arial, sans-serif'
  const background = document.createElementNS(namespace, 'rect')
  background.setAttribute('width', String(width))
  background.setAttribute('height', String(exportHeight))
  background.setAttribute('fill', appearance.backgroundColor)
  clone.appendChild(background)
  const content = document.createElementNS(namespace, 'g')
  content.setAttribute('transform', 'translate(0 64)')
  while (clone.firstChild) content.appendChild(clone.firstChild)
  const heading = document.createElementNS(namespace, 'text')
  heading.setAttribute('x', '18')
  heading.setAttribute('y', String(appearance.titleSize + 4))
  heading.setAttribute('fill', '#26332a')
  heading.setAttribute('font-size', String(appearance.titleSize))
  heading.setAttribute('font-family', 'Georgia, serif')
  heading.textContent = title
  clone.appendChild(heading)
  if (subtitle) {
    const subheading = document.createElementNS(namespace, 'text')
    subheading.setAttribute('x', '18')
    subheading.setAttribute('y', '47')
    subheading.setAttribute('fill', '#758078')
    subheading.setAttribute('font-size', '11')
    subheading.setAttribute('font-family', 'Arial, sans-serif')
    subheading.textContent = subtitle
    clone.appendChild(subheading)
  }
  if (legendItems.length) {
    const legend = document.createElementNS(namespace, 'g')
    legend.setAttribute('transform', `translate(18 ${height + 82})`)
    let x = 0
    for (const item of legendItems) {
      const dot = document.createElementNS(namespace, 'circle')
      dot.setAttribute('cx', String(x + 4))
      dot.setAttribute('cy', '-3')
      dot.setAttribute('r', '4')
      dot.setAttribute('fill', item.color)
      legend.appendChild(dot)
      const label = document.createElementNS(namespace, 'text')
      label.setAttribute('x', String(x + 12))
      label.setAttribute('y', '0')
      label.setAttribute('fill', '#657168')
      label.setAttribute('font-size', '9')
      label.textContent = item.label
      legend.appendChild(label)
      x += Math.min(160, item.label.length * 6 + 30)
      if (x > width - 100) break
    }
    clone.appendChild(legend)
  }
  clone.appendChild(content)
  return { element: clone, width, height: height + 64 }
}

function buildHeatmapSvg(result: VisualizationResult, backgroundColor: string) {
  const namespace = 'http://www.w3.org/2000/svg'
  const columns = result.data.columns ?? []
  const matrix = result.data.matrix ?? []
  const cell = 64
  const left = 132
  const top = 72
  const width = left + Math.max(columns.length, 1) * cell + 20
  const height = top + Math.max(matrix.length, 1) * 48 + 24
  const svg = document.createElementNS(namespace, 'svg')
  svg.setAttribute('xmlns', namespace)
  svg.setAttribute('width', String(width))
  svg.setAttribute('height', String(height))
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`)
  svg.style.fontFamily = 'monospace, sans-serif'
  const rect = (x: number, y: number, w: number, h: number, fill: string, radius = 4) => {
    const item = document.createElementNS(namespace, 'rect')
    item.setAttribute('x', String(x)); item.setAttribute('y', String(y)); item.setAttribute('width', String(w)); item.setAttribute('height', String(h)); item.setAttribute('rx', String(radius)); item.setAttribute('fill', fill)
    svg.appendChild(item)
  }
  const text = (x: number, y: number, value: string, fill: string, anchor: 'start' | 'middle' | 'end' = 'middle') => {
    const item = document.createElementNS(namespace, 'text')
    item.setAttribute('x', String(x)); item.setAttribute('y', String(y)); item.setAttribute('text-anchor', anchor); item.setAttribute('fill', fill); item.setAttribute('font-size', '10')
    item.textContent = value
    svg.appendChild(item)
  }
  rect(0, 0, width, height, backgroundColor, 0)
  text(left / 2, 24, 'Feature', '#737d75')
  columns.forEach((column, index) => text(left + index * cell + cell / 2, 24, column.length > 13 ? `${column.slice(0, 12)}…` : column, '#737d75'))
  matrix.forEach((row, rowIndex) => {
    text(left - 10, top + rowIndex * 48 + 25, columns[rowIndex] ?? '', '#606d64', 'end')
    row.forEach((value, columnIndex) => {
      let fill = '#f3f5f2'
      let labelColor = '#879188'
      if (typeof value === 'number' && Number.isFinite(value)) {
        const strength = Math.min(1, Math.abs(value))
        const rgb = value >= 0 ? '63,117,76' : '169,75,67'
        fill = `rgba(${rgb},${value >= 0 ? 0.12 + strength * 0.78 : 0.10 + strength * 0.68})`
        labelColor = strength > 0.55 ? '#ffffff' : value >= 0 ? '#2f4d38' : '#6f3630'
      }
      rect(left + columnIndex * cell, top + rowIndex * 48, cell - 3, 42, fill)
      text(left + columnIndex * cell + (cell - 3) / 2, top + rowIndex * 48 + 25, value === null ? '—' : Number(value).toFixed(2), labelColor)
    })
  })
  return svg
}

export function VisualizationPage({
  datasets,
  datasetState,
  datasetError,
  token,
  onRetry,
  onGoToDatasets,
  onSessionExpired,
}: VisualizationPageProps) {
  const [datasetId, setDatasetId] = useState(() => readStoredDataset())
  const [versionId, setVersionId] = useState(() => readStoredVersion(readStoredDataset()))
  const [versions, setVersions] = useState<PreprocessedDatasetRecord[]>([])
  const [versionsLoading, setVersionsLoading] = useState(false)
  const [versionsError, setVersionsError] = useState('')
  const [versionNotice, setVersionNotice] = useState('')
  const [chartType, setChartType] = useState<VisualizationChartType>('bar')
  const [config, setConfig] = useState<ChartConfig>(() => defaultConfig('bar', null))
  const [columnsInfo, setColumnsInfo] = useState<VisualizationColumnsResponse | null>(null)
  const [columnsLoading, setColumnsLoading] = useState(false)
  const [columnsError, setColumnsError] = useState('')
  const [result, setResult] = useState<VisualizationResult | null>(null)
  const [appearance, setAppearance] = useState<ChartAppearance>(() => ({ ...defaultAppearance }))
  const [chartLoading, setChartLoading] = useState(false)
  const [chartError, setChartError] = useState('')
  const [exportError, setExportError] = useState('')
  const chartExportRef = useRef<HTMLDivElement>(null)
  const [autoUpdate, setAutoUpdate] = useState(false)
  const requestIdRef = useRef(0)
  const lastRunKeyRef = useRef('')
  const chartTypeRef = useRef(chartType)
  const versionIdRef = useRef(versionId)
  const onSessionExpiredRef = useRef(onSessionExpired)

  useEffect(() => {
    chartTypeRef.current = chartType
  }, [chartType])

  useEffect(() => {
    versionIdRef.current = versionId
  }, [versionId])

  useEffect(() => {
    onSessionExpiredRef.current = onSessionExpired
  }, [onSessionExpired])

  const dataset = datasets.find((item) => item.id === datasetId)
  const selectedVersion = versions.find((item) => item.id === versionId) ?? null
  const numeric = numericColumns(columnsInfo?.columns ?? [])
  const categories = categoricalColumns(columnsInfo?.columns ?? [])
  const numericOrDate = numericOrDateColumns(columnsInfo?.columns ?? [])
  const validation = validateConfig(chartType, config, columnsInfo)
  const requestKey = `${datasetId}|${versionId}|${chartType}|${JSON.stringify(config)}`
  const chartLabel = chartTypeOptions.find((option) => option.value === chartType)?.label ?? 'Chart'
  const typeCounts = (columnsInfo?.columns ?? []).reduce<Record<string, number>>((counts, column) => {
    counts[column.semantic_type] = (counts[column.semantic_type] ?? 0) + 1
    return counts
  }, {})
  const displayRows = columnsInfo?.row_count ?? selectedVersion?.row_count ?? dataset?.rowCount ?? 0
  const displayColumns = columnsInfo?.column_count ?? selectedVersion?.column_count ?? dataset?.columnCount ?? 0
  const displayFileSize = selectedVersion?.file_size ?? dataset?.fileSize
  const versionLabel = selectedVersion
    ? `v${selectedVersion.version_number ?? '—'}${selectedVersion.is_active ? ' · active' : ''}`
    : versionId
      ? 'Version unavailable'
      : 'Original CSV'
  const colorCategories = chartType === 'bar' && result?.data.series?.length
    ? result.data.series.map((series) => series.name)
    : chartType === 'bar' || chartType === 'pie'
      ? result?.data.labels ?? []
    : chartType === 'line'
      ? ((result?.data.groups ?? []).filter((group): group is string => typeof group === 'string').length
        ? (result?.data.groups ?? []).filter((group): group is string => typeof group === 'string')
        : result?.data.y_label ? [result.data.y_label] : [])
      : chartType === 'scatter'
      ? (result?.data.groups ?? []).filter((group): group is string => typeof group === 'string')
      : chartType === 'histogram'
        ? (result?.data.bins ?? []).map((bin) => bin.label)
        : []

  useEffect(() => {
    // A stored dataset selection is only valid while that dataset still exists.
    if (datasetState !== 'ready') return
    if (datasetId && !datasets.some((item) => item.id === datasetId)) {
      setDatasetId('')
      setVersionId('')
      setVersionNotice('The previously selected dataset is no longer available. Choose another dataset.')
      try { window.sessionStorage.removeItem(STORAGE_DATASET_KEY) } catch { /* storage may be disabled */ }
    }
  }, [datasets, datasetState, datasetId])

  useEffect(() => {
    if (!datasetId) {
      setVersions([])
      setVersionsError('')
      setVersionsLoading(false)
      return
    }
    const controller = new AbortController()
    setVersionsLoading(true)
    setVersionsError('')
    getPreprocessedVersions(token, datasetId)
      .then((response) => {
        if (controller.signal.aborted) return
        const items = response.items ?? []
        setVersions(items)
        setVersionsLoading(false)
        const current = versionIdRef.current
        if (current && !items.some((item) => item.id === current)) {
          setVersionNotice('The selected saved version is no longer available. Switched back to the original dataset.')
          chooseVersion('')
        }
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return
        if (reason instanceof ApiError && reason.status === 401) {
          onSessionExpiredRef.current(reason)
          return
        }
        setVersions([])
        setVersionsError(fieldErrorMessage(reason, 'Could not load saved dataset versions.'))
        setVersionsLoading(false)
      })
    return () => controller.abort()
    // chooseVersion only resets local state and storage for the current dataset.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [datasetId, token])

  useEffect(() => {
    // Switching datasets, versions, or accounts invalidates any chart request.
    requestIdRef.current += 1
    setChartLoading(false)
    if (!datasetId) {
      setColumnsInfo(null)
      setColumnsError('')
      setColumnsLoading(false)
      setResult(null)
      return
    }
    const controller = new AbortController()
    setColumnsLoading(true)
    setColumnsError('')
    setColumnsInfo(null)
    setResult(null)
    setChartError('')
    setAutoUpdate(false)
    getVisualizationColumns(token, datasetId, versionId || null, controller.signal)
      .then((info) => {
        if (controller.signal.aborted) return
        setColumnsInfo(info)
        setConfig(defaultConfig(chartTypeRef.current, info))
        setColumnsLoading(false)
      })
      .catch((reason: unknown) => {
        if (controller.signal.aborted) return
        if (reason instanceof ApiError && reason.status === 401) {
          onSessionExpiredRef.current(reason)
          return
        }
        setColumnsError(fieldErrorMessage(reason, 'Could not load dataset columns.'))
        setColumnsLoading(false)
      })
    return () => controller.abort()
  }, [datasetId, versionId, token])

  useEffect(() => {
    // Invalidate in-flight responses when the requested configuration changes.
    requestIdRef.current += 1
    setChartLoading(false)
    setChartError('')
    setResult(null)
  }, [requestKey])

  useEffect(() => {
    if (!autoUpdate || !columnsInfo || !datasetId || validation || requestKey === lastRunKeyRef.current) return
    const timer = window.setTimeout(() => {
      void runVisualization()
    }, 350)
    return () => window.clearTimeout(timer)
    // runVisualization intentionally uses the current render's configuration.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [autoUpdate, columnsInfo, datasetId, validation, requestKey])

  async function runVisualization() {
    if (!datasetId || !columnsInfo) return
    const currentValidation = validateConfig(chartType, config, columnsInfo)
    if (currentValidation) {
      setChartError(currentValidation)
      return
    }
    const requestId = ++requestIdRef.current
    setChartLoading(true)
    setChartError('')
    try {
      const response = await generateVisualization(token, buildVisualizationRequest(datasetId, chartType, config, versionId || null))
      if (requestId !== requestIdRef.current) return
      setResult(response)
      lastRunKeyRef.current = requestKey
      setAutoUpdate(true)
    } catch (reason) {
      if (requestId !== requestIdRef.current) return
      if (reason instanceof ApiError && reason.status === 401) {
        onSessionExpired(reason)
        return
      }
      setChartError(fieldErrorMessage(reason, 'Could not generate this visualization.'))
    } finally {
      if (requestId === requestIdRef.current) setChartLoading(false)
    }
  }

  function clearChartState() {
    setAutoUpdate(false)
    setChartLoading(false)
    setChartError('')
    setResult(null)
    lastRunKeyRef.current = ''
  }

  function chooseDataset(value: string) {
    setDatasetId(value)
    setVersionId('')
    setVersionNotice('')
    clearChartState()
    try {
      if (value) window.sessionStorage.setItem(STORAGE_DATASET_KEY, value)
      else window.sessionStorage.removeItem(STORAGE_DATASET_KEY)
      if (value) window.sessionStorage.removeItem(storageVersionKey(value))
    } catch { /* storage may be disabled */ }
  }

  function chooseVersion(value: string) {
    setVersionId(value)
    setVersionNotice('')
    clearChartState()
    try {
      if (!datasetId) return
      if (value) window.sessionStorage.setItem(storageVersionKey(datasetId), value)
      else window.sessionStorage.removeItem(storageVersionKey(datasetId))
    } catch { /* storage may be disabled */ }
  }

  function chooseChartType(value: VisualizationChartType) {
    setChartType(value)
    setConfig(defaultConfig(value, columnsInfo))
    setChartError('')
  }

  function updateConfig(patch: Partial<ChartConfig>) {
    setConfig((current) => ({ ...current, ...patch }))
  }

  function updateAppearance(patch: Partial<ChartAppearance>) {
    setAppearance((current) => ({ ...current, ...patch }))
  }

  async function exportChart(format: 'svg' | 'png') {
    let svg = chartExportRef.current?.querySelector('svg') ?? null
    if (!svg && result?.chart_type === 'heatmap') svg = buildHeatmapSvg(result, appearance.backgroundColor)
    if (!svg || !result) {
      setExportError('This chart type does not expose an SVG preview for export.')
      return
    }
    setExportError('')
    const title = appearance.title.trim() || result.title
    const exportCategories = result.data.series?.length
      ? result.data.series.map((series) => series.name)
      : (result.data.labels ?? []).filter((label) => !appearance.categoryFilter || label.toLocaleLowerCase().includes(appearance.categoryFilter.toLocaleLowerCase()))
    const legendItems = result.chart_type === 'bar' && appearance.showLegend && (Boolean(result.data.series?.length) || appearance.colorMode !== 'single')
      ? exportCategories.slice(0, appearance.categoryLimit).map((label, index) => ({
        label,
        color: appearance.categoryColors[label] ?? suggestedCategoryColor(label, index, appearance.palette),
      }))
      : []
    const { element, width, height } = buildExportSvg(svg, title, appearance.subtitle.trim(), appearance, legendItems)
    const serialized = new XMLSerializer().serializeToString(element)
    if (format === 'svg') {
      saveBlob(new Blob([serialized], { type: 'image/svg+xml;charset=utf-8' }), 'autonomous-ml-visualization.svg')
      return
    }
    const url = URL.createObjectURL(new Blob([serialized], { type: 'image/svg+xml;charset=utf-8' }))
    try {
      const image = new Image()
      image.src = url
      await new Promise<void>((resolve, reject) => {
        image.onload = () => resolve()
        image.onerror = () => reject(new Error('Could not render the chart for PNG export.'))
      })
      const scale = 2
      const canvas = document.createElement('canvas')
      canvas.width = width * scale
      canvas.height = height * scale
      const context = canvas.getContext('2d')
      if (!context) throw new Error('PNG export is unavailable in this browser.')
      context.scale(scale, scale)
      context.fillStyle = appearance.backgroundColor
      context.fillRect(0, 0, width, height)
      context.drawImage(image, 0, 0, width, height)
      const blob = await new Promise<Blob>((resolve, reject) => canvas.toBlob((value) => value ? resolve(value) : reject(new Error('Could not create PNG export.')), 'image/png'))
      saveBlob(blob, 'autonomous-ml-visualization.png')
    } catch (reason) {
      setExportError(fieldErrorMessage(reason, 'Could not export this chart.'))
    } finally {
      URL.revokeObjectURL(url)
    }
  }

  function resetConfiguration() {
    requestIdRef.current += 1
    setConfig(defaultConfig(chartType, columnsInfo))
    setChartLoading(false)
    setResult(null)
    setChartError('')
    setAutoUpdate(false)
    lastRunKeyRef.current = ''
  }

  function toggleHeatmapColumn(name: string) {
    setConfig((current) => {
      const selected = current.heatmapColumns.includes(name)
        ? current.heatmapColumns.filter((column) => column !== name)
        : [...current.heatmapColumns, name]
      return { ...current, heatmapColumns: selected }
    })
  }

  const chartDescription = chartTypeOptions.find((option) => option.value === chartType)?.description ?? ''

  return (
    <>
      <div className="page-heading">
        <div>
          <div className="eyebrow">03 — DATA EXPLORATION</div>
          <h1>Explore data<span className="heading-period">.</span></h1>
          <p className="page-subtitle">Select one of your uploaded datasets and build an interactive chart from its actual values — no training run required.</p>
        </div>
        <span className="demo-badge">ACCOUNT DATA</span>
      </div>

      <section className="workspace-panel visualize-dataset-panel">
        <div className="panel-title">
          <div>
            <h2>Dataset & version</h2>
            <p>Charts are computed by the backend from the exact original CSV or saved processed version you select. No file is ever modified.</p>
          </div>
          {dataset && <span className={`status-pill ${selectedVersion?.is_active ? 'status-pill-active' : ''}`}>{versionLabel}</span>}
        </div>
        {datasetState === 'loading' && <div className="upload-loading" role="status">Loading your datasets…</div>}
        {datasetState === 'error' && (
          <div className="inline-alert" role="alert">
            {datasetError ?? 'Could not load datasets.'} <button className="text-action" onClick={onRetry}>Retry</button>
          </div>
        )}
        {datasetState === 'ready' && datasets.length === 0 && (
          <div className="empty-state visualize-empty-state">
            <span className="empty-state-icon" aria-hidden="true">▥</span>
            <h3>No datasets available</h3>
            <p>Upload a CSV dataset before creating a visualization.</p>
            <button className="primary-button" onClick={onGoToDatasets}>Go to Datasets <span aria-hidden="true">→</span></button>
          </div>
        )}
        {datasetState === 'ready' && datasets.length > 0 && (
          <>
            <div className="visualize-dataset-row">
              <label className="form-field dataset-select-field">
                Dataset
                <select value={datasetId} onChange={(event) => chooseDataset(event.target.value)}>
                  <option value="">Select a dataset</option>
                  {datasets.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
                </select>
              </label>
              <label className="form-field dataset-select-field">
                Dataset version
                <select
                  value={versionId}
                  onChange={(event) => chooseVersion(event.target.value)}
                  disabled={!datasetId || versionsLoading}
                >
                  <option value="">Original dataset</option>
                  {versions.map((version) => (
                    <option key={version.id} value={version.id}>
                      v{version.version_number ?? '—'} · {version.name} · {formatNumber(version.row_count)} rows{version.is_active ? ' (active)' : ''}
                    </option>
                  ))}
                </select>
              </label>
              {dataset && (
                <div className="dataset-facts" aria-label="Dataset information">
                  <span><strong>{formatNumber(displayRows)}</strong> rows</span>
                  <span><strong>{formatNumber(displayColumns)}</strong> columns</span>
                  {displayFileSize !== undefined && <span><strong>{(displayFileSize / 1024).toFixed(1)}</strong> KB</span>}
                  <span><strong>{selectedVersion?.name ?? dataset.name}</strong> selected</span>
                </div>
              )}
            </div>
            {versionsLoading && <div className="upload-loading" role="status">Loading saved dataset versions…</div>}
            {versionsError && <div className="inline-alert" role="alert">{versionsError}</div>}
            {versionNotice && <div className="inline-alert" role="status">{versionNotice}</div>}
            {selectedVersion && <p className="config-note">Showing saved processed version <strong>{selectedVersion.name}</strong> (v{selectedVersion.version_number ?? '—'}){selectedVersion.is_active ? ' — this is the dataset’s active version.' : '.'} Choose “Original dataset” to compare against the uploaded source.</p>}
            {columnsLoading && <div className="upload-loading" role="status">Loading column profiles from the backend…</div>}
            {columnsError && <div className="inline-alert" role="alert">{columnsError}</div>}
            {columnsInfo && (
              <div className="column-summary-panel">
                <div className="column-summary-heading">
                  <strong>Column summary</strong>
                  <span>
                    {formatNumber(columnsInfo.row_count)} rows · {typeCounts.numerical ?? 0} numerical · {typeCounts.categorical ?? 0} categorical · {typeCounts.boolean ?? 0} boolean · {typeCounts.datetime ?? 0} date/time
                  </span>
                </div>
                <div className="column-chip-list">
                  {columnsInfo.columns.map((column) => (
                    <span
                      className={`column-chip column-chip-${column.semantic_type}`}
                      key={column.name}
                      title={`${column.name} · ${column.dtype} · ${column.unique_count} unique · ${column.missing_count} missing${column.sample_values.length ? ` · e.g. ${column.sample_values.join(', ')}` : ''}`}
                    >
                      {column.name}
                      <small>{semanticLabels[column.semantic_type] ?? column.semantic_type}</small>
                      {column.missing_count > 0 && <i>{column.missing_count} missing</i>}
                    </span>
                  ))}
                </div>
                {columnsInfo.row_count === 0 && <p className="config-note">This dataset has a header row but no data rows. Charts will show an explicit empty result.</p>}
              </div>
            )}
          </>
        )}
      </section>

      {datasetState === 'ready' && datasets.length > 0 && (
        <div className="visualization-layout">
          <section className="workspace-panel chart-controls">
            <div className="panel-title">
              <div><h2>Build a visualization</h2><p>Configuration changes update the chart automatically after the first generation.</p></div>
            </div>
            {!datasetId && <p className="config-note">Select a dataset to load its columns and choose a chart type.</p>}
            {datasetId && (
              <>
                <SelectField
                  label="Chart type"
                  value={chartType}
                  onChange={(value) => chooseChartType(value as VisualizationChartType)}
                  options={chartTypeOptions.map((option) => ({ value: option.value, label: option.label }))}
                />
                <p className="chart-type-description">{chartDescription}</p>

                {chartType === 'bar' || chartType === 'pie' ? (
                  <>
                    <SelectField
                      label={chartType === 'pie' ? 'Category' : 'X-axis category'}
                      value={config.xColumn}
                      onChange={(value) => updateConfig({ xColumn: value })}
                      options={columnOptions(categories, 'Select a category')}
                    />
                    <SelectField
                      label="Value (optional)"
                      value={config.yColumn}
                      onChange={(value) => updateConfig({ yColumn: value, aggregation: value ? (config.aggregation === 'count' ? 'sum' : config.aggregation) : 'count' })}
                      options={columnOptions(numeric, 'Count rows')}
                    />
                    <SelectField
                      label="Aggregation"
                      value={config.aggregation}
                      onChange={(value) => updateConfig({ aggregation: value as ChartConfig['aggregation'] })}
                      options={aggregationOptions.map((option) => ({ value: option.value, label: option.label }))}
                      disabled={!config.yColumn}
                    />
                    <SelectField
                      label="Sort"
                      value={config.sort}
                      onChange={(value) => updateConfig({ sort: value as ChartConfig['sort'] })}
                      options={barSortOptions.map((option) => ({ value: option.value, label: option.label }))}
                    />
                    {chartType === 'bar' && <SelectField label="Group by (optional)" value={config.groupColumn} onChange={(value) => updateConfig({ groupColumn: value })} options={columnOptions(categories.filter((column) => column.name !== config.xColumn && column.name !== config.yColumn), 'Single series')}/>}
                    {chartType === 'bar' && config.groupColumn && <SelectField label="Bar layout" value={appearance.barLayout} onChange={(value) => updateAppearance({ barLayout: value as ChartAppearance['barLayout'] })} options={[{ value: 'grouped', label: 'Grouped' }, { value: 'stacked', label: 'Stacked' }]}/>}
                    {!config.yColumn && <p className="config-note">No value column selected: this chart counts rows in each category.</p>}
                    {chartType === 'pie' && <p className="config-note">Pie values must be non-negative. More than 12 categories are limited for readability.</p>}
                  </>
                ) : null}

                {chartType === 'histogram' ? (
                  <>
                    <SelectField
                      label="Numerical feature"
                      value={config.xColumn}
                      onChange={(value) => updateConfig({ xColumn: value })}
                      options={columnOptions(numeric, 'Select a numerical column')}
                    />
                    <label className="form-field">
                      Number of bins
                      <input
                        className="form-input"
                        type="number"
                        min={2}
                        max={100}
                        value={config.bins}
                        onChange={(event) => {
                          const next = event.target.value === '' ? 0 : Number(event.target.value)
                          updateConfig({ bins: Number.isFinite(next) ? next : 0 })
                        }}
                      />
                      <span className="field-hint">Between 2 and 100 bins.</span>
                    </label>
                  </>
                ) : null}

                {chartType === 'scatter' ? (
                  <>
                    <SelectField label="X-axis" value={config.xColumn} onChange={(value) => updateConfig({ xColumn: value })} options={columnOptions(numeric, 'Select a numerical column')} />
                    <SelectField label="Y-axis" value={config.yColumn} onChange={(value) => updateConfig({ yColumn: value })} options={columnOptions(numeric, 'Select a numerical column')} />
                    <SelectField label="Color / grouping (optional)" value={config.groupColumn} onChange={(value) => updateConfig({ groupColumn: value })} options={columnOptions(categories, 'No grouping')} />
                    <SelectField label="Color by numerical value (optional)" value={config.colorColumn} onChange={(value) => updateConfig({ colorColumn: value })} options={columnOptions(numeric.filter((column) => column.name !== config.xColumn && column.name !== config.yColumn), 'Use category colours')} />
                    <label className="form-field">
                      Point opacity <span className="field-inline-value">{config.opacity.toFixed(2)}</span>
                      <input type="range" min={0.1} max={1} step={0.05} value={config.opacity} onChange={(event) => updateConfig({ opacity: Number(event.target.value) })} />
                    </label>
                  </>
                ) : null}

                {chartType === 'line' ? (
                  <>
                    <SelectField label="X-axis" value={config.xColumn} onChange={(value) => updateConfig({ xColumn: value })} options={columnOptions(numericOrDate, 'Select a numerical or date/time column')} />
                    <SelectField label="Y-axis" value={config.yColumn} onChange={(value) => updateConfig({ yColumn: value })} options={columnOptions(numeric, 'Select a numerical column')} />
                    <SelectField label="Series / group by (optional)" value={config.groupColumn} onChange={(value) => updateConfig({ groupColumn: value })} options={columnOptions(categories.filter((column) => column.name !== config.xColumn && column.name !== config.yColumn), 'Single series')} />
                    <SelectField
                      label="Aggregation"
                      value={config.aggregation}
                      onChange={(value) => updateConfig({ aggregation: value as ChartConfig['aggregation'] })}
                      options={aggregationOptions.map((option) => ({ value: option.value, label: option.label }))}
                    />
                    <SelectField
                      label="Sort"
                      value={config.sort}
                      onChange={(value) => updateConfig({ sort: value as ChartConfig['sort'] })}
                      options={lineSortOptions.map((option) => ({ value: option.value, label: option.label }))}
                    />
                    <p className="config-note">Rows that share an X value are combined with the selected aggregation.</p>
                  </>
                ) : null}

                {chartType === 'box' ? (
                  <>
                    <SelectField label="Numerical feature" value={config.xColumn} onChange={(value) => updateConfig({ xColumn: value })} options={columnOptions(numeric, 'Select a numerical column')} />
                    <SelectField label="Group by (optional)" value={config.groupColumn} onChange={(value) => updateConfig({ groupColumn: value })} options={columnOptions(categories, 'No grouping')} />
                    <p className="config-note">Whiskers use 1.5 × IQR. Points beyond the whiskers are shown as outliers.</p>
                  </>
                ) : null}

                {chartType === 'heatmap' ? (
                  <>
                    <SelectField
                      label="Correlation method"
                      value={config.correlation}
                      onChange={(value) => updateConfig({ correlation: value as ChartConfig['correlation'] })}
                      options={[{ value: 'pearson', label: 'Pearson' }, { value: 'spearman', label: 'Spearman' }]}
                    />
                    <div className="form-field">
                      Numerical columns
                      <div className="heatmap-column-picker">
                        {numeric.length === 0 && <span className="config-note">No numerical columns are available.</span>}
                        {numeric.map((column) => {
                          const checked = config.heatmapColumns.includes(column.name)
                          const limitReached = config.heatmapColumns.length >= 8 && !checked
                          return (
                            <label key={column.name} className={`heatmap-column-option ${checked ? 'selected' : ''}`}>
                              <input
                                type="checkbox"
                                checked={checked}
                                disabled={limitReached}
                                onChange={() => toggleHeatmapColumn(column.name)}
                              />
                              {column.name}
                            </label>
                          )
                        })}
                      </div>
                      <span className="field-hint">{config.heatmapColumns.length} of 8 selected. Choose at least 2 columns.</span>
                    </div>
                  </>
                ) : null}

                {validation && <p className="config-note config-warning">{validation}</p>}
                {chartError && <div className="inline-alert" role="alert">{chartError}</div>}
                <div className="chart-control-actions">
                  <button className="secondary-button" type="button" onClick={resetConfiguration}>Reset</button>
                  <button className="primary-button chart-generate-button" type="button" disabled={Boolean(validation) || chartLoading || columnsLoading} onClick={() => void runVisualization()}>
                    {chartLoading ? 'Building chart…' : 'Generate visualization'}
                  </button>
                </div>
                {result && autoUpdate && <p className="config-note">Chart updates automatically when this configuration changes.</p>}
                <div className="viz-panel-divider" />
                <details className="viz-settings-section" open>
                  <summary>Colour customization</summary>
                  <div className="viz-settings-body">
                    {chartType === 'line' && <label className="form-field">Series colour<span className="viz-color-inputs"><input aria-label="Choose line colour" type="color" value={appearance.singleColor} onChange={(event) => updateAppearance({ singleColor: event.target.value })}/><input aria-label="Line colour HEX value" className="form-input" value={appearance.singleColor} pattern="^#[0-9A-Fa-f]{6}$" onChange={(event) => updateAppearance({ singleColor: event.target.value })}/></span></label>}
                    {(chartType === 'bar' || chartType === 'pie' || chartType === 'histogram' || chartType === 'line' || (chartType === 'scatter' && !config.colorColumn)) && (
                      <SelectField
                        label="Colour mode"
                        value={appearance.colorMode}
                        onChange={(value) => updateAppearance({ colorMode: value as ChartAppearance['colorMode'] })}
                        options={[
                          { value: 'single', label: 'Single colour' },
                          { value: 'palette', label: 'Automatic palette' },
                          { value: 'individual', label: chartType === 'pie' ? 'Individual slice colours' : 'Individual category colours' },
                        ]}
                      />
                    )}
                    {appearance.colorMode === 'single' && !(chartType === 'scatter' && config.colorColumn) && (
                      <label className="form-field">{chartType === 'line' ? 'Series colour' : 'Chart colour'}
                        <span className="viz-color-inputs"><input aria-label="Choose chart colour" type="color" value={appearance.singleColor} onChange={(event) => updateAppearance({ singleColor: event.target.value })}/><input aria-label="Chart colour HEX value" className="form-input" value={appearance.singleColor} pattern="^#[0-9A-Fa-f]{6}$" onChange={(event) => updateAppearance({ singleColor: event.target.value })}/></span>
                      </label>
                    )}
                    {(appearance.colorMode !== 'single' || (chartType === 'scatter' && Boolean(config.colorColumn))) && (chartType === 'bar' || chartType === 'pie' || chartType === 'scatter' || chartType === 'histogram' || chartType === 'line') && (
                      <SelectField label="Palette" value={appearance.palette} onChange={(value) => updateAppearance({ palette: value })} options={chartPalettes.map((palette) => ({ value: palette.id, label: palette.label }))}/>
                    )}
                    {appearance.colorMode === 'individual' && colorCategories.length > 0 && (
                      <div className="viz-category-colors">
                        <div className="viz-colors-heading"><span>Category colours</span><button type="button" className="text-action" onClick={() => updateAppearance({ categoryColors: {} })}>Reset colours</button></div>
                        {colorCategories.map((category, index) => (
                          <label className="viz-category-color" key={`${category}-${index}`}><span title={category}>{category}</span><input aria-label={`Colour for ${category}`} type="color" value={appearance.categoryColors[category] ?? suggestedCategoryColor(category, index, appearance.palette)} onChange={(event) => updateAppearance({ categoryColors: { ...appearance.categoryColors, [category]: event.target.value } })}/></label>
                        ))}
                        {!colorCategories.length && <p className="config-note">Generate a chart to load its actual categories.</p>}
                      </div>
                    )}
                    {chartType === 'scatter' && <p className="config-note">Scatter colours follow the selected category grouping. Un-grouped points use the single colour.</p>}
                    {chartType === 'scatter' && config.colorColumn && <p className="config-note">Points use a continuous colour scale from {config.colorColumn}; missing colour values remain neutral.</p>}
                    {(chartType === 'bar' || chartType === 'pie') && <label className="form-field">{chartType === 'pie' ? 'Slice border colour' : 'Bar border colour'}<input type="color" value={appearance.barBorderColor} onChange={(event) => updateAppearance({ barBorderColor: event.target.value })}/></label>}
                    {chartType === 'pie' && <label className="form-field">Donut hole <span className="field-inline-value">{appearance.donutSize}%</span><input type="range" min={0} max={58} value={appearance.donutSize} onChange={(event) => updateAppearance({ donutSize: Number(event.target.value) })}/></label>}
                  </div>
                </details>

                <details className="viz-settings-section" open>
                  <summary>Chart appearance</summary>
                  <div className="viz-settings-body">
                    <label className="form-field">Chart title<input className="form-input" value={appearance.title} placeholder={result?.title ?? 'Enter a title'} onChange={(event) => updateAppearance({ title: event.target.value })}/></label>
                    <label className="form-field">Subtitle<input className="form-input" value={appearance.subtitle} placeholder="Optional context" onChange={(event) => updateAppearance({ subtitle: event.target.value })}/></label>
                    {['bar', 'histogram', 'scatter', 'line'].includes(chartType) && <div className="viz-control-grid">
                      <label className="form-field">X-axis label<input className="form-input" value={appearance.xAxisLabel} placeholder={result?.data.x_label ?? 'X-axis'} onChange={(event) => updateAppearance({ xAxisLabel: event.target.value })}/></label>
                      <label className="form-field">Y-axis label<input className="form-input" value={appearance.yAxisLabel} placeholder={result?.data.y_label ?? 'Y-axis'} onChange={(event) => updateAppearance({ yAxisLabel: event.target.value })}/></label>
                    </div>}
                    <label className="form-field">Chart background<input type="color" value={appearance.backgroundColor} onChange={(event) => updateAppearance({ backgroundColor: event.target.value })}/></label>
                    <label className="form-field">Title size <span className="field-inline-value">{appearance.titleSize}px</span><input type="range" min={16} max={36} value={appearance.titleSize} onChange={(event) => updateAppearance({ titleSize: Number(event.target.value) })}/></label>
                    <div className="viz-toggle-grid">
                      {['bar', 'histogram', 'scatter', 'line'].includes(chartType) && <label><input type="checkbox" checked={appearance.showAxisLabels} onChange={(event) => updateAppearance({ showAxisLabels: event.target.checked })}/> Axis labels</label>}
                      {['bar', 'histogram', 'scatter', 'line'].includes(chartType) && <label><input type="checkbox" checked={appearance.showGrid} onChange={(event) => updateAppearance({ showGrid: event.target.checked })}/> Grid lines</label>}
                      {['bar', 'pie', 'scatter', 'line'].includes(chartType) && <label><input type="checkbox" checked={appearance.showLegend} onChange={(event) => updateAppearance({ showLegend: event.target.checked })}/> Legend</label>}
                      {['bar', 'pie'].includes(chartType) && <label><input type="checkbox" checked={appearance.showDataLabels} onChange={(event) => updateAppearance({ showDataLabels: event.target.checked })}/> Data labels</label>}
                      {['bar', 'pie', 'scatter', 'line', 'histogram'].includes(chartType) && <label><input type="checkbox" checked={appearance.showTooltip} onChange={(event) => updateAppearance({ showTooltip: event.target.checked })}/> Tooltips</label>}
                      {chartType === 'line' && <label><input type="checkbox" checked={appearance.showMarkers} onChange={(event) => updateAppearance({ showMarkers: event.target.checked })}/> Markers</label>}
                    </div>
                    {appearance.showLegend && (chartType === 'bar' || chartType === 'pie' || chartType === 'scatter' || chartType === 'line') && <SelectField label="Legend position" value={appearance.legendPosition} onChange={(value) => updateAppearance({ legendPosition: value as ChartAppearance['legendPosition'] })} options={[{ value: 'top', label: 'Top' }, { value: 'bottom', label: 'Bottom' }, { value: 'right', label: 'Right' }]}/>}
                    {chartType === 'bar' && <label className="form-field">Bar spacing <span className="field-inline-value">{appearance.barGap}%</span><input type="range" min={5} max={55} value={appearance.barGap} onChange={(event) => updateAppearance({ barGap: Number(event.target.value) })}/></label>}
                    {chartType === 'line' && <label className="form-field">Line thickness <span className="field-inline-value">{appearance.lineWidth.toFixed(1)}px</span><input type="range" min={1} max={6} step={0.5} value={appearance.lineWidth} onChange={(event) => updateAppearance({ lineWidth: Number(event.target.value) })}/></label>}
                    {(chartType === 'scatter' || chartType === 'line') && <label className="form-field">Marker size <span className="field-inline-value">{appearance.markerSize}px</span><input type="range" min={1} max={10} value={appearance.markerSize} onChange={(event) => updateAppearance({ markerSize: Number(event.target.value) })}/></label>}
                    {chartType !== 'box' && chartType !== 'heatmap' && <label className="form-field">Preview height <span className="field-inline-value">{appearance.chartHeight}px</span><input type="range" min={300} max={620} step={10} value={appearance.chartHeight} onChange={(event) => updateAppearance({ chartHeight: Number(event.target.value) })}/></label>}
                  </div>
                </details>

                <details className="viz-settings-section">
                  <summary>Data controls</summary>
                  <div className="viz-settings-body">
                    {['bar', 'pie', 'histogram', 'scatter', 'line'].includes(chartType) ? <>
                      <label className="form-field">Filter categories or labels<input className="form-input" value={appearance.categoryFilter} placeholder="Show all" onChange={(event) => updateAppearance({ categoryFilter: event.target.value })}/></label>
                      <label className="form-field">Maximum displayed items<input className="form-input" type="number" min={1} max={100} value={appearance.categoryLimit} onChange={(event) => updateAppearance({ categoryLimit: Math.max(1, Math.min(100, Number(event.target.value) || 1)) })}/></label>
                      <p className="config-note">Filters only affect this chart preview. For grouped charts, the item limit applies to displayed categories or series; source data is unchanged.</p>
                    </> : <p className="config-note">This chart uses the selected columns without additional category filtering.</p>}
                  </div>
                </details>
                {exportError && <div className="inline-alert" role="alert">{exportError}</div>}
              </>
            )}
          </section>

          <section className="workspace-panel chart-workspace">
            <div className="panel-title">
              <div>
                <h2 className="viz-preview-title" style={{ fontSize: `${appearance.titleSize}px` }}>{appearance.title.trim() || result?.title || 'Visualization'}</h2>
                <p>{appearance.subtitle || (result ? `${columnsInfo?.dataset_name ?? dataset?.name ?? 'Dataset'} · ${chartLabel}` : 'Your configured chart will appear here.')}</p>
              </div>
              <div className="viz-preview-actions">
                <span className={`status-pill ${chartLoading ? 'status-pill-loading' : ''}`}>
                  {chartLoading ? 'Updating…' : result ? `${formatNumber(result.summary.rows_used)} rows used` : 'Ready'}
                </span>
                {result && <div className="viz-export-actions"><button type="button" className="secondary-button" onClick={() => void exportChart('png')}>Export PNG</button><button type="button" className="secondary-button" onClick={() => void exportChart('svg')}>Export SVG</button></div>}
              </div>
            </div>
            {chartLoading && <div className="chart-loading" role="status">Computing visualization from your dataset…</div>}
            {chartError && !chartLoading && <div className="inline-alert" role="alert">{chartError}</div>}
            {result && !chartLoading ? <div ref={chartExportRef}><ChartRenderer result={result} appearance={appearance} /></div> : null}
            {!result && !chartLoading && !chartError && (
              <div className="chart-empty">
                <span className="chart-empty-icon" aria-hidden="true">▥</span>
                <strong>{datasetId ? 'Ready to generate' : 'Ready when you are'}</strong>
                <p>{datasetId ? 'Review the configuration, then generate your visualization. After that, configuration changes update it automatically.' : 'Choose a dataset and chart configuration, then generate your visualization.'}</p>
              </div>
            )}
            {result && !chartLoading && (
              <div className="chart-result-footer">
                <div className="chart-result-stats">
                  <span>{formatNumber(result.summary.rows_total)} rows scanned</span>
                  <span>{formatNumber(result.summary.rows_used)} used</span>
                  {result.summary.missing_values_skipped > 0 && <span>{formatNumber(result.summary.missing_values_skipped)} missing skipped</span>}
                  {result.summary.truncated && <span>Sampled for performance</span>}
                </div>
                {result.summary.warnings.length > 0 && (
                  <ul className="chart-warnings">
                    {result.summary.warnings.map((warning) => <li key={warning}>{warning}</li>)}
                  </ul>
                )}
              </div>
            )}
          </section>
        </div>
      )}
    </>
  )
}
