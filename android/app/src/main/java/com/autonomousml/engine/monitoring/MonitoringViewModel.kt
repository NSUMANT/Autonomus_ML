package com.autonomousml.engine.monitoring

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.autonomousml.engine.data.remote.ApiException
import com.autonomousml.engine.data.remote.MonitoringJobDto
import com.autonomousml.engine.data.remote.MonitoringRepository
import com.autonomousml.engine.data.remote.ModelPredictionSchemaDto
import com.autonomousml.engine.data.remote.PredictionResponseDto
import com.autonomousml.engine.data.remote.OperationalEventDto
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
import java.util.concurrent.atomic.AtomicBoolean

data class MonitoringUiState(
    val jobs: List<MonitoringJobDto> = emptyList(),
    val models: List<SavedModelDto> = emptyList(),
    val datasets: List<com.autonomousml.engine.data.remote.DatasetDto> = emptyList(),
    val algorithms: TrainingAlgorithmsDto = TrainingAlgorithmsDto(),
    val notifications: List<OperationalEventDto> = emptyList(),
    val predictionSchema: ModelPredictionSchemaDto? = null,
    val predictionResult: PredictionResponseDto? = null,
    val isLoading: Boolean = false,
    val isRefreshing: Boolean = false,
    val modelsRefreshing: Boolean = false,
    val modelsError: String? = null,
    val loaded: Boolean = false,
    val error: String? = null,
    val partialErrors: List<String> = emptyList(),
    val actionError: String? = null,
    val message: String? = null,
    val activeAction: String? = null,
    val sessionExpired: Boolean = false,
    val apiConnected: Boolean? = null,
    val focusedJobId: String? = null,
) {
    val activeJobCount: Int get() = jobs.count { isActiveTrainingStatus(it.status) }
    val completedJobCount: Int get() = jobs.count { it.status.lowercase() in setOf("completed", "partially_completed") }
    val failedJobCount: Int get() = jobs.count { it.status.lowercase() == "failed" }
    val unreadCount: Int get() = notifications.count { !it.isRead }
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

fun isActiveTrainingStatus(status: String): Boolean = status.trim().lowercase() in setOf("queued", "pending", "running", "cancelling")
fun isTerminalTrainingStatus(status: String): Boolean = status.trim().lowercase() in setOf("completed", "partially_completed", "failed", "cancelled", "canceled")

class MonitoringViewModel(private val repository: MonitoringRepository = MonitoringRepository()) : ViewModel() {
    private val _state = MutableStateFlow(MonitoringUiState())
    val state: StateFlow<MonitoringUiState> = _state.asStateFlow()
    private val refreshMutex = Mutex()
    private var pollingJob: Job? = null
    private var activeToken: String? = null
    private var refreshGeneration = 0L
    private var jobsRequestGeneration = 0L
    private var modelsRequestGeneration = 0L
    private var notificationsRequestGeneration = 0L
    private val actionLock = AtomicBoolean(false)
    private val modelsRefreshLock = AtomicBoolean(false)

    fun startPolling(token: String, intervalMillis: Long = 5_000L) {
        if (activeToken != token) {
            pollingJob?.cancel()
            activeToken = token
            _state.value = MonitoringUiState()
            jobsRequestGeneration += 1
        }
        if (pollingJob?.isActive == true) return
        pollingJob = viewModelScope.launch {
            refreshNow(token)
            while (true) {
                val interval = if (_state.value.activeJobCount > 0) intervalMillis else maxOf(intervalMillis, 30_000L)
                delay(interval)
                refreshNow(token)
            }
        }
    }

    fun stopPolling() {
        pollingJob?.cancel()
        pollingJob = null
    }

    fun refresh(token: String) {
        if (activeToken != token) {
            activeToken = token
            refreshGeneration += 1
            jobsRequestGeneration += 1
            _state.value = MonitoringUiState()
        }
        viewModelScope.launch { refreshNow(token) }
    }

    fun refreshModels(token: String) {
        if (activeToken != token) {
            activeToken = token
            refreshGeneration += 1
            _state.value = MonitoringUiState()
        }
        if (!modelsRefreshLock.compareAndSet(false, true)) return
        val generation = refreshGeneration
        val modelGeneration = ++modelsRequestGeneration
        _state.update { it.copy(modelsRefreshing = true, modelsError = null) }
        viewModelScope.launch {
            try {
                val response = repository.fetchModels(token)
                if (generation == refreshGeneration && token == activeToken && modelGeneration == modelsRequestGeneration) {
                    _state.update { it.copy(models = sortModels(response.items), modelsRefreshing = false, modelsError = null) }
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                if (generation == refreshGeneration && token == activeToken && modelGeneration == modelsRequestGeneration) _state.update { it.copy(modelsRefreshing = false, modelsError = error.message ?: "Saved models could not be refreshed.") }
            } finally {
                modelsRefreshLock.set(false)
                if (_state.value.modelsRefreshing) _state.update { it.copy(modelsRefreshing = false) }
            }
        }
    }

    private fun sortModels(models: List<SavedModelDto>) = models.distinctBy { it.id }
        .sortedByDescending { model -> model.versions.maxOfOrNull { it.createdAt } ?: model.createdAt }

    fun focusJob(jobId: String?) { _state.update { it.copy(focusedJobId = jobId) } }

    private suspend fun refreshNow(token: String) {
        if (!refreshMutex.tryLock()) return
        val generation = refreshGeneration
        val jobsGeneration = ++jobsRequestGeneration
        val modelGeneration = ++modelsRequestGeneration
        val notificationsGeneration = ++notificationsRequestGeneration
        try {
            val initial = !_state.value.loaded
            _state.update { it.copy(isLoading = initial, isRefreshing = !initial, error = null) }
            val snapshot = repository.load(token)
            if (generation != refreshGeneration || token != activeToken) return
            val dataPresent = snapshot.jobs != null || snapshot.models != null || snapshot.datasets != null || snapshot.notifications != null
            _state.update { old ->
                old.copy(
                    jobs = snapshot.jobs?.items?.takeIf { jobsGeneration == jobsRequestGeneration } ?: old.jobs,
                    models = snapshot.models?.items?.takeIf { modelGeneration == modelsRequestGeneration }?.let(::sortModels) ?: old.models,
                    datasets = snapshot.datasets?.items ?: old.datasets,
                    algorithms = snapshot.algorithms ?: old.algorithms,
                    notifications = snapshot.notifications?.items?.takeIf { notificationsGeneration == notificationsRequestGeneration } ?: old.notifications,
                    isLoading = false,
                    isRefreshing = false,
                    loaded = old.loaded || dataPresent,
                    error = if (!dataPresent && snapshot.errors.isNotEmpty()) snapshot.errors.joinToString("\n") else null,
                    partialErrors = snapshot.errors,
                    sessionExpired = snapshot.sessionExpired,
                    apiConnected = when {
                        dataPresent -> true
                        snapshot.errors.isNotEmpty() -> false
                        else -> old.apiConnected
                    },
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

    fun markRead(token: String, eventId: String) = action("read:$eventId") {
        notificationsRequestGeneration += 1
        val updated = repository.markRead(token, eventId)
        _state.update { state -> state.copy(notifications = state.notifications.map { if (it.id == eventId) updated else it }) }
    }

    fun markAllRead(token: String) = action("read-all") {
        notificationsRequestGeneration += 1
        repository.markAllRead(token)
        _state.update { state -> state.copy(notifications = state.notifications.map { it.copy(isRead = true) }) }
    }

    fun clearNotification(token: String, eventId: String) = action("clear:$eventId") {
        notificationsRequestGeneration += 1
        repository.clearNotification(token, eventId)
        _state.update { state -> state.copy(notifications = state.notifications.filterNot { it.id == eventId }) }
    }

    fun clearNotifications(token: String) = action("clear-all") {
        notificationsRequestGeneration += 1
        repository.clearNotifications(token)
        _state.update { it.copy(notifications = emptyList()) }
    }

    fun clearTrainingHistory(token: String) = action("clear-training-history") {
        val result = repository.clearAndroidTrainingHistory(token)
        val clearedIds = result.clearedJobIds.toSet()
        jobsRequestGeneration += 1
        _state.update { current ->
            current.copy(
                jobs = current.jobs.filterNot { it.id in clearedIds },
                message = if (result.clearedCount > 0) "Training history cleared." else "No completed training sessions to clear.",
            )
        }
    }

    fun saveCandidate(token: String, candidateId: String, name: String) = action("save:$candidateId") {
        modelsRequestGeneration += 1
        try {
            val saved = repository.saveCandidate(token, candidateId, name.trim())
            _state.update { state -> state.copy(models = sortModels(state.models.filterNot { it.id == saved.id } + saved), message = "${saved.name} was saved to Models.") }
            runCatching { repository.fetchModels(token) }.getOrNull()?.let { list ->
                _state.update { it.copy(models = sortModels(list.items)) }
            }
        } catch (error: ApiException) {
            if (error.statusCode != 409) throw error
            val list = repository.fetchModels(token)
            val candidateIsSaved = list.items.any { model -> model.versions.any { it.experimentId == candidateId } }
            _state.update { current -> current.copy(models = sortModels(list.items), message = if (candidateIsSaved) "This candidate was already saved. Models has been refreshed." else null, actionError = if (candidateIsSaved) null else error.message) }
        }
    }

    fun cancelJob(token: String, jobId: String) = action("cancel:$jobId") {
        val confirmed = repository.cancelJob(token, jobId)
        refreshGeneration += 1
        _state.update { state -> state.copy(jobs = state.jobs.map { if (it.id == jobId) confirmed else it }, message = "Cancellation requested. Waiting for backend confirmation.") }
        refreshNow(token)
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
        if (!actionLock.compareAndSet(false, true)) {
            _state.update { it.copy(actionError = "This request is already being submitted. Please wait for it to finish.") }
            return
        }
        viewModelScope.launch {
            _state.update { it.copy(activeAction = actionName, actionError = null, message = null) }
            try {
                block()
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                _state.update {
                    val apiError = error as? ApiException
                    val message = if (apiError?.statusCode == 409 && actionName == "retraining")
                        "Training already in progress. Please wait until the current training completes or cancel the existing training before starting a new one."
                    else error.message ?: "The requested operation failed."
                    it.copy(actionError = message,
                        sessionExpired = error is ApiException && error.statusCode == 401)
                }
            } finally {
                _state.update { it.copy(activeAction = null) }
                actionLock.set(false)
            }
        }
    }

    fun dismissMessage() = _state.update { it.copy(message = null, actionError = null) }

    fun clear() {
        stopPolling()
        activeToken = null
        refreshGeneration += 1
        actionLock.set(false)
        modelsRefreshLock.set(false)
        _state.value = MonitoringUiState()
    }
}
