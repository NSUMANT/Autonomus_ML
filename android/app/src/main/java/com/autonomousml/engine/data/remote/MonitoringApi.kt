package com.autonomousml.engine.data.remote

import com.google.gson.JsonElement
import com.google.gson.annotations.SerializedName
import retrofit2.Retrofit
import retrofit2.http.Body
import retrofit2.http.DELETE
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.PATCH
import retrofit2.http.POST
import retrofit2.http.Path
import kotlinx.coroutines.CancellationException

data class TrainingCandidateDto(
    val id: String,
    val algorithm: String,
    val status: String,
    val metrics: Map<String, JsonElement> = emptyMap(),
    @SerializedName("error_message") val errorMessage: String? = null,
    val parameters: Map<String, JsonElement> = emptyMap(),
    @SerializedName("execution_seconds") val executionSeconds: Double? = null,
    @SerializedName("mlflow_run_id") val mlflowRunId: String? = null,
)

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

data class MonitoringJobListDto(val items: List<MonitoringJobDto> = emptyList(), val count: Int = 0)

data class PreprocessingJobDto(
    val id: String,
    @SerializedName("dataset_id") val datasetId: String,
    @SerializedName("source_version_id") val sourceVersionId: String? = null,
    val mode: String,
    val status: String,
    @SerializedName("progress_percentage") val progressPercentage: Int,
    @SerializedName("current_operation") val currentOperation: String? = null,
    @SerializedName("start_time") val startTime: String,
    @SerializedName("end_time") val endTime: String? = null,
    @SerializedName("elapsed_time") val elapsedTime: Double? = null,
    @SerializedName("error_details") val errorDetails: String? = null,
    @SerializedName("resulting_dataset_version_id") val resultingDatasetVersionId: String? = null,
)

data class PreprocessingJobListDto(val items: List<PreprocessingJobDto> = emptyList(), val count: Int = 0)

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

data class EventListDto(val items: List<OperationalEventDto> = emptyList(), val count: Int = 0)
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
    @SerializedName("preprocessing_config") val preprocessingConfig: Map<String, JsonElement> = emptyMap(),
)

data class SaveCandidateRequestDto(
    @SerializedName("experiment_id") val experimentId: String,
    val name: String,
    @SerializedName("model_id") val modelId: String,
)

data class ClearJobHistoryResponseDto(
    @SerializedName("cleared_count") val clearedCount: Int,
    @SerializedName("active_count") val activeCount: Int,
)

data class ClearedCountDto(@SerializedName("cleared_count") val clearedCount: Int)
data class MarkReadResponseDto(@SerializedName("updated_count") val updatedCount: Int = 0)

data class DriftAssessmentRequestDto(
    @SerializedName("dataset_id") val datasetId: String,
    @SerializedName("version_id") val versionId: String? = null,
)

data class DriftFeatureDto(
    val feature: String,
    val method: String,
    val statistic: Double? = null,
    @SerializedName("p_value") val pValue: Double? = null,
    @SerializedName("reference_count") val referenceCount: Int = 0,
    @SerializedName("current_count") val currentCount: Int = 0,
    val drifted: Boolean? = null,
    val message: String? = null,
)

data class DriftCompatibilityDto(
    val compatible: Boolean,
    val message: String? = null,
    @SerializedName("missing_reference_features") val missingReferenceFeatures: List<String> = emptyList(),
    @SerializedName("missing_features") val missingFeatures: List<String> = emptyList(),
    @SerializedName("additional_features") val additionalFeatures: List<String> = emptyList(),
    @SerializedName("incompatible_features") val incompatibleFeatures: List<DriftFeatureCompatibilityIssueDto> = emptyList(),
)

data class DriftFeatureCompatibilityIssueDto(
    val feature: String,
    val source: String,
    val expected: String,
    val received: String,
)

data class ModelPredictionDriftDto(
    val available: Boolean = false,
    val method: String? = null,
    val statistic: Double? = null,
    @SerializedName("p_value") val pValue: Double? = null,
    val drifted: Boolean? = null,
    val message: String? = null,
)

