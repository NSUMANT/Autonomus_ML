import { Fragment } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  LabelList,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
  ZAxis,
} from 'recharts'
import type { VisualizationBoxGroup, VisualizationData, VisualizationResult } from './api'
import { COLOR_PALETTE, chartPalettes, formatAxisValue, formatCompactNumber, formatNumber, suggestedCategoryColor, truncateLabel, type ChartAppearance } from './visualization'

type TooltipItem = {
  name?: string | number
  value?: number | string
  color?: string
  payload?: Record<string, unknown>
}

function ChartTooltip({
  active,
  payload,
  label,
  kind,
  xLabel,
  yLabel,
  colorLabel,
}: {
  active?: boolean
  payload?: TooltipItem[]
  label?: string | number
  kind?: 'bar' | 'histogram' | 'scatter' | 'line' | 'pie'
  xLabel?: string
  yLabel?: string
  colorLabel?: string
}) {
  if (!active || !payload?.length) return null
  const item = payload[0]
  const row = item.payload ?? {}
  if (kind === 'scatter') {
    const group = typeof row.group === 'string' ? row.group : 'Point'
    return (
      <div className="chart-tooltip">
        <strong>{group}</strong>
        <span>{xLabel ?? 'X'}: {formatNumber(Number(row.x))}</span>
        <span>{yLabel ?? 'Y'}: {formatNumber(Number(row.y))}</span>
        {colorLabel && Number.isFinite(Number(row.color_value)) && <span>{colorLabel}: {formatNumber(Number(row.color_value))}</span>}
      </div>
    )
  }
  if (kind === 'pie') {
    return (
      <div className="chart-tooltip">
        <strong>{String(row.name ?? item.name ?? 'Category')}</strong>
        <span>Value: {formatNumber(Number(row.value ?? item.value))}</span>
        <span>Share: {Number(row.percentage ?? 0).toFixed(2)}%</span>
      </div>
    )
  }
  if (kind === 'histogram') {
    return (
      <div className="chart-tooltip">
        <strong>{String(row.label ?? label ?? 'Bin')}</strong>
        <span>Range: {formatNumber(Number(row.start))} – {formatNumber(Number(row.end))}</span>
        <span>Frequency: {formatNumber(Number(row.count ?? item.value))}</span>
      </div>
    )
  }
  if (kind === 'bar') {
    return (
      <div className="chart-tooltip">
        <strong>{String(label ?? 'Category')}</strong>
        {payload.map((entry, index) => <span key={`${entry.name ?? 'value'}-${index}`}>{String(entry.name ?? yLabel ?? 'Value')}: {formatNumber(Number(entry.value))}</span>)}
      </div>
    )
  }
  const rawHeading = label ?? item.name ?? 'Value'
  const heading = kind === 'line' && typeof rawHeading === 'string' && rawHeading.includes('T')
    ? rawHeading.replace('T', ' ').replace(/\.\d+.*$/, '').slice(0, 19)
    : String(rawHeading)
  return (
    <div className="chart-tooltip">
      <strong>{heading}</strong>
      <span>{yLabel ?? 'Value'}: {formatNumber(Number(item.value))}</span>
    </div>
  )
}

function ChartEmpty({ message }: { message: string }) {
  return (
    <div className="chart-empty chart-empty-compact">
      <span className="chart-empty-icon" aria-hidden="true">▥</span>
      <strong>No chart data</strong>
      <p>{message}</p>
    </div>
  )
}

function isDarkColor(color: string) {
  const parts = color.match(/[a-f\d]{2}/gi)?.map((part) => Number.parseInt(part, 16)) ?? [255, 255, 255]
  return (parts[0] * 299 + parts[1] * 587 + parts[2] * 114) / 1000 < 145
}

function axisTick(appearance: ChartAppearance) {
  return { fill: isDarkColor(appearance.backgroundColor) ? '#d6ddd8' : '#7d887f', fontSize: 10 }
}

function axisLabelColor(appearance: ChartAppearance) {
  return isDarkColor(appearance.backgroundColor) ? '#d6ddd8' : '#7d887f'
}

