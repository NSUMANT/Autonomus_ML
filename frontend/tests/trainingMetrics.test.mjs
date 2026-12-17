import test from 'node:test'
import assert from 'node:assert/strict'
import { candidateMetricFields, formatMetric, metricValue } from '../src/trainingMetrics.mjs'

test('classification results select only compact classification metrics', () => {
  assert.deepEqual(candidateMetricFields('classification'), [
    ['Accuracy', 'accuracy'], ['Precision', 'precision'], ['Recall', 'recall'], ['F1 score', 'f1'],
  ])
})

test('regression results select applicable regression metrics', () => {
  assert.deepEqual(candidateMetricFields('regression'), [
    ['MAE', 'mae'], ['MSE', 'mse'], ['RMSE', 'rmse'], ['R² score', 'r2'],
  ])
})

test('missing, invalid, and non-finite values render N/A', () => {
  assert.equal(metricValue({ accuracy: null }, 'accuracy'), null)
  assert.equal(metricValue({ accuracy: '0.9' }, 'accuracy'), null)
  assert.equal(metricValue({ accuracy: Number.NaN }, 'accuracy'), null)
  assert.equal(formatMetric(metricValue({ accuracy: Number.POSITIVE_INFINITY }, 'accuracy'), 'percent'), 'N/A')
  assert.equal(formatMetric(null), 'N/A')
})

test('metrics use compact precision and classification percentages', () => {
  assert.equal(formatMetric(0.913456, 'percent'), '91.3%')
  assert.equal(formatMetric(0.20000000298023224), '0.2')
  assert.equal(formatMetric(1.234567), '1.2346')
  assert.equal(formatMetric(12.345, 'seconds'), '12.35 s')
})
