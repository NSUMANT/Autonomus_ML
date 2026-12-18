package com.autonomousml.engine.data.remote

import com.google.gson.JsonElement
import com.google.gson.annotations.SerializedName
import retrofit2.Retrofit
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import kotlinx.coroutines.CancellationException

data class TrainingLogDto(
    val time: String? = null,
    val message: String? = null,
    val algorithm: String? = null,
    val stage: String? = null,
)

data class MonitoringJobDto(
    val id: String,
    @SerializedName("job_type") val jobType: String = "initial",
    @SerializedName("source_model_id") val sourceModelId: String? = null,
    @SerializedName("dataset_id") val datasetId: String,
    @SerializedName("source_version_id") val sourceVersionId: String? = null,
    @SerializedName("target_column") val targetColumn: String? = null,
    @SerializedName("problem_type") val problemType: String,
    val algorithms: List<String> = emptyList(),
    val status: String,
    @SerializedName("error_message") val errorMessage: String? = null,
    @SerializedName("created_at") val createdAt: String,
    @SerializedName("started_at") val startedAt: String? = null,
    @SerializedName("completed_at") val completedAt: String? = null,
    @SerializedName("progress_percentage") val progressPercentage: Int = 0,
    @SerializedName("current_algorithm") val currentAlgorithm: String? = null,
    @SerializedName("elapsed_seconds") val elapsedSeconds: Double? = null,
    @SerializedName("execution_logs") val executionLogs: List<TrainingLogDto> = emptyList(),
    val experiments: List<TrainingCandidateDto> = emptyList(),
)

data class TrainingCandidateDto(
    val id: String,
    val algorithm: String,
    val status: String,
    val metrics: Map<String, JsonElement> = emptyMap(),
    @SerializedName("error_message") val errorMessage: String? = null,
    @SerializedName("execution_seconds") val executionSeconds: Double? = null,
)

data class MonitoringJobListDto(val items: List<MonitoringJobDto> = emptyList(), val count: Int = 0)

data class ClearTrainingHistoryResultDto(
    @SerializedName("cleared_count") val clearedCount: Int = 0,
    @SerializedName("active_count") val activeCount: Int = 0,
    @SerializedName("cleared_job_ids") val clearedJobIds: List<String> = emptyList(),
)

data class ModelVersionDto(
    val id: String,
    @SerializedName("version_number") val versionNumber: Int,
    @SerializedName("experiment_id") val experimentId: String,
    val algorithm: String,
    val metrics: Map<String, JsonElement> = emptyMap(),
    @SerializedName("training_parameters") val trainingParameters: Map<String, JsonElement> = emptyMap(),
    @SerializedName("created_at") val createdAt: String,
)

data class SavedModelDto(
    val id: String,
    val name: String,
    @SerializedName("problem_type") val problemType: String,
    @SerializedName("source_dataset_id") val sourceDatasetId: String,
    @SerializedName("created_at") val createdAt: String,
    val versions: List<ModelVersionDto> = emptyList(),
)

data class SavedModelListDto(val items: List<SavedModelDto> = emptyList(), val count: Int = 0)

data class SaveCandidateRequestDto(
    @SerializedName("experiment_id") val experimentId: String,
    val name: String,
    @SerializedName("model_id") val modelId: String? = null,
)

data class DatasetDto(val id: String, val name: String)
data class DatasetListDto(val items: List<DatasetDto> = emptyList(), val count: Int = 0)

data class ModelFeatureDto(
    val name: String,
    val type: String,
    val required: Boolean = true,
    val categories: List<String> = emptyList(),
    @SerializedName("allow_custom") val allowCustom: Boolean = false,
)

data class ModelPredictionSchemaDto(
    @SerializedName("model_id") val modelId: String,
    @SerializedName("model_name") val modelName: String,
    val algorithm: String,
    val version: Int,
    @SerializedName("problem_type") val problemType: String,
    @SerializedName("target_column") val targetColumn: String? = null,
    @SerializedName("dataset_name") val datasetName: String,
    val features: List<ModelFeatureDto> = emptyList(),
)

