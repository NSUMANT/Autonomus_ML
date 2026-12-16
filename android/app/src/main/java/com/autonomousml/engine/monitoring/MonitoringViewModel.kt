package com.autonomousml.engine.monitoring

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.autonomousml.engine.data.remote.ApiException
import com.autonomousml.engine.data.remote.CandidateComparisonDto
import com.autonomousml.engine.data.remote.DriftReportDto
import com.autonomousml.engine.data.remote.MonitoringJobDto
import com.autonomousml.engine.data.remote.MonitoringRepository
import com.autonomousml.engine.data.remote.ModelPredictionSchemaDto
import com.autonomousml.engine.data.remote.PredictionResponseDto
import com.autonomousml.engine.data.remote.OperationalEventDto
import com.autonomousml.engine.data.remote.PreprocessingJobDto
import com.autonomousml.engine.data.remote.RetrainingRequestDto
import com.autonomousml.engine.data.remote.SavedModelDto
import com.autonomousml.engine.data.remote.TrainingAlgorithmsDto
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock

data class MonitoringUiState(
    val jobs: List<MonitoringJobDto> = emptyList(),
    val preprocessingJobs: List<PreprocessingJobDto> = emptyList(),
    val models: List<SavedModelDto> = emptyList(),
    val datasets: List<com.autonomousml.engine.data.remote.DatasetDto> = emptyList(),
    val algorithms: TrainingAlgorithmsDto = TrainingAlgorithmsDto(),
    val notifications: List<OperationalEventDto> = emptyList(),
    val activity: List<OperationalEventDto> = emptyList(),
    val driftReports: List<DriftReportDto> = emptyList(),
    val comparisons: Map<String, CandidateComparisonDto> = emptyMap(),
    val predictionSchema: ModelPredictionSchemaDto? = null,
    val predictionResult: PredictionResponseDto? = null,
    val isLoading: Boolean = false,
    val isRefreshing: Boolean = false,
    val loaded: Boolean = false,
    val error: String? = null,
    val partialErrors: List<String> = emptyList(),
    val actionError: String? = null,
    val message: String? = null,
    val activeAction: String? = null,
    val sessionExpired: Boolean = false,
    val apiConnected: Boolean? = null,
) {
    val activeJobCount: Int get() = jobs.count { it.status.lowercase() in setOf("queued", "pending", "running", "cancelling") }
    val completedJobCount: Int get() = jobs.count { it.status.lowercase() == "completed" } + preprocessingJobs.count { it.status.lowercase() == "completed" }
    val failedJobCount: Int get() = jobs.count { it.status.lowercase() in setOf("failed", "partially_completed") } + preprocessingJobs.count { it.status.lowercase() == "failed" }
    val activePreprocessingJobCount: Int get() = preprocessingJobs.count { it.status.lowercase() in setOf("queued", "pending", "running") }
    val unreadCount: Int get() = notifications.count { !it.isRead }
    val clearableJobCount: Int get() = jobs.count { it.status.lowercase() in setOf("completed", "partially_completed", "failed", "cancelled") }
}

fun displayJobStatus(status: String): String = when (status.lowercase()) {
    "queued" -> "Queued"
    "pending" -> "Pending"
    "running" -> "Running"
    "completed" -> "Completed"
    "partially_completed" -> "Partially completed"
    "failed" -> "Failed"
    "cancelled", "canceled" -> "Cancelled"
    else -> status.replace('_', ' ').replaceFirstChar { it.uppercase() }
}

class MonitoringViewModel(private val repository: MonitoringRepository = MonitoringRepository()) : ViewModel() {
    private val _state = MutableStateFlow(MonitoringUiState())
    val state: StateFlow<MonitoringUiState> = _state.asStateFlow()
    private val refreshMutex = Mutex()
    private var pollingJob: Job? = null
    private var activeToken: String? = null

    fun startPolling(token: String, intervalMillis: Long = 5_000L) {
        if (activeToken != token) {
            pollingJob?.cancel()
            activeToken = token
            _state.value = MonitoringUiState()
        }
        if (pollingJob?.isActive == true) return
        pollingJob = viewModelScope.launch {
            refreshNow(token)
            while (true) {
                delay(intervalMillis)
                refreshNow(token)
            }
        }
    }

    fun stopPolling() {
        pollingJob?.cancel()
        pollingJob = null
    }

    fun refresh(token: String) {
        viewModelScope.launch { refreshNow(token) }
    }

    private suspend fun refreshNow(token: String) {
        if (!refreshMutex.tryLock()) return
        try {
            val initial = !_state.value.loaded
            _state.update { it.copy(isLoading = initial, isRefreshing = !initial, error = null) }
            val snapshot = repository.load(token)
            val dataPresent = snapshot.jobs != null || snapshot.preprocessingJobs != null || snapshot.models != null ||
                snapshot.datasets != null || snapshot.notifications != null || snapshot.activity != null || snapshot.driftReports != null
            _state.update { old ->
                old.copy(
                    jobs = snapshot.jobs?.items ?: old.jobs,
                    preprocessingJobs = snapshot.preprocessingJobs?.items ?: old.preprocessingJobs,
                    models = snapshot.models?.items ?: old.models,
                    datasets = snapshot.datasets?.items ?: old.datasets,
                    algorithms = snapshot.algorithms ?: old.algorithms,
                    notifications = snapshot.notifications?.items ?: old.notifications,
                    activity = snapshot.activity?.items ?: old.activity,
                    driftReports = snapshot.driftReports?.items ?: old.driftReports,
                    isLoading = false,
                    isRefreshing = false,
                    loaded = old.loaded || dataPresent,
                    error = if (!dataPresent && snapshot.errors.isNotEmpty()) snapshot.errors.joinToString("\n") else null,
                    partialErrors = snapshot.errors,
                    sessionExpired = snapshot.sessionExpired,
                    apiConnected = snapshot.errors.size < 8,
                )
            }
        } catch (error: CancellationException) {
            throw error
        } catch (error: Exception) {
            _state.update { it.copy(isLoading = false, isRefreshing = false, error = error.message ?: "Monitoring data could not be loaded.") }
        } finally {
            refreshMutex.unlock()
        }
    }

