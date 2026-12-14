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
  lineSortOptions,
  numericColumns,
  numericOrDateColumns,
  validateConfig,
  type ChartConfig,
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
  const [chartLoading, setChartLoading] = useState(false)
  const [chartError, setChartError] = useState('')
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
          <div className="eyebrow"><span className="live-dot" /> DATA EXPLORATION</div>
          <h1>Visualize<span className="heading-period">.</span></h1>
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
                    <label className="form-field">
                      Point opacity <span className="field-inline-value">{config.opacity.toFixed(2)}</span>
                      <input type="range" min={0.1} max={1} step={0.05} value={config.opacity} onChange={(event) => updateConfig({ opacity: Number(event.target.value) })} />
                    </label>
                    <label className="form-field">
                      Point size <span className="field-inline-value">{config.pointSize}</span>
                      <input type="range" min={2} max={15} step={1} value={config.pointSize} onChange={(event) => updateConfig({ pointSize: Number(event.target.value) })} />
                    </label>
                  </>
                ) : null}

                {chartType === 'line' ? (
                  <>
                    <SelectField label="X-axis" value={config.xColumn} onChange={(value) => updateConfig({ xColumn: value })} options={columnOptions(numericOrDate, 'Select a numerical or date/time column')} />
                    <SelectField label="Y-axis" value={config.yColumn} onChange={(value) => updateConfig({ yColumn: value })} options={columnOptions(numeric, 'Select a numerical column')} />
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
              </>
            )}
          </section>

          <section className="workspace-panel chart-workspace">
            <div className="panel-title">
              <div>
                <h2>{result?.title ?? 'Visualization'}</h2>
                <p>{result ? `${columnsInfo?.dataset_name ?? dataset?.name ?? 'Dataset'} · ${chartLabel}` : 'Your configured chart will appear here.'}</p>
              </div>
              <span className={`status-pill ${chartLoading ? 'status-pill-loading' : ''}`}>
                {chartLoading ? 'Updating…' : result ? `${formatNumber(result.summary.rows_used)} rows used` : 'Ready'}
              </span>
            </div>
            {chartLoading && <div className="chart-loading" role="status">Computing visualization from your dataset…</div>}
            {chartError && !chartLoading && <div className="inline-alert" role="alert">{chartError}</div>}
            {result && !chartLoading ? <ChartRenderer result={result} /> : null}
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