data class PredictionRequestDto(val rows: List<Map<String, Any>>)
data class PredictionProbabilityDto(
    @SerializedName("class_label") val classLabel: JsonElement,
    val probability: Double,
)
data class PredictionResponseDto(
    @SerializedName("model_id") val modelId: String,
    @SerializedName("model_name") val modelName: String,
    val algorithm: String,
    @SerializedName("problem_type") val problemType: String,
    val version: Int,
    val predictions: List<JsonElement> = emptyList(),
    @SerializedName("predicted_label") val predictedLabel: JsonElement? = null,
    @SerializedName("probability_pairs") val probabilityPairs: List<List<PredictionProbabilityDto>>? = null,
    val warnings: List<Map<String, JsonElement>> = emptyList(),
)

data class OperationalEventDto(
    val id: String,
    @SerializedName("event_type") val eventType: String,
    val title: String,
    val description: String,
    val status: String,
    val severity: String,
    @SerializedName("entity_type") val entityType: String? = null,
    @SerializedName("entity_id") val entityId: String? = null,
    @SerializedName("is_notification") val isNotification: Boolean,
    @SerializedName("is_read") val isRead: Boolean,
    @SerializedName("created_at") val createdAt: String,
)

fun OperationalEventDto.isTrainingLifecycleEvent(): Boolean =
    entityType == "training_job" && eventType in setOf(
        "training_started", "retraining_started", "training_completed", "training_partially_completed",
        "training_failed", "retraining_completed", "retraining_partially_completed", "retraining_failed",
        "training_cancelled", "retraining_cancelled",
    )

data class NotificationListDto(
    val items: List<OperationalEventDto> = emptyList(),
    val count: Int = 0,
    @SerializedName("unread_count") val unreadCount: Int = 0,
)

data class TrainingAlgorithmsDto(
    val classification: List<String> = emptyList(),
    val regression: List<String> = emptyList(),
)

data class RetrainingRequestDto(
    val algorithms: List<String>,
    @SerializedName("test_size") val testSize: Double,
    @SerializedName("random_state") val randomState: Int,
    @SerializedName("preprocessing_enabled") val preprocessingEnabled: Boolean?,
    @SerializedName("preprocessing_config") val preprocessingConfig: Map<String, JsonElement>? = null,
)

interface MonitoringApiService {
    @GET("monitoring/jobs/android-history") suspend fun androidTrainingHistory(@Header("Authorization") authorization: String): MonitoringJobListDto
    @retrofit2.http.DELETE("monitoring/jobs/android-history") suspend fun clearAndroidTrainingHistory(
        @Header("Authorization") authorization: String,
    ): ClearTrainingHistoryResultDto
    @POST("training/jobs/{job_id}/cancel") suspend fun cancelJob(@Header("Authorization") authorization: String, @Path("job_id") jobId: String): MonitoringJobDto
    @GET("models") suspend fun models(@Header("Authorization") authorization: String): SavedModelListDto
    @POST("models") suspend fun saveCandidate(
        @Header("Authorization") authorization: String, @Body request: SaveCandidateRequestDto,
    ): SavedModelDto
    @GET("models/{model_id}/prediction-schema") suspend fun predictionSchema(
        @Header("Authorization") authorization: String, @Path("model_id") modelId: String,
    ): ModelPredictionSchemaDto
    @POST("models/{model_id}/predict") suspend fun predict(
        @Header("Authorization") authorization: String, @Path("model_id") modelId: String,
        @Body request: PredictionRequestDto,
    ): PredictionResponseDto
    @GET("datasets") suspend fun datasets(@Header("Authorization") authorization: String): DatasetListDto
    @GET("training/algorithms") suspend fun algorithms(@Header("Authorization") authorization: String): TrainingAlgorithmsDto
    @POST("training/models/{model_id}/retrain") suspend fun retrain(
        @Header("Authorization") authorization: String,
        @Path("model_id") modelId: String,
        @Body request: RetrainingRequestDto,
    ): MonitoringJobDto
    @GET("monitoring/notifications") suspend fun notifications(@Header("Authorization") authorization: String): NotificationListDto
    @PATCH("monitoring/notifications/{event_id}/read") suspend fun markRead(
        @Header("Authorization") authorization: String,
        @Path("event_id") eventId: String,
    ): OperationalEventDto
    @POST("monitoring/notifications/read-all") suspend fun markAllRead(@Header("Authorization") authorization: String): Map<String, Int>
    @retrofit2.http.DELETE("monitoring/notifications/{event_id}") suspend fun clearNotification(
        @Header("Authorization") authorization: String, @Path("event_id") eventId: String,
    ): Map<String, Boolean>
    @retrofit2.http.DELETE("monitoring/notifications") suspend fun clearNotifications(@Header("Authorization") authorization: String): Map<String, Int>
}