function renderPieLabel(props: { percent?: number }) {
  return `${((props.percent ?? 0) * 100).toFixed(1)}%`
}

function paletteColor(label: string, index: number, appearance: ChartAppearance) {
  if (appearance.colorMode === 'single') return appearance.singleColor
  if (appearance.colorMode === 'individual' && appearance.categoryColors[label]) return appearance.categoryColors[label]
  return suggestedCategoryColor(label, index, appearance.palette)
}

function valueColor(value: number, min: number, max: number, appearance: ChartAppearance) {
  const palette = chartPalettes.find((item) => item.id === appearance.palette)?.colors ?? COLOR_PALETTE
  const low = palette[Math.min(1, palette.length - 1)]
  const high = palette[Math.min(3, palette.length - 1)]
  const parse = (hex: string) => hex.match(/[a-f\d]{2}/gi)?.map((part) => Number.parseInt(part, 16)) ?? [0, 0, 0]
  const from = parse(low)
  const to = parse(high)
  const ratio = max === min ? 0.5 : Math.max(0, Math.min(1, (value - min) / (max - min)))
  const channels = from.map((channel, index) => Math.round(channel + (to[index] - channel) * ratio))
  return `#${channels.map((channel) => channel.toString(16).padStart(2, '0')).join('')}`
}

function BarChartView({ data, appearance, histogram }: { data: VisualizationData; appearance: ChartAppearance; histogram?: boolean }) {
  const rows = (histogram
    ? (data.bins ?? []).map((bin) => ({ label: bin.label, value: bin.count, start: bin.start, end: bin.end }))
    : (data.labels ?? []).map((label, index) => ({
      label,
      value: data.values?.[index] ?? 0,
      ...Object.fromEntries((data.series ?? []).map((series) => [series.name, series.values[index] ?? 0])),
    })))
    .filter((row) => !appearance.categoryFilter || row.label.toLocaleLowerCase().includes(appearance.categoryFilter.toLocaleLowerCase()))
    .slice(0, appearance.categoryLimit)
  if (!rows.length) return <ChartEmpty message="There are no valid values to plot for this configuration." />
  const angled = rows.some((row) => row.label.length > 10) || rows.length > 7
  const valueLabel = histogram ? 'Frequency' : data.aggregation === 'count' && !data.y_label ? 'Count' : data.y_label ?? 'Value'
  return (
    <div className={`recharts-canvas ${!histogram && appearance.showLegend && appearance.legendPosition === 'right' ? 'viz-has-legend-right' : ''}`}>
      <ResponsiveContainer width="100%" height={appearance.chartHeight}>
        <BarChart data={rows} barCategoryGap={`${appearance.barGap}%`} margin={{ top: 18, right: 18, left: 2, bottom: angled ? 55 : 18 }}>
          {appearance.showGrid && <CartesianGrid strokeDasharray="3 3" stroke={isDarkColor(appearance.backgroundColor) ? '#3d4540' : '#edf0ed'} vertical={false} />}
          <XAxis
            dataKey="label"
            interval={0}
            tick={axisTick(appearance)}
            tickFormatter={(value: string) => truncateLabel(value, angled ? 16 : 22)}
            angle={angled ? -24 : 0}
            textAnchor={angled ? 'end' : 'middle'}
            height={angled ? 68 : 42}
            label={appearance.showAxisLabels ? { value: appearance.xAxisLabel || data.x_label || 'Category', position: 'insideBottom', offset: -10, fill: axisLabelColor(appearance), fontSize: 10 } : undefined}
          />
          <YAxis tick={axisTick(appearance)} tickFormatter={(value: number) => formatCompactNumber(value)} width={64} label={appearance.showAxisLabels ? { value: appearance.yAxisLabel || valueLabel, angle: -90, position: 'insideLeft', fill: isDarkColor(appearance.backgroundColor) ? '#d6ddd8' : '#7d887f', fontSize: 10 } : undefined} />
          {appearance.showTooltip && <Tooltip
            cursor={{ fill: 'rgba(79, 143, 99, 0.08)' }}
            content={<ChartTooltip kind={histogram ? 'histogram' : 'bar'} yLabel={valueLabel} />}
          />}
          {(data.series?.length ? data.series : [{ name: valueLabel, values: rows.map((row) => row.value) }]).map((series, seriesIndex) => (
            <Bar key={series.name} dataKey={data.series?.length ? series.name : 'value'} name={series.name} stackId={data.series?.length && appearance.barLayout === 'stacked' ? 'combined' : undefined} fill={paletteColor(series.name, seriesIndex, appearance)} radius={[3, 3, 0, 0]} maxBarSize={58}>
              {rows.map((row, index) => <Cell key={`${series.name}-${row.label}`} fill={data.series?.length ? paletteColor(series.name, seriesIndex, appearance) : histogram ? (appearance.colorMode === 'single' ? appearance.singleColor : paletteColor(row.label, index, appearance)) : paletteColor(row.label, index, appearance)} stroke={appearance.barBorderColor} />)}
              {appearance.showDataLabels && <LabelList dataKey={data.series?.length ? series.name : 'value'} position="top" fill="#667269" fontSize={9} formatter={(value) => formatCompactNumber(Number(value))} />}
            </Bar>
          ))}
        </BarChart>
      </ResponsiveContainer>
      {appearance.showLegend && !histogram && (Boolean(data.series?.length) || appearance.colorMode !== 'single') && <div className={`viz-category-legend viz-legend-${appearance.legendPosition}`}>
        {(data.series?.length ? data.series.map((series) => series.name) : rows.map((row) => row.label)).map((label, index) => <span key={label}><i style={{ background: paletteColor(label, index, appearance) }}/>{label}</span>)}
      </div>}
    </div>
  )
}