data class DriftResultDto(
    @SerializedName("reference_rows") val referenceRows: Int = 0,
    @SerializedName("current_rows") val currentRows: Int = 0,
    @SerializedName("feature_count") val featureCount: Int = 0,
    @SerializedName("evaluated_feature_count") val evaluatedFeatureCount: Int = 0,
    @SerializedName("drifted_feature_count") val driftedFeatureCount: Int = 0,
    val features: List<DriftFeatureDto> = emptyList(),
    val compatibility: DriftCompatibilityDto? = null,
    @SerializedName("model_prediction_drift") val modelPredictionDrift: ModelPredictionDriftDto? = null,
    val limitations: String? = null,
)

data class DriftReportDto(
    val id: String,
    @SerializedName("model_id") val modelId: String,
    @SerializedName("reference_dataset_id") val referenceDatasetId: String,
    @SerializedName("current_dataset_id") val currentDatasetId: String,
    @SerializedName("current_version_id") val currentVersionId: String? = null,
    val status: String,
    val severity: String,
    val result: DriftResultDto,
    @SerializedName("created_at") val createdAt: String,
)

data class DriftReportListDto(val items: List<DriftReportDto> = emptyList(), val count: Int = 0)

data class CandidateComparisonDto(
    @SerializedName("job_id") val jobId: String,
    @SerializedName("primary_metric") val primaryMetric: String,
    val direction: String,
    @SerializedName("recommended_candidate_id") val recommendedCandidateId: String? = null,
    val candidates: List<TrainingCandidateDto> = emptyList(),
)

interface MonitoringApiService {
    @GET("monitoring/jobs") suspend fun jobs(@Header("Authorization") authorization: String): MonitoringJobListDto
    @GET("training/jobs/{job_id}") suspend fun job(@Header("Authorization") authorization: String, @Path("job_id") jobId: String): MonitoringJobDto
    @POST("training/jobs/{job_id}/cancel") suspend fun cancelJob(@Header("Authorization") authorization: String, @Path("job_id") jobId: String): MonitoringJobDto
    @GET("training/jobs/{job_id}/comparison") suspend fun compareJob(@Header("Authorization") authorization: String, @Path("job_id") jobId: String): CandidateComparisonDto
    @GET("models") suspend fun models(@Header("Authorization") authorization: String): SavedModelListDto
    @GET("models/{model_id}/prediction-schema") suspend fun predictionSchema(
        @Header("Authorization") authorization: String, @Path("model_id") modelId: String,
    ): ModelPredictionSchemaDto
    @POST("models/{model_id}/predict") suspend fun predict(
        @Header("Authorization") authorization: String, @Path("model_id") modelId: String,
        @Body request: PredictionRequestDto,
    ): PredictionResponseDto
    @GET("datasets") suspend fun datasets(@Header("Authorization") authorization: String): DatasetListDto
    @GET("preprocessing/jobs") suspend fun preprocessingJobs(@Header("Authorization") authorization: String): PreprocessingJobListDto
    @GET("training/algorithms") suspend fun algorithms(@Header("Authorization") authorization: String): TrainingAlgorithmsDto
    @POST("training/models/{model_id}/retrain") suspend fun retrain(
        @Header("Authorization") authorization: String,
        @Path("model_id") modelId: String,
        @Body request: RetrainingRequestDto,
    ): MonitoringJobDto
    @POST("models") suspend fun saveCandidate(
        @Header("Authorization") authorization: String,
        @Body request: SaveCandidateRequestDto,
    ): SavedModelDto
    @POST("monitoring/models/{model_id}/drift") suspend fun assessDrift(
        @Header("Authorization") authorization: String,
        @Path("model_id") modelId: String,
        @Body request: DriftAssessmentRequestDto,
    ): DriftReportDto
    @GET("monitoring/drift-reports") suspend fun driftReports(@Header("Authorization") authorization: String): DriftReportListDto
    @GET("monitoring/notifications") suspend fun notifications(@Header("Authorization") authorization: String): NotificationListDto
    @PATCH("monitoring/notifications/{event_id}/read") suspend fun markRead(
        @Header("Authorization") authorization: String,
        @Path("event_id") eventId: String,
    ): OperationalEventDto
    @DELETE("monitoring/notifications/{event_id}") suspend fun clearNotification(
        @Header("Authorization") authorization: String,
        @Path("event_id") eventId: String,
    )
    @DELETE("monitoring/notifications") suspend fun clearNotifications(@Header("Authorization") authorization: String): ClearedCountDto
    @GET("monitoring/events") suspend fun activity(@Header("Authorization") authorization: String): EventListDto
    @DELETE("monitoring/events/activity") suspend fun clearActivity(@Header("Authorization") authorization: String): ClearedCountDto
    @DELETE("monitoring/jobs/history") suspend fun clearJobHistory(@Header("Authorization") authorization: String): ClearJobHistoryResponseDto
}