data class MonitoringSnapshot(
    val jobs: MonitoringJobListDto? = null,
    val models: SavedModelListDto? = null,
    val datasets: DatasetListDto? = null,
    val algorithms: TrainingAlgorithmsDto? = null,
    val notifications: NotificationListDto? = null,
    val errors: List<String> = emptyList(),
    val sessionExpired: Boolean = false,
)

open class MonitoringRepository(private val service: MonitoringApiService = createMonitoringApiService()) {
    private fun auth(token: String) = "Bearer $token"

    open suspend fun load(token: String): MonitoringSnapshot {
        val errors = mutableListOf<String>()
        var unauthorized = false
        suspend fun <T> fetch(label: String, block: suspend () -> T): T? = try {
            block()
        } catch (error: CancellationException) {
            throw error
        } catch (error: ApiException) {
            if (error.statusCode == 401) unauthorized = true
            errors += "$label: ${error.message ?: "request failed"}"
            null
        } catch (error: Exception) {
            errors += "$label: ${error.message ?: "request failed"}"
            null
        }

        val header = auth(token)
        val jobs = fetch("Jobs") { callApi { service.androidTrainingHistory(header) } }
        val models = fetch("Models") { callApi { service.models(header) } }
        val datasets = fetch("Datasets") { callApi { service.datasets(header) } }
        val algorithms = fetch("Algorithms") { callApi { service.algorithms(header) } }
        val notifications = fetch("Notifications") { callApi { service.notifications(header) } }
        return MonitoringSnapshot(jobs = jobs, models = models, datasets = datasets, algorithms = algorithms,
            notifications = notifications?.copy(items = notifications.items.filter(OperationalEventDto::isTrainingLifecycleEvent)), errors = errors.distinct(), sessionExpired = unauthorized)
    }

    open suspend fun retrain(token: String, modelId: String, request: RetrainingRequestDto) = callApi {
        service.retrain(auth(token), modelId, request)
    }
    open suspend fun fetchModels(token: String) = callApi { service.models(auth(token)) }
    open suspend fun saveCandidate(token: String, experimentId: String, name: String) = callApi {
        service.saveCandidate(auth(token), SaveCandidateRequestDto(experimentId, name))
    }
    open suspend fun markRead(token: String, eventId: String) = callApi { service.markRead(auth(token), eventId) }
    open suspend fun markAllRead(token: String) = callApi { service.markAllRead(auth(token)) }
    open suspend fun clearNotification(token: String, eventId: String) = callApi { service.clearNotification(auth(token), eventId) }
    open suspend fun clearNotifications(token: String) = callApi { service.clearNotifications(auth(token)) }
    open suspend fun cancelJob(token: String, jobId: String) = callApi { service.cancelJob(auth(token), jobId) }
    open suspend fun clearAndroidTrainingHistory(token: String) = callApi { service.clearAndroidTrainingHistory(auth(token)) }
    open suspend fun predictionSchema(token: String, modelId: String) = callApi { service.predictionSchema(auth(token), modelId) }
    open suspend fun predict(token: String, modelId: String, row: Map<String, Any>) = callApi {
        service.predict(auth(token), modelId, PredictionRequestDto(listOf(row)))
    }
}

private fun createMonitoringApiService(): MonitoringApiService = createRetrofit()
    .create(MonitoringApiService::class.java)
