import { Fragment } from 'react'
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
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
import { COLOR_PALETTE, formatAxisValue, formatCompactNumber, formatNumber, truncateLabel } from './visualization'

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
}: {
  active?: boolean
  payload?: TooltipItem[]
  label?: string | number
  kind?: 'bar' | 'histogram' | 'scatter' | 'line' | 'pie'
  xLabel?: string
  yLabel?: string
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

function axisTick() {
  return { fill: '#7d887f', fontSize: 10 }
}

function renderPieLabel(props: { percent?: number }) {
  return `${((props.percent ?? 0) * 100).toFixed(1)}%`
}

function BarChartView({ data, histogram }: { data: VisualizationData; histogram?: boolean }) {
  const rows = histogram
    ? (data.bins ?? []).map((bin) => ({ label: bin.label, value: bin.count, start: bin.start, end: bin.end }))
    : (data.labels ?? []).map((label, index) => ({ label, value: data.values?.[index] ?? 0 }))
  if (!rows.length) return <ChartEmpty message="There are no valid values to plot for this configuration." />
  const angled = rows.some((row) => row.label.length > 10) || rows.length > 7
  const valueLabel = histogram ? 'Frequency' : data.aggregation === 'count' && !data.y_label ? 'Count' : data.y_label ?? 'Value'
  return (
    <div className="recharts-canvas">
      <ResponsiveContainer width="100%" height={370}>
        <BarChart data={rows} margin={{ top: 18, right: 18, left: 2, bottom: angled ? 55 : 18 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#edf0ed" vertical={false} />
          <XAxis
            dataKey="label"
            interval={0}
            tick={axisTick()}
            tickFormatter={(value: string) => truncateLabel(value, angled ? 16 : 22)}
            angle={angled ? -24 : 0}
            textAnchor={angled ? 'end' : 'middle'}
            height={angled ? 68 : 42}
          />
          <YAxis tick={axisTick()} tickFormatter={(value: number) => formatCompactNumber(value)} width={64} />
          <Tooltip
            cursor={{ fill: 'rgba(79, 143, 99, 0.08)' }}
            content={<ChartTooltip kind={histogram ? 'histogram' : 'bar'} yLabel={valueLabel} />}
          />
          <Bar dataKey="value" name={valueLabel} fill="#5f9870" radius={[4, 4, 0, 0]} maxBarSize={58} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  )
}

function PieChartView({ data }: { data: VisualizationData }) {
  const rows = (data.labels ?? []).map((name, index) => ({
    name,
    value: data.values?.[index] ?? 0,
    percentage: data.percentages?.[index] ?? 0,
  }))
  if (!rows.length) return <ChartEmpty message="There are no valid categories to plot." />
  return (
    <div className="pie-chart-view">
      <ResponsiveContainer width="100%" height={370}>
        <PieChart margin={{ top: 14, right: 14, bottom: 12, left: 14 }}>
          <Pie
            data={rows}
            dataKey="value"
            nameKey="name"
            cx="50%"
            cy="45%"
            innerRadius="34%"
            outerRadius="68%"
            paddingAngle={2}
            label={renderPieLabel}
            labelLine={false}
            stroke="#fff"
            strokeWidth={2}
          >
            {rows.map((row, index) => (
              <Cell key={`${row.name}-${index}`} fill={COLOR_PALETTE[index % COLOR_PALETTE.length]} />
            ))}
          </Pie>
          <Tooltip content={<ChartTooltip kind="pie" />} />
          <Legend verticalAlign="bottom" height={48} iconType="circle" wrapperStyle={{ fontSize: 11, color: '#5f6b62' }} />
        </PieChart>
      </ResponsiveContainer>
    </div>
  )
}

function ScatterChartView({ data }: { data: VisualizationData }) {
  const points = data.points ?? []
  if (!points.length) return <ChartEmpty message="There are no valid X/Y pairs to plot." />
  const groupNames = (data.groups ?? []).filter((group): group is string => typeof group === 'string')
  const groups: (string | null)[] = groupNames.length ? groupNames : [null]
  const pointSize = data.point_size ?? 5
  const opacity = data.opacity ?? 0.75
  return (
    <div className="recharts-canvas">
      <ResponsiveContainer width="100%" height={370}>
        <ScatterChart margin={{ top: 18, right: 24, left: 2, bottom: 28 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#edf0ed" />
          <XAxis
            type="number"
            dataKey="x"
            name={data.x_label}
            tick={axisTick()}
            tickFormatter={(value: number) => formatCompactNumber(value)}
            domain={['auto', 'auto']}
            label={{ value: data.x_label, position: 'insideBottom', offset: -12, fill: '#7d887f', fontSize: 10 }}
          />
          <YAxis
            type="number"
            dataKey="y"
            name={data.y_label}
            tick={axisTick()}
            tickFormatter={(value: number) => formatCompactNumber(value)}
            domain={['auto', 'auto']}
            width={64}
            label={{ value: data.y_label, angle: -90, position: 'insideLeft', fill: '#7d887f', fontSize: 10 }}
          />
          <ZAxis range={[pointSize * 9, pointSize * 9]} />
          <Tooltip
            cursor={{ strokeDasharray: '3 3', stroke: '#b8c9bb' }}
            content={<ChartTooltip kind="scatter" xLabel={data.x_label} yLabel={data.y_label} />}
          />
          {groups.length > 1 && <Legend verticalAlign="top" height={30} iconType="circle" wrapperStyle={{ fontSize: 11 }} />}
          {groups.map((group, index) => (
            <Scatter
              key={group ?? 'all-points'}
              name={group ?? 'Points'}
              data={group === null ? points : points.filter((point) => point.group === group)}
              fill={COLOR_PALETTE[index % COLOR_PALETTE.length]}
              fillOpacity={opacity}
              stroke="none"
              isAnimationActive={false}
            />
          ))}
        </ScatterChart>
      </ResponsiveContainer>
    </div>
  )
}

function LineChartView({ data }: { data: VisualizationData }) {
  const points = data.points ?? []
  if (!points.length) return <ChartEmpty message="There are no valid points to connect." />
  const numericX = data.x_type === 'numerical'
  return (
    <div className="recharts-canvas">
      <ResponsiveContainer width="100%" height={370}>
        <LineChart data={points} margin={{ top: 18, right: 24, left: 2, bottom: 28 }}>
          <CartesianGrid strokeDasharray="3 3" stroke="#edf0ed" vertical={false} />
          <XAxis
            dataKey="x"
            type={numericX ? 'number' : 'category'}
            domain={numericX ? ['auto', 'auto'] : undefined}
            tick={axisTick()}
            tickFormatter={(value: number | string) => {
              if (typeof value === 'string' && value.includes('T')) return value.slice(0, 10)
              return formatAxisValue(value)
            }}
            label={{ value: data.x_label, position: 'insideBottom', offset: -12, fill: '#7d887f', fontSize: 10 }}
          />
          <YAxis
            tick={axisTick()}
            tickFormatter={(value: number) => formatCompactNumber(value)}
            width={64}
            label={{ value: data.y_label, angle: -90, position: 'insideLeft', fill: '#7d887f', fontSize: 10 }}
          />
          <Tooltip content={<ChartTooltip kind="line" yLabel={data.y_label} />} />
          <Line
            type="monotone"
            dataKey="y"
            name={data.y_label ?? 'Value'}
            stroke="#4f8f63"
            strokeWidth={2.5}
            dot={points.length <= 60 ? { r: 2.5, fill: '#4f8f63', strokeWidth: 0 } : false}
            activeDot={{ r: 4 }}
          />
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

export function ChartRenderer({ result }: { result: VisualizationResult }) {
  if (result.chart_type === 'bar') return <BarChartView data={result.data} />
  if (result.chart_type === 'pie') return <PieChartView data={result.data} />
  if (result.chart_type === 'histogram') return <BarChartView data={result.data} histogram />
  if (result.chart_type === 'scatter') return <ScatterChartView data={result.data} />
  if (result.chart_type === 'line') return <LineChartView data={result.data} />
  if (result.chart_type === 'box') return <BoxPlotView data={result.data} />
  return <CorrelationHeatmap data={result.data} />
}