data class MonitoringSnapshot(
    val jobs: MonitoringJobListDto? = null,
    val models: SavedModelListDto? = null,
    val datasets: DatasetListDto? = null,
    val preprocessingJobs: PreprocessingJobListDto? = null,
    val algorithms: TrainingAlgorithmsDto? = null,
    val notifications: NotificationListDto? = null,
    val activity: EventListDto? = null,
    val driftReports: DriftReportListDto? = null,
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
        val jobs = fetch("Jobs") { callApi { service.jobs(header) } }
        val models = fetch("Models") { callApi { service.models(header) } }
        val datasets = fetch("Datasets") { callApi { service.datasets(header) } }
        val preprocessingJobs = fetch("Preprocessing jobs") { callApi { service.preprocessingJobs(header) } }
        val algorithms = fetch("Algorithms") { callApi { service.algorithms(header) } }
        val notifications = fetch("Notifications") { callApi { service.notifications(header) } }
        val activity = fetch("Activity") { callApi { service.activity(header) } }
        val drift = fetch("Drift reports") { callApi { service.driftReports(header) } }
        return MonitoringSnapshot(jobs, models, datasets, preprocessingJobs, algorithms, notifications, activity, drift,
            errors.distinct(), unauthorized)
    }

    suspend fun retrain(token: String, modelId: String, request: RetrainingRequestDto) = callApi {
        service.retrain(auth(token), modelId, request)
    }
    suspend fun saveCandidate(token: String, experimentId: String, modelName: String, modelId: String) = callApi {
        service.saveCandidate(auth(token), SaveCandidateRequestDto(experimentId, modelName, modelId))
    }
    suspend fun assessDrift(token: String, modelId: String, datasetId: String) = callApi {
        service.assessDrift(auth(token), modelId, DriftAssessmentRequestDto(datasetId))
    }
    suspend fun markRead(token: String, eventId: String) = callApi { service.markRead(auth(token), eventId) }
    suspend fun clearNotification(token: String, eventId: String) = callApi { service.clearNotification(auth(token), eventId) }
    suspend fun clearNotifications(token: String) = callApi { service.clearNotifications(auth(token)) }
    suspend fun clearActivity(token: String) = callApi { service.clearActivity(auth(token)) }
    suspend fun clearJobHistory(token: String) = callApi { service.clearJobHistory(auth(token)) }
    suspend fun cancelJob(token: String, jobId: String) = callApi { service.cancelJob(auth(token), jobId) }
    suspend fun compareJob(token: String, jobId: String) = callApi { service.compareJob(auth(token), jobId) }
    suspend fun predictionSchema(token: String, modelId: String) = callApi { service.predictionSchema(auth(token), modelId) }
    suspend fun predict(token: String, modelId: String, row: Map<String, Any>) = callApi {
        service.predict(auth(token), modelId, PredictionRequestDto(listOf(row)))
    }
}

private fun createMonitoringApiService(): MonitoringApiService = createRetrofit()
    .create(MonitoringApiService::class.java)
