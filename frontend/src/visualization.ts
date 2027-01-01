import type {
  VisualizationChartType,
  VisualizationColumn,
  VisualizationColumnsResponse,
  VisualizationRequest,
} from './api'

export type Aggregation = NonNullable<VisualizationRequest['aggregation']>
export type SortOption = NonNullable<VisualizationRequest['sort']>

export type ChartConfig = {
  xColumn: string
  yColumn: string
  groupColumn: string
  colorColumn: string
  heatmapColumns: string[]
  aggregation: Aggregation
  sort: SortOption
  bins: number
  opacity: number
  pointSize: number
  correlation: 'pearson' | 'spearman'
}

export type ChartAppearance = {
  colorMode: 'single' | 'individual' | 'palette'
  palette: string
  singleColor: string
  categoryColors: Record<string, string>
  backgroundColor: string
  title: string
  subtitle: string
  xAxisLabel: string
  yAxisLabel: string
  titleSize: number
  showAxisLabels: boolean
  showGrid: boolean
  showLegend: boolean
  legendPosition: 'top' | 'bottom' | 'right'
  showDataLabels: boolean
  showTooltip: boolean
  barBorderColor: string
  barGap: number
  barLayout: 'grouped' | 'stacked'
  donutSize: number
  lineWidth: number
  markerSize: number
  showMarkers: boolean
  chartHeight: number
  categoryFilter: string
  categoryLimit: number
}

export const chartPalettes: { id: string; label: string; colors: string[] }[] = [
  { id: 'forest', label: 'Forest', colors: ['#315b3e', '#4f8f63', '#79a88b', '#a9c8ae', '#6b8061', '#c3d1b8', '#3d7152', '#8fbd96', '#55745e', '#d0dfc9', '#426b4e', '#6e9976'] },
  { id: 'stone', label: 'Stone', colors: ['#262b28', '#4c5750', '#6f7d74', '#929d95', '#bbc2bd', '#35443a', '#77867c', '#a3ada6', '#53635a', '#d1d5d1', '#657269', '#87938b'] },
  { id: 'coastal', label: 'Coastal', colors: ['#234f59', '#36788a', '#58a0a2', '#8fc3b5', '#b7d9c5', '#315c73', '#5788a1', '#81aeb1', '#3f6d66', '#c9ddcf', '#457c85', '#719995'] },
  { id: 'earth', label: 'Earth', colors: ['#674332', '#9a6245', '#c1845d', '#d9a77f', '#6e7560', '#a4a98b', '#8b4c3c', '#bc7660', '#556d57', '#d5c4a3', '#786345', '#9c8a68'] },
  { id: 'night', label: 'Night', colors: ['#b9d9c0', '#89b99a', '#d6c39d', '#9cc7dc', '#d7a8a2', '#b8aed7', '#8bc5c0', '#e0d7b3', '#c3b7e1', '#9cbbd1', '#d5b4ca', '#a8d1ad'] },
]

export const defaultAppearance: ChartAppearance = {
  colorMode: 'palette',
  palette: 'forest',
  singleColor: '#4f8f63',
  categoryColors: {},
  backgroundColor: '#ffffff',
  title: '',
  subtitle: '',
  xAxisLabel: '',
  yAxisLabel: '',
  titleSize: 23,
  showAxisLabels: true,
  showGrid: true,
  showLegend: true,
  legendPosition: 'bottom',
  showDataLabels: false,
  showTooltip: true,
  barBorderColor: '#ffffff',
  barGap: 24,
  barLayout: 'grouped',
  donutSize: 34,
  lineWidth: 2.5,
  markerSize: 3,
  showMarkers: true,
  chartHeight: 390,
  categoryFilter: '',
  categoryLimit: 30,
}

export function suggestedCategoryColor(label: string, index: number, paletteId: string) {
  const colors = chartPalettes.find((palette) => palette.id === paletteId)?.colors ?? COLOR_PALETTE
  let hash = 0
  for (let cursor = 0; cursor < label.length; cursor += 1) hash = (hash * 31 + label.charCodeAt(cursor)) | 0
  return colors[Math.abs(hash || index) % colors.length]
}

export const chartTypeOptions: { value: VisualizationChartType; label: string; description: string }[] = [
  { value: 'bar', label: 'Bar chart', description: 'Compare a category or an aggregated value.' },
  { value: 'pie', label: 'Pie chart', description: 'Show category shares or a numerical breakdown.' },
  { value: 'histogram', label: 'Histogram', description: 'Inspect the distribution of one numerical column.' },
  { value: 'scatter', label: 'Scatter plot', description: 'Compare two numerical columns with optional grouping.' },
  { value: 'line', label: 'Line chart', description: 'Track a numerical value across time or an ordered axis.' },
  { value: 'box', label: 'Box plot', description: 'Review median, quartiles, whiskers, and outliers.' },
  { value: 'heatmap', label: 'Heatmap', description: 'View a correlation matrix for numerical columns.' },
]