function PieChartView({ data, appearance }: { data: VisualizationData; appearance: ChartAppearance }) {
  const rows = (data.labels ?? []).map((name, index) => ({
    name,
    value: data.values?.[index] ?? 0,
  })).filter((row) => !appearance.categoryFilter || row.name.toLocaleLowerCase().includes(appearance.categoryFilter.toLocaleLowerCase())).slice(0, appearance.categoryLimit)
  const total = rows.reduce((sum, row) => sum + row.value, 0)
  const plotted = rows.map((row) => ({ ...row, percentage: total ? row.value / total * 100 : 0 }))
  if (!plotted.length) return <ChartEmpty message="There are no valid categories to plot." />
  return (
    <div className="pie-chart-view">
      <ResponsiveContainer width="100%" height={appearance.chartHeight}>
        <PieChart margin={{ top: 14, right: 14, bottom: 12, left: 14 }}>
          <Pie
            data={plotted}
            dataKey="value"
            nameKey="name"
            cx="50%"
            cy="45%"
            innerRadius={`${appearance.donutSize}%`}
            outerRadius="68%"
            paddingAngle={2}
            label={appearance.showDataLabels ? renderPieLabel : false}
            labelLine={appearance.showDataLabels}
            stroke={appearance.barBorderColor}
            strokeWidth={2}
          >
            {plotted.map((row, index) => (
              <Cell key={row.name} fill={paletteColor(row.name, index, appearance)} />
            ))}
          </Pie>
          {appearance.showTooltip && <Tooltip content={<ChartTooltip kind="pie" />} />}
          {appearance.showLegend && <Legend verticalAlign={appearance.legendPosition === 'top' ? 'top' : 'bottom'} align={appearance.legendPosition === 'right' ? 'right' : 'center'} layout={appearance.legendPosition === 'right' ? 'vertical' : 'horizontal'} height={appearance.legendPosition === 'right' ? undefined : 48} iconType="circle" wrapperStyle={{ fontSize: 11, color: isDarkColor(appearance.backgroundColor) ? '#d6ddd8' : '#5f6b62' }} />}
        </PieChart>
      </ResponsiveContainer>
    </div>
  )
}

