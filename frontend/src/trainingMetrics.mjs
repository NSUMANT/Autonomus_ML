export function metricValue(metrics, key) {
  const value = metrics?.[key]
  return typeof value === 'number' && Number.isFinite(value) ? value : null
}

export function formatMetric(value, unit = 'number') {
  if (typeof value !== 'number' || !Number.isFinite(value)) return 'N/A'
  if (unit === 'percent') return `${(value * 100).toFixed(1)}%`
  if (unit === 'seconds') return `${value.toFixed(2)} s`
  return Number(value.toPrecision(5)).toString()
}

export function candidateMetricFields(problemType) {
  return problemType.toLowerCase() === 'classification'
    ? [['Accuracy', 'accuracy'], ['Precision', 'precision'], ['Recall', 'recall'], ['F1 score', 'f1']]
    : [['MAE', 'mae'], ['MSE', 'mse'], ['RMSE', 'rmse'], ['R² score', 'r2']]
}