export const aggregationOptions: { value: Aggregation; label: string }[] = [
  { value: 'count', label: 'Count rows' },
  { value: 'sum', label: 'Sum' },
  { value: 'mean', label: 'Average' },
  { value: 'min', label: 'Minimum' },
  { value: 'max', label: 'Maximum' },
]

export const barSortOptions: { value: SortOption; label: string }[] = [
  { value: 'category_asc', label: 'Category A → Z' },
  { value: 'category_desc', label: 'Category Z → A' },
  { value: 'value_asc', label: 'Value ascending' },
  { value: 'value_desc', label: 'Value descending' },
  { value: 'none', label: 'Source order' },
]

export const lineSortOptions: { value: SortOption; label: string }[] = [
  { value: 'x_asc', label: 'X ascending' },
  { value: 'x_desc', label: 'X descending' },
  { value: 'none', label: 'Source order' },
]

export const COLOR_PALETTE = [
  '#4f8f63',
  '#79a88b',
  '#a9c8ae',
  '#366348',
  '#8fbd96',
  '#5b7e66',
  '#bdd7be',
  '#2f5b3d',
  '#6f9b78',
  '#c9dfc8',
  '#456f50',
  '#98b7a0',
]

export function numericColumns(columns: VisualizationColumn[]) {
  return columns.filter((column) => column.semantic_type === 'numerical')
}

export function categoricalColumns(columns: VisualizationColumn[]) {
  return columns.filter((column) => column.categorical_allowed)
}

export function numericOrDateColumns(columns: VisualizationColumn[]) {
  return columns.filter((column) => column.semantic_type === 'numerical' || column.semantic_type === 'datetime')
}

function firstOption(columns: VisualizationColumn[]) {
  return columns[0]?.name ?? ''
}

export function defaultConfig(chartType: VisualizationChartType, info: VisualizationColumnsResponse | null): ChartConfig {
  const columns = info?.columns ?? []
  const numeric = numericColumns(columns)
  const categories = categoricalColumns(columns)
  const firstNumeric = firstOption(numeric)
  const secondNumeric = numeric.find((column) => column.name !== firstNumeric)?.name ?? firstNumeric
  const base: ChartConfig = {
    xColumn: '',
    yColumn: '',
    groupColumn: '',
    colorColumn: '',
    heatmapColumns: numeric.slice(0, 4).map((column) => column.name),
    aggregation: 'count',
    sort: 'none',
    bins: 10,
    opacity: 0.75,
    pointSize: 5,
    correlation: 'pearson',
  }

  if (chartType === 'bar') {
    return { ...base, xColumn: firstOption(categories), sort: 'category_asc' }
  }
  if (chartType === 'pie') {
    return {
      ...base,
      xColumn: firstOption(categories),
      yColumn: firstNumeric,
      aggregation: firstNumeric ? 'sum' : 'count',
      sort: 'value_desc',
    }
  }
  if (chartType === 'histogram') {
    return { ...base, xColumn: firstNumeric }
  }
  if (chartType === 'scatter') {
    return { ...base, xColumn: firstNumeric, yColumn: secondNumeric, groupColumn: '' }
  }
  if (chartType === 'line') {
    const dateColumns = columns.filter((column) => column.semantic_type === 'datetime')
    const lineX = firstOption(dateColumns) || firstNumeric
    return {
      ...base,
      xColumn: lineX,
      yColumn: lineX === firstNumeric ? secondNumeric : firstNumeric,
      aggregation: 'mean',
      sort: 'x_asc',
    }
  }
  if (chartType === 'box') {
    return { ...base, xColumn: firstNumeric, groupColumn: '' }
  }
  return base
}

function isNumericColumn(info: VisualizationColumnsResponse | null, name: string) {
  return Boolean(info?.columns.find((column) => column.name === name && column.semantic_type === 'numerical'))
}

function isNumericOrDateColumn(info: VisualizationColumnsResponse | null, name: string) {
  return Boolean(
    info?.columns.find(
      (column) => column.name === name && (column.semantic_type === 'numerical' || column.semantic_type === 'datetime'),
    ),
  )
}

function isCategoricalColumn(info: VisualizationColumnsResponse | null, name: string) {
  return Boolean(info?.columns.find((column) => column.name === name && column.categorical_allowed))
}