    fun startRetraining(token: String, model: SavedModelDto, request: RetrainingRequestDto) = action("retraining") {
        val job = repository.retrain(token, model.id, request)
        _state.update { it.copy(message = "Retraining job ${job.id.take(8)} was created. Candidates will be ready for review when it completes; no new version exists until you save one.") }
        refreshNow(token)
    }

    fun requestRetraining(token: String, model: SavedModelDto) {
        val latest = model.versions.maxByOrNull { it.versionNumber }
        val candidates = latest?.algorithm?.let(::listOf).orEmpty()
        if (candidates.isEmpty()) {
            _state.update { it.copy(actionError = "This model has no recorded algorithm to retrain.") }
            return
        }
        startRetraining(token, model, RetrainingRequestDto(candidates, testSize = 0.2, randomState = 42,
            preprocessingEnabled = false))
    }

    fun saveCandidate(token: String, job: MonitoringJobDto, candidateId: String) = action("save:$candidateId") {
        val model = _state.value.models.firstOrNull { it.id == job.sourceModelId }
            ?: throw IllegalStateException("The original saved model is no longer available.")
        val saved = repository.saveCandidate(token, candidateId, model.name, model.id)
        val version = saved.versions.maxByOrNull { it.versionNumber }?.versionNumber
        _state.update { state ->
            val updated = state.models.filterNot { it.id == saved.id } + saved
            state.copy(models = updated, message = "${saved.name} has been saved as model version v${version ?: "?"}.")
        }
        refreshNow(token)
    }

    fun assessDrift(token: String, modelId: String, datasetId: String) = action("drift") {
        val report = repository.assessDrift(token, modelId, datasetId)
        _state.update { state ->
            val updated = listOf(report) + state.driftReports.filterNot { it.id == report.id }
            val message = report.result.compatibility?.message?.takeIf { report.status == "assessment_failed" }
                ?: "Drift assessment: ${displayJobStatus(report.status)}."
            state.copy(driftReports = updated, message = message)
        }
        refreshNow(token)
    }

    fun clearJobs(token: String) = action("clear_jobs") {
        val result = repository.clearJobHistory(token)
        _state.update { it.copy(message = "${result.clearedCount} terminal job(s) cleared from Monitoring." +
            if (result.activeCount > 0) " ${result.activeCount} active job(s) remain visible until they finish or are cancelled." else "") }
        refreshNow(token)
    }

    fun clearNotifications(token: String) = action("clear_notifications") {
        val result = repository.clearNotifications(token)
        _state.update { it.copy(notifications = emptyList(), message = "${result.clearedCount} notification(s) cleared.") }
        refreshNow(token)
    }

    fun clearNotification(token: String, eventId: String) = action("clear_notification:$eventId") {
        repository.clearNotification(token, eventId)
        _state.update { state -> state.copy(notifications = state.notifications.filterNot { it.id == eventId }, message = "Notification cleared.") }
    }

    fun markRead(token: String, eventId: String) = action("read:$eventId") {
        val updated = repository.markRead(token, eventId)
        _state.update { state -> state.copy(notifications = state.notifications.map { if (it.id == eventId) updated else it }) }
    }

    fun clearActivity(token: String) = action("clear_activity") {
        val result = repository.clearActivity(token)
        _state.update { it.copy(activity = emptyList(), message = "${result.clearedCount} activity record(s) cleared.") }
        refreshNow(token)
    }

    fun cancelJob(token: String, jobId: String) = action("cancel:$jobId") {
        repository.cancelJob(token, jobId)
        _state.update { it.copy(message = "Cancellation requested for job ${jobId.take(8)}.") }
        refreshNow(token)
    }

    fun compareJob(token: String, jobId: String) = action("compare:$jobId") {
        val comparison = repository.compareJob(token, jobId)
        _state.update { it.copy(comparisons = it.comparisons + (jobId to comparison)) }
    }

    fun openPrediction(token: String, modelId: String) = action("prediction-schema") {
        _state.update { it.copy(predictionSchema = null, predictionResult = null) }
        val schema = repository.predictionSchema(token, modelId)
        _state.update { it.copy(predictionSchema = schema) }
    }

    fun runPrediction(token: String, modelId: String, row: Map<String, Any>) = action("prediction") {
        val result = repository.predict(token, modelId, row)
        _state.update { it.copy(predictionResult = result) }
    }

    fun closePrediction() = _state.update { it.copy(predictionSchema = null, predictionResult = null, actionError = null) }

    private fun action(actionName: String, block: suspend () -> Unit) {
        if (_state.value.activeAction != null) return
        viewModelScope.launch {
            _state.update { it.copy(activeAction = actionName, actionError = null, message = null) }
            try {
                block()
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                _state.update {
                    it.copy(actionError = error.message ?: "The requested operation failed.",
                        sessionExpired = error is ApiException && error.statusCode == 401)
                }
            } finally {
                _state.update { it.copy(activeAction = null) }
            }
        }
    }

    fun dismissMessage() = _state.update { it.copy(message = null, actionError = null) }

    fun clear() {
        stopPolling()
        activeToken = null
        _state.value = MonitoringUiState()
    }
}