function ScatterChartView({ data, appearance }: { data: VisualizationData; appearance: ChartAppearance }) {
  const points = data.points ?? []
  const filteredPoints = points.filter((point) => !appearance.categoryFilter || (point.group ?? String(point.x)).toLocaleLowerCase().includes(appearance.categoryFilter.toLocaleLowerCase()))
  const groupNames = (data.groups ?? []).filter((group): group is string => typeof group === 'string').slice(0, appearance.categoryLimit)
  const limitedPoints = groupNames.length ? filteredPoints.filter((point) => point.group && groupNames.includes(point.group)) : filteredPoints
  if (!limitedPoints.length) return <ChartEmpty message="There are no valid X/Y pairs to plot with the current filter." />
  const groups: (string | null)[] = groupNames.length ? groupNames : [null]
  const pointSize = appearance.markerSize || data.point_size || 5
  const opacity = data.opacity ?? 0.75
  const numericColorValues = limitedPoints.map((point) => point.color_value).filter((value): value is number => typeof value === 'number' && Number.isFinite(value))
  const numericColorRange = numericColorValues.length ? [Math.min(...numericColorValues), Math.max(...numericColorValues)] as const : [0, 0] as const
  return (
    <div className="recharts-canvas">
      <ResponsiveContainer width="100%" height={appearance.chartHeight}>
        <ScatterChart margin={{ top: 18, right: 24, left: 2, bottom: 28 }}>
          {appearance.showGrid && <CartesianGrid strokeDasharray="3 3" stroke={isDarkColor(appearance.backgroundColor) ? '#3d4540' : '#edf0ed'} />}
          <XAxis
            type="number"
            dataKey="x"
            name={data.x_label}
            tick={axisTick(appearance)}
            tickFormatter={(value: number) => formatCompactNumber(value)}
            domain={['auto', 'auto']}
            label={appearance.showAxisLabels ? { value: appearance.xAxisLabel || data.x_label, position: 'insideBottom', offset: -12, fill: axisLabelColor(appearance), fontSize: 10 } : undefined}
          />
          <YAxis
            type="number"
            dataKey="y"
            name={data.y_label}
            tick={axisTick(appearance)}
            tickFormatter={(value: number) => formatCompactNumber(value)}
            domain={['auto', 'auto']}
            width={64}
            label={appearance.showAxisLabels ? { value: appearance.yAxisLabel || data.y_label, angle: -90, position: 'insideLeft', fill: axisLabelColor(appearance), fontSize: 10 } : undefined}
          />
          <ZAxis range={[pointSize * 9, pointSize * 9]} />
          {appearance.showTooltip && <Tooltip
            cursor={{ strokeDasharray: '3 3', stroke: '#b8c9bb' }}
            content={<ChartTooltip kind="scatter" xLabel={data.x_label} yLabel={data.y_label} colorLabel={data.color_label ?? undefined} />}
          />}
          {appearance.showLegend && groups.length > 1 && <Legend layout={appearance.legendPosition === 'right' ? 'vertical' : 'horizontal'} align={appearance.legendPosition === 'right' ? 'right' : 'center'} verticalAlign={appearance.legendPosition === 'bottom' ? 'bottom' : appearance.legendPosition === 'top' ? 'top' : 'middle'} height={appearance.legendPosition === 'right' ? undefined : 30} width={appearance.legendPosition === 'right' ? 90 : undefined} iconType="circle" wrapperStyle={{ fontSize: 11 }} />}
          {groups.map((group, index) => {
            const groupPoints = group === null ? limitedPoints : limitedPoints.filter((point) => point.group === group)
            return <Scatter
              key={group ?? 'all-points'}
              name={group ?? 'Points'}
              data={groupPoints}
              fill={group === null ? appearance.singleColor : paletteColor(group, index, appearance)}
              fillOpacity={opacity}
              stroke="none"
              isAnimationActive={false}
            >
              {data.color_label && groupPoints.map((point, pointIndex) => <Cell key={`${point.x}-${point.y}-${pointIndex}`} fill={typeof point.color_value === 'number' ? valueColor(point.color_value, ...numericColorRange, appearance) : '#9aa39c'} />)}
            </Scatter>
          })}
        </ScatterChart>
      </ResponsiveContainer>
      {data.color_label && numericColorValues.length > 0 && <div className="viz-value-legend"><span>{data.color_label}</span><i style={{ background: `linear-gradient(90deg, ${valueColor(numericColorRange[0], ...numericColorRange, appearance)}, ${valueColor(numericColorRange[1], ...numericColorRange, appearance)})` }}/><small>{formatCompactNumber(numericColorRange[0])} – {formatCompactNumber(numericColorRange[1])}</small></div>}
    </div>
  )
}