export function validateConfig(
  chartType: VisualizationChartType,
  config: ChartConfig,
  info: VisualizationColumnsResponse | null,
): string | null {
  if (!info) return 'Select a dataset first.'
  if (chartType === 'bar' || chartType === 'pie') {
    if (!config.xColumn) return 'Select a category column.'
    if (!isCategoricalColumn(info, config.xColumn)) return 'Select a categorical or low-cardinality category column.'
    if (config.yColumn && !isNumericColumn(info, config.yColumn)) return 'The value column must be numerical.'
    if (!config.yColumn && config.aggregation !== 'count') return 'Select a numerical value column for this aggregation.'
    if (chartType === 'bar' && config.groupColumn) {
      if (!isCategoricalColumn(info, config.groupColumn)) return 'The grouping column must be categorical.'
      if (config.groupColumn === config.xColumn || config.groupColumn === config.yColumn) return 'The grouping column must differ from the category and value columns.'
    }
    return null
  }
  if (chartType === 'histogram') {
    if (!config.xColumn) return 'Select a numerical feature.'
    if (!isNumericColumn(info, config.xColumn)) return 'Histogram features must be numerical.'
    if (!Number.isInteger(config.bins) || config.bins < 2 || config.bins > 100) return 'Choose between 2 and 100 bins.'
    return null
  }
  if (chartType === 'scatter') {
    if (!config.xColumn || !config.yColumn) return 'Select both X and Y numerical columns.'
    if (!isNumericColumn(info, config.xColumn) || !isNumericColumn(info, config.yColumn)) {
      return 'Scatter X and Y axes must be numerical.'
    }
    if (config.xColumn === config.yColumn) return 'Choose different X and Y columns.'
    if (config.groupColumn) {
      if (!isCategoricalColumn(info, config.groupColumn)) return 'The grouping column must be categorical.'
      if (config.groupColumn === config.xColumn || config.groupColumn === config.yColumn) {
        return 'The grouping column must differ from the axes.'
      }
    }
    if (config.colorColumn) {
      if (!isNumericColumn(info, config.colorColumn)) return 'The color-by-value column must be numerical.'
      if (config.colorColumn === config.xColumn || config.colorColumn === config.yColumn) return 'Choose a third numerical column to color points by value.'
    }
    return null
  }
  if (chartType === 'line') {
    if (!config.xColumn || !config.yColumn) return 'Select both X and Y columns.'
    if (!isNumericOrDateColumn(info, config.xColumn)) return 'The line X-axis must be numerical or date/time.'
    if (!isNumericColumn(info, config.yColumn)) return 'The line Y-axis must be numerical.'
    if (config.xColumn === config.yColumn) return 'Choose different X and Y columns.'
    if (config.groupColumn) {
      if (!isCategoricalColumn(info, config.groupColumn)) return 'The line grouping column must be categorical.'
      if (config.groupColumn === config.xColumn || config.groupColumn === config.yColumn) return 'The line grouping column must differ from the axes.'
    }
    return null
  }
  if (chartType === 'box') {
    if (!config.xColumn) return 'Select a numerical feature.'
    if (!isNumericColumn(info, config.xColumn)) return 'Box plots require a numerical feature.'
    if (config.groupColumn) {
      if (!isCategoricalColumn(info, config.groupColumn)) return 'The grouping column must be categorical.'
      if (config.groupColumn === config.xColumn) return 'The grouping column must differ from the feature.'
    }
    return null
  }
  const selected = Array.from(new Set(config.heatmapColumns))
  if (selected.length < 2) return 'Select at least two numerical columns.'
  if (selected.length > 8) return 'Select no more than eight numerical columns.'
  if (selected.some((name) => !isNumericColumn(info, name))) return 'Every heatmap column must be numerical.'
  return null
}

export function buildVisualizationRequest(
  datasetId: string,
  chartType: VisualizationChartType,
  config: ChartConfig,
  versionId?: string | null,
): VisualizationRequest {
  const base: VisualizationRequest = { dataset_id: datasetId, version_id: versionId || null, chart_type: chartType }
  if (chartType === 'bar' || chartType === 'pie') {
    return {
      ...base,
      x_column: config.xColumn,
      y_column: config.yColumn || null,
      aggregation: config.aggregation,
      sort: config.sort,
      group_column: chartType === 'bar' ? config.groupColumn || null : null,
    }
  }
  if (chartType === 'histogram') {
    return { ...base, x_column: config.xColumn, bins: config.bins }
  }
  if (chartType === 'scatter') {
    return {
      ...base,
      x_column: config.xColumn,
      y_column: config.yColumn,
      group_column: config.groupColumn || null,
      color_column: config.colorColumn || null,
      opacity: config.opacity,
      point_size: config.pointSize,
    }
  }
  if (chartType === 'line') {
    return {
      ...base,
      x_column: config.xColumn,
      y_column: config.yColumn,
      aggregation: config.aggregation,
      sort: config.sort,
      group_column: config.groupColumn || null,
    }
  }
  if (chartType === 'box') {
    return { ...base, x_column: config.xColumn, group_column: config.groupColumn || null }
  }
  return { ...base, columns: Array.from(new Set(config.heatmapColumns)), correlation: config.correlation }
}

const numberFormatter = new Intl.NumberFormat(undefined, { maximumFractionDigits: 4 })
const compactFormatter = new Intl.NumberFormat(undefined, { notation: 'compact', maximumFractionDigits: 2 })

export function formatNumber(value: number) {
  return numberFormatter.format(value)
}

export function formatCompactNumber(value: number) {
  if (!Number.isFinite(value)) return '—'
  if (Math.abs(value) < 10000) return numberFormatter.format(value)
  return compactFormatter.format(value)
}

export function formatAxisValue(value: number | string) {
  if (typeof value === 'number') return formatCompactNumber(value)
  return value.length > 18 ? `${value.slice(0, 15)}…` : value
}

export function truncateLabel(value: string, maxLength = 18) {
  return value.length > maxLength ? `${value.slice(0, maxLength - 1)}…` : value
}
