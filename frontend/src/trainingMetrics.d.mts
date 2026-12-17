export function metricValue(metrics: Record<string, unknown>, key: string): number | null
export function formatMetric(value: unknown, unit?: 'percent' | 'seconds' | 'number'): string
export function candidateMetricFields(problemType: string): [string, string][]