function LineChartView({ data, appearance }: { data: VisualizationData; appearance: ChartAppearance }) {
  const filteredPoints = (data.points ?? []).filter((point) => !appearance.categoryFilter || String(point.x).toLocaleLowerCase().includes(appearance.categoryFilter.toLocaleLowerCase()))
  const series = [...new Set(filteredPoints.map((point) => point.group).filter((group): group is string => Boolean(group)))].slice(0, appearance.categoryLimit)
  const points = series.length ? filteredPoints.filter((point) => point.group && series.includes(point.group)) : filteredPoints.slice(0, appearance.categoryLimit * 100)
  if (!points.length) return <ChartEmpty message="There are no valid points to connect." />
  const numericX = data.x_type === 'numerical'
  const chartRows = series.length
    ? Array.from(points.reduce((rows, point) => {
      const key = String(point.x)
      const row = rows.get(key) ?? { x: point.x }
      if (point.group) row[point.group] = point.y
      rows.set(key, row)
      return rows
    }, new Map<string, Record<string, number | string>>()).values())
    : points
  return (
    <div className="recharts-canvas">
      <ResponsiveContainer width="100%" height={appearance.chartHeight}>
        <LineChart data={chartRows} margin={{ top: 18, right: 24, left: 2, bottom: 28 }}>
          {appearance.showGrid && <CartesianGrid strokeDasharray="3 3" stroke={isDarkColor(appearance.backgroundColor) ? '#3d4540' : '#edf0ed'} vertical={false} />}
          <XAxis
            dataKey="x"
            type={numericX ? 'number' : 'category'}
            domain={numericX ? ['auto', 'auto'] : undefined}
            tick={axisTick(appearance)}
            tickFormatter={(value: number | string) => {
              if (typeof value === 'string' && value.includes('T')) return value.slice(0, 10)
              return formatAxisValue(value)
            }}
            label={appearance.showAxisLabels ? { value: appearance.xAxisLabel || data.x_label, position: 'insideBottom', offset: -12, fill: axisLabelColor(appearance), fontSize: 10 } : undefined}
          />
          <YAxis
            tick={axisTick(appearance)}
            tickFormatter={(value: number) => formatCompactNumber(value)}
            width={64}
            label={appearance.showAxisLabels ? { value: appearance.yAxisLabel || data.y_label, angle: -90, position: 'insideLeft', fill: axisLabelColor(appearance), fontSize: 10 } : undefined}
          />
          {appearance.showTooltip && <Tooltip content={<ChartTooltip kind="line" yLabel={data.y_label} />} />}
          {appearance.showLegend && series.length > 0 && <Legend layout={appearance.legendPosition === 'right' ? 'vertical' : 'horizontal'} align={appearance.legendPosition === 'right' ? 'right' : 'center'} verticalAlign={appearance.legendPosition === 'bottom' ? 'bottom' : appearance.legendPosition === 'top' ? 'top' : 'middle'} height={appearance.legendPosition === 'right' ? undefined : 30} width={appearance.legendPosition === 'right' ? 90 : undefined} iconType="line" wrapperStyle={{ fontSize: 11 }} />}
          {(series.length ? series : [data.y_label ?? 'Value']).map((name, index) => {
            const color = paletteColor(name, index, appearance)
            return <Line
              key={name}
              type="monotone"
              dataKey={series.length ? name : 'y'}
              name={name}
              stroke={color}
              strokeWidth={appearance.lineWidth}
              dot={appearance.showMarkers ? { r: appearance.markerSize, fill: color, strokeWidth: 0 } : false}
              activeDot={{ r: appearance.markerSize + 1 }}
            />
          })}
        </LineChart>
      </ResponsiveContainer>
    </div>
  )
}

function correlationColor(value: number | null) {
  if (value === null || Number.isNaN(value)) return { background: '#f3f5f2', color: '#9aa39c' }
  const strength = Math.min(1, Math.abs(value))
  if (value >= 0) {
    return {
      background: `rgba(63, 117, 76, ${0.12 + strength * 0.78})`,
      color: strength > 0.55 ? '#ffffff' : '#2f4d38',
    }
  }
  return {
    background: `rgba(169, 75, 67, ${0.10 + strength * 0.68})`,
    color: strength > 0.55 ? '#ffffff' : '#6f3630',
  }
}

function CorrelationHeatmap({ data }: { data: VisualizationData }) {
  const columns = data.columns ?? []
  const matrix = data.matrix ?? []
  const counts = data.counts ?? []
  if (columns.length < 2 || !matrix.length) return <ChartEmpty message="Select at least two numerical columns." />
  return (
    <div className="correlation-wrap">
      <div className="correlation-scale">
        <span>−1</span>
        <i />
        <span>0</span>
        <i />
        <span>+1</span>
        <small>{data.method === 'spearman' ? 'Spearman' : 'Pearson'} correlation</small>
      </div>
      <div
        className="correlation-grid"
        style={{ gridTemplateColumns: `minmax(112px, 1.3fr) repeat(${columns.length}, minmax(64px, 1fr))` }}
        role="table"
        aria-label={`${data.method ?? 'Pearson'} correlation heatmap`}
      >
        <span className="correlation-corner" aria-hidden="true" />
        {columns.map((column) => (
          <span className="correlation-col-label" key={`head-${column}`} title={column}>
            {truncateLabel(column, 14)}
          </span>
        ))}
        {columns.map((rowName, rowIndex) => (
          <Fragment key={`row-${rowName}`}>
            <span className="correlation-row-label" title={rowName}>{truncateLabel(rowName, 18)}</span>
            {columns.map((columnName, columnIndex) => {
              const value = matrix[rowIndex]?.[columnIndex] ?? null
              const sampleSize = counts[rowIndex]?.[columnIndex]
              const style = correlationColor(value)
              return (
                <span
                  className="correlation-cell"
                  key={`${rowName}-${columnName}`}
                  style={style}
                  title={`${rowName} × ${columnName}: ${value === null ? 'undefined' : value.toFixed(3)}${sampleSize === undefined ? '' : ` (n=${sampleSize})`}`}
                  role="cell"
                >
                  {value === null ? '—' : value.toFixed(2)}
                </span>
              )
            })}
          </Fragment>
        ))}
      </div>
      <p className="correlation-note">
        Values are pairwise {data.method === 'spearman' ? 'Spearman' : 'Pearson'} correlations. Missing values are excluded per column pair; constant columns are undefined.
      </p>
    </div>
  )
}

function BoxPlotView({ data }: { data: VisualizationData }) {
  const groups = (data.groups ?? []).filter(
    (group): group is VisualizationBoxGroup => typeof group !== 'string',
  )
  if (!groups.length) return <ChartEmpty message="There are no valid numerical values to summarize." />
  const allValues = groups.flatMap((group) => [group.lower_whisker, group.upper_whisker, ...group.outliers])
  let minimum = Math.min(...allValues)
  let maximum = Math.max(...allValues)
  if (minimum === maximum) {
    const padding = Math.abs(minimum) * 0.01 || 0.5
    minimum -= padding
    maximum += padding
  }
  const width = 760
  const height = 370
  const left = 66
  const right = 22
  const top = 30
  const bottom = 68
  const plotWidth = width - left - right
  const plotHeight = height - top - bottom
  const span = maximum - minimum
  const y = (value: number) => top + ((maximum - value) / span) * plotHeight
  const ticks = Array.from({ length: 5 }, (_, index) => minimum + (span * index) / 4)
  const slot = plotWidth / groups.length
  const boxWidth = Math.min(74, slot * 0.46)

  return (
    <div className="boxplot-chart">
      <div className="boxplot-meta">
        <span>Whiskers: 1.5 × IQR</span>
        <span>{groups.reduce((total, group) => total + group.outlier_count, 0)} outlier(s)</span>
      </div>
      <svg className="boxplot-svg" viewBox={`0 0 ${width} ${height}`} role="img" aria-label={`Box plot of ${data.feature ?? 'values'}`}>
        {ticks.map((tick) => (
          <Fragment key={tick}>
            <line x1={left} x2={left + plotWidth} y1={y(tick)} y2={y(tick)} stroke="#edf0ed" strokeWidth={1} />
            <text x={left - 10} y={y(tick) + 3} textAnchor="end" fill="#7d887f" fontSize={10}>
              {formatCompactNumber(tick)}
            </text>
          </Fragment>
        ))}
        <line x1={left} x2={left} y1={top} y2={top + plotHeight} stroke="#dce4dd" />
        <line x1={left} x2={left + plotWidth} y1={top + plotHeight} y2={top + plotHeight} stroke="#dce4dd" />
        <text x={left - 52} y={top - 12} fill="#7d887f" fontSize={10}>{data.feature}</text>
        {groups.map((group, index) => {
          const center = left + slot * (index + 0.5)
          const whiskerTop = y(group.upper_whisker)
          const whiskerBottom = y(group.lower_whisker)
          const boxTop = y(group.q3)
          const boxBottom = y(group.q1)
          const tooltip = `${group.label}: n=${group.count}, median=${formatNumber(group.median)}, Q1=${formatNumber(group.q1)}, Q3=${formatNumber(group.q3)}`
          return (
            <g key={group.label}>
              <title>{tooltip}</title>
              <line x1={center} x2={center} y1={whiskerTop} y2={whiskerBottom} stroke="#6f9b7a" strokeWidth={1.5} />
              <line x1={center - boxWidth * 0.22} x2={center + boxWidth * 0.22} y1={whiskerTop} y2={whiskerTop} stroke="#6f9b7a" strokeWidth={1.5} />
              <line x1={center - boxWidth * 0.22} x2={center + boxWidth * 0.22} y1={whiskerBottom} y2={whiskerBottom} stroke="#6f9b7a" strokeWidth={1.5} />
              <rect x={center - boxWidth / 2} y={boxTop} width={boxWidth} height={Math.max(2, boxBottom - boxTop)} rx={4} fill="#e5f0e7" stroke="#6f9b7a" strokeWidth={1.4} />
              <line x1={center - boxWidth / 2} x2={center + boxWidth / 2} y1={y(group.median)} y2={y(group.median)} stroke="#3f7450" strokeWidth={2.2} />
              {group.outliers.map((outlier, outlierIndex) => (
                <circle key={`${group.label}-outlier-${outlierIndex}`} cx={center} cy={y(outlier)} r={2.4} fill="#b8695c" stroke="#fff" strokeWidth={0.8} />
              ))}
              <text x={center} y={height - 38} textAnchor="middle" fill="#68766c" fontSize={10}>
                {truncateLabel(group.label, 14)}
              </text>
              <text x={center} y={height - 22} textAnchor="middle" fill="#9aa39c" fontSize={8}>
                n={group.count}
              </text>
            </g>
          )
        })}
      </svg>
    </div>
  )
}

export function ChartRenderer({ result, appearance }: { result: VisualizationResult; appearance: ChartAppearance }) {
  const chart = result.chart_type === 'bar' ? <BarChartView data={result.data} appearance={appearance} />
    : result.chart_type === 'pie' ? <PieChartView data={result.data} appearance={appearance} />
      : result.chart_type === 'histogram' ? <BarChartView data={result.data} appearance={appearance} histogram />
        : result.chart_type === 'scatter' ? <ScatterChartView data={result.data} appearance={appearance} />
          : result.chart_type === 'line' ? <LineChartView data={result.data} appearance={appearance} />
            : result.chart_type === 'box' ? <BoxPlotView data={result.data} /> : <CorrelationHeatmap data={result.data} />
  return <div className="chart-render-stage" data-theme={isDarkColor(appearance.backgroundColor) ? 'dark' : 'light'} style={{ backgroundColor: appearance.backgroundColor, minHeight: appearance.chartHeight + 40 }}>{chart}</div>
}
