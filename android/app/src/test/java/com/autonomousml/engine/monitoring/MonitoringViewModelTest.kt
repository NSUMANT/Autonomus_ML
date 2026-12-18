package com.autonomousml.engine.monitoring

import com.autonomousml.engine.data.remote.MonitoringRepository
import com.autonomousml.engine.data.remote.MonitoringSnapshot
import com.autonomousml.engine.data.remote.SavedModelListDto
import com.autonomousml.engine.data.remote.NotificationListDto
import com.autonomousml.engine.data.remote.OperationalEventDto
import com.autonomousml.engine.data.remote.MonitoringJobDto
import com.autonomousml.engine.data.remote.MonitoringJobListDto
import com.autonomousml.engine.data.remote.RetrainingRequestDto
import com.autonomousml.engine.data.remote.SavedModelDto
import com.autonomousml.engine.data.remote.ModelPredictionSchemaDto
import com.autonomousml.engine.data.remote.PredictionResponseDto
import com.autonomousml.engine.data.remote.ClearTrainingHistoryResultDto
import com.google.gson.Gson
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.Deferred
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.advanceUntilIdle
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class MonitoringViewModelTest {
    private val dispatcher = StandardTestDispatcher()

    @Before fun setUp() { Dispatchers.setMain(dispatcher) }
    @After fun tearDown() { Dispatchers.resetMain() }

    @Test
    fun refreshUsesAuthenticatedTokenAndPublishesBackendTrainingState() = runTest(dispatcher) {
        val jobs = MonitoringJobListDto(items = listOf(
            MonitoringJobDto(id = "job-a", datasetId = "dataset-a", problemType = "classification", status = "running", createdAt = "2026-12-16T10:00:00Z", progressPercentage = 35),
            MonitoringJobDto(id = "job-b", datasetId = "dataset-a", problemType = "classification", status = "cancelled", createdAt = "2026-12-16T10:00:00Z", progressPercentage = 100),
        ), count = 2)
        val repository = FakeMonitoringRepository(MonitoringSnapshot(
            jobs = jobs,
        ))
        val viewModel = MonitoringViewModel(repository)

        viewModel.refresh("authenticated-token")
        runCurrent()

        assertEquals("authenticated-token", repository.receivedToken)
        assertEquals(jobs.items, viewModel.state.value.jobs)
        assertEquals(1, viewModel.state.value.activeJobCount)
        assertTrue(viewModel.state.value.apiConnected == true)
        assertTrue(viewModel.state.value.loaded)
        assertFalse(viewModel.state.value.isLoading)
    }

    @Test fun terminalTrainingStatusesDoNotBlockNewTraining() {
        listOf("completed", "partially_completed", "failed", "cancelled").forEach { assertFalse(isActiveTrainingStatus(it)) }
        listOf("pending", "queued", "running", "cancelling").forEach { assertTrue(isActiveTrainingStatus(it)) }
        listOf("completed", "partially_completed", "failed", "cancelled").forEach { assertTrue(isTerminalTrainingStatus(it)) }
        listOf("pending", "queued", "running", "cancelling").forEach { assertFalse(isTerminalTrainingStatus(it)) }
    }

    @Test fun rapidRetrainingSubmissionIsGuardedAndRequestLockReleases() = runTest(dispatcher) {
        val repository = FakeMonitoringRepository(MonitoringSnapshot())
        val model = SavedModelDto("model-a", "Model", "classification", "dataset-a", "now")
        val viewModel = MonitoringViewModel(repository)
        viewModel.startRetraining("token", model, RetrainingRequestDto(listOf("Random Forest"), 0.2, 42, null))
        viewModel.startRetraining("token", model, RetrainingRequestDto(listOf("Random Forest"), 0.2, 42, null))
        assertEquals("This request is already being submitted. Please wait for it to finish.", viewModel.state.value.actionError)
        advanceUntilIdle()
        assertEquals(1, repository.retrainCount)
        assertTrue(viewModel.state.value.message?.contains("retraining job", ignoreCase = true) == true)
        viewModel.startRetraining("token", model, RetrainingRequestDto(listOf("Random Forest"), 0.2, 42, null))
        advanceUntilIdle()
        assertEquals(2, repository.retrainCount)
    }

    @Test fun retrainingConflictShowsTheActiveTrainingWarning() = runTest(dispatcher) {
        val repository = FakeMonitoringRepository(MonitoringSnapshot(), failRetrain = true)
        val model = SavedModelDto("model-a", "Model", "classification", "dataset-a", "now")
        val viewModel = MonitoringViewModel(repository)
        viewModel.startRetraining("token", model, RetrainingRequestDto(listOf("Random Forest"), 0.2, 42, null))
        advanceUntilIdle()
        assertEquals("Training already in progress. Please wait until the current training completes or cancel the existing training before starting a new one.", viewModel.state.value.actionError)
    }

    @Test fun retrainingLeavesSavedPreprocessingConfigurationUnspecified() {
        val payload = Gson().toJson(RetrainingRequestDto(listOf("Random Forest"), 0.2, 42, null))
        assertFalse(payload.contains("preprocessing_config"))
        assertFalse(payload.contains("preprocessing_enabled"))
    }

    @Test fun modelRefreshFetchesBackendCollectionDeduplicatesAndSortsNewestFirst() = runTest(dispatcher) {
        val newest = SavedModelDto("model-new", "Newest", "classification", "dataset", "2026-12-17")
        val older = SavedModelDto("model-old", "Older", "regression", "dataset", "2026-12-16")
        val repository = FakeMonitoringRepository(MonitoringSnapshot()).apply { modelResponse = listOf(older, newest, older) }
        val viewModel = MonitoringViewModel(repository)
        viewModel.refreshModels("token")
        runCurrent()
        assertEquals(1, repository.modelFetchCount)
        assertEquals(listOf("model-new", "model-old"), viewModel.state.value.models.map { it.id })
        assertFalse(viewModel.state.value.modelsRefreshing)
    }

    @Test fun completedCandidateCanBeSavedAndAppearsInSharedModelCollection() = runTest(dispatcher) {
        val repository = FakeMonitoringRepository(MonitoringSnapshot())
        val viewModel = MonitoringViewModel(repository)
        viewModel.saveCandidate("token", "experiment-1", "Saved candidate")
        advanceUntilIdle()
        assertEquals(1, repository.saveCount)
        assertEquals("saved-model", viewModel.state.value.models.single().id)
        assertEquals("Saved candidate was saved to Models.", viewModel.state.value.message)
    }

    @Test fun notificationClearingAndReadUpdatesAreReflectedImmediately() = runTest(dispatcher) {
        val event = OperationalEventDto("event-1", "training_completed", "Training completed", "Done", "completed", "success",
            "training_job", "job-1", true, false, "now")
        val viewModel = MonitoringViewModel(FakeMonitoringRepository(MonitoringSnapshot(notifications = NotificationListDto(listOf(event), 1, 1))))
        viewModel.refresh("token"); runCurrent()
        assertEquals(1, viewModel.state.value.unreadCount)
        viewModel.markAllRead("token"); advanceUntilIdle()
        assertEquals(0, viewModel.state.value.unreadCount)
        viewModel.clearNotification("token", event.id); advanceUntilIdle()
        assertTrue(viewModel.state.value.notifications.isEmpty())
    }

    @Test fun clearingTrainingHistoryKeepsActiveJobsAndPersistsOnRefresh() = runTest(dispatcher) {
        val completed = MonitoringJobDto("completed", datasetId = "data", problemType = "classification", status = "completed", createdAt = "now")
        val failed = MonitoringJobDto("failed", datasetId = "data", problemType = "classification", status = "failed", createdAt = "now")
        val running = MonitoringJobDto("running", datasetId = "data", problemType = "classification", status = "running", createdAt = "now")
        val cancelling = MonitoringJobDto("cancelling", datasetId = "data", problemType = "classification", status = "cancelling", createdAt = "now")
        val repository = FakeMonitoringRepository(MonitoringSnapshot(jobs = MonitoringJobListDto(listOf(completed, failed, running, cancelling), 4)))
        val viewModel = MonitoringViewModel(repository)

        viewModel.refresh("token")
        runCurrent()
        viewModel.clearTrainingHistory("token")
        advanceUntilIdle()

        assertEquals(listOf("running", "cancelling"), viewModel.state.value.jobs.map { it.id })
        assertEquals("Training history cleared.", viewModel.state.value.message)
        assertEquals(2, repository.lastClearResult?.clearedCount)
        viewModel.refresh("token")
        runCurrent()
        assertEquals(listOf("running", "cancelling"), viewModel.state.value.jobs.map { it.id })
    }

    @Test fun failedTrainingHistoryClearPreservesHistoryAndAllowsRetry() = runTest(dispatcher) {
        val completed = MonitoringJobDto("completed", datasetId = "data", problemType = "classification", status = "completed", createdAt = "now")
        val repository = FakeMonitoringRepository(MonitoringSnapshot(jobs = MonitoringJobListDto(listOf(completed), 1)), failHistoryClear = true)
        val viewModel = MonitoringViewModel(repository)
        viewModel.refresh("token"); runCurrent()

        viewModel.clearTrainingHistory("token")
        advanceUntilIdle()

        assertEquals(listOf("completed"), viewModel.state.value.jobs.map { it.id })
        assertTrue(viewModel.state.value.actionError?.contains("history clear failed") == true)
        assertEquals(null, viewModel.state.value.activeAction)
    }

    @Test fun rapidClearAllTapsSubmitOneRequestAndReleaseTheActionLock() = runTest(dispatcher) {
        val completed = MonitoringJobDto("completed", datasetId = "data", problemType = "classification", status = "completed", createdAt = "now")
        val repository = FakeMonitoringRepository(MonitoringSnapshot(jobs = MonitoringJobListDto(listOf(completed), 1)))
        val viewModel = MonitoringViewModel(repository)

        viewModel.clearTrainingHistory("token")
        viewModel.clearTrainingHistory("token")
        advanceUntilIdle()
        assertEquals(1, repository.clearHistoryCount)
        assertEquals(null, viewModel.state.value.activeAction)

        viewModel.clearTrainingHistory("token")
        advanceUntilIdle()
        assertEquals(2, repository.clearHistoryCount)
    }

    @Test fun oldPollingResponseCannotRestoreSessionsDismissedByClearAll() = runTest(dispatcher) {
        val completed = MonitoringJobDto("completed", datasetId = "data", problemType = "classification", status = "completed", createdAt = "now")
        val running = MonitoringJobDto("running", datasetId = "data", problemType = "classification", status = "running", createdAt = "now")
        val oldSnapshot = MonitoringSnapshot(jobs = MonitoringJobListDto(listOf(completed, running), 2))
        val repository = FakeMonitoringRepository(oldSnapshot)
        val viewModel = MonitoringViewModel(repository)
        viewModel.refresh("token"); runCurrent()

        val staleResponse = CompletableDeferred<MonitoringSnapshot>()
        repository.nextLoad = staleResponse
        viewModel.refresh("token"); runCurrent()
        viewModel.clearTrainingHistory("token"); runCurrent()
        assertEquals(listOf("running"), viewModel.state.value.jobs.map { it.id })

        staleResponse.complete(oldSnapshot)
        runCurrent()
        assertEquals(listOf("running"), viewModel.state.value.jobs.map { it.id })
    }

    @Test fun candidateTrainingResponseDecodesPersistedExperimentMetrics() {
        val job = Gson().fromJson("""{"id":"job-1","dataset_id":"data-1","problem_type":"classification","status":"completed","created_at":"now","experiments":[{"id":"exp-1","algorithm":"Random Forest","status":"completed","metrics":{"accuracy":0.9,"confusion_matrix":[[1,0],[0,1]]},"execution_seconds":2.5,"model_artifact_path":"private/path"}]}""", MonitoringJobDto::class.java)
        assertEquals("exp-1", job.experiments.single().id)
        assertEquals(2.5, job.experiments.single().executionSeconds!!, 0.001)
        assertTrue(job.experiments.single().metrics.containsKey("confusion_matrix"))
    }

    @Test
    fun savedModelPredictionSchemaAndResponseDecodeSnakeCaseAndNullableMetrics() {
        val schemaJson = """{"model_id":"model-a","model_name":"Iris classifier","algorithm":"Logistic Regression","version":2,"problem_type":"classification","target_column":"species","dataset_name":"iris.csv","features":[{"name":"petal_length","type":"number","required":true,"categories":[],"allow_custom":false},{"name":"species_type","type":"categorical","required":true,"categories":["setosa","virginica"],"allow_custom":true}]}"""
        val responseJson = """{"model_id":"model-a","model_name":"Iris classifier","algorithm":"Logistic Regression","problem_type":"classification","version":2,"predictions":["virginica"],"predicted_label":"virginica","predicted_encoded_value":2,"predicted_labels":["virginica"],"probabilities":[{"setosa":0.1,"virginica":0.9}],"probability_pairs":[[{"class_label":"setosa","probability":0.1},{"class_label":"virginica","probability":0.9}]],"warnings":[],"prediction_metadata":{"class_labels_available":true}}"""

        val schema = Gson().fromJson(schemaJson, ModelPredictionSchemaDto::class.java)
        val prediction = Gson().fromJson(responseJson, PredictionResponseDto::class.java)

        assertEquals("classification", schema.problemType)
        assertEquals(listOf("petal_length", "species_type"), schema.features.map { it.name })
        assertEquals(listOf("setosa", "virginica"), schema.features[1].categories)
        assertEquals("virginica", prediction.predictedLabel?.asString)
        assertEquals(2, prediction.version)
        assertEquals("setosa", prediction.probabilityPairs?.first()?.first()?.classLabel?.asString)
        assertEquals(0.9, prediction.probabilityPairs?.first()?.last()?.probability ?: 0.0, 0.0001)
    }

    private class FakeMonitoringRepository(
        private var snapshot: MonitoringSnapshot,
        private val failRetrain: Boolean = false,
        private val failHistoryClear: Boolean = false,
    ) : MonitoringRepository() {
        var receivedToken: String? = null
        var retrainCount = 0
        var modelResponse = emptyList<SavedModelDto>()
        var modelFetchCount = 0
        var saveCount = 0
        var clearHistoryCount = 0
        var lastClearResult: ClearTrainingHistoryResultDto? = null
        var nextLoad: Deferred<MonitoringSnapshot>? = null
        override suspend fun load(token: String): MonitoringSnapshot {
            receivedToken = token
            val pending = nextLoad
            if (pending != null) {
                nextLoad = null
                return pending.await()
            }
            return snapshot
        }
        override suspend fun retrain(token: String, modelId: String, request: RetrainingRequestDto): MonitoringJobDto {
            retrainCount += 1
            if (failRetrain) throw com.autonomousml.engine.data.remote.ApiException("Active job exists", 409)
            kotlinx.coroutines.delay(100)
            return MonitoringJobDto(id = "new-job", datasetId = "dataset-a", problemType = "classification", status = "pending", createdAt = "now")
        }
        override suspend fun fetchModels(token: String): SavedModelListDto {
            receivedToken = token; modelFetchCount++
            return SavedModelListDto(modelResponse, modelResponse.size)
        }
        override suspend fun saveCandidate(token: String, experimentId: String, name: String): SavedModelDto {
            saveCount++
            val saved = SavedModelDto("saved-model", name, "classification", "dataset-a", "now")
            modelResponse = listOf(saved)
            return saved
        }
        override suspend fun markRead(token: String, eventId: String) = snapshot.notifications!!.items.first { it.id == eventId }.copy(isRead = true)
        override suspend fun markAllRead(token: String) = mapOf("updated_count" to 1)
        override suspend fun clearNotification(token: String, eventId: String) = mapOf("cleared" to true)
        override suspend fun clearNotifications(token: String) = mapOf("cleared_count" to 1)
        override suspend fun clearAndroidTrainingHistory(token: String): ClearTrainingHistoryResultDto {
            clearHistoryCount++
            if (failHistoryClear) throw IllegalStateException("history clear failed")
            val currentJobs = snapshot.jobs?.items.orEmpty()
            val cleared = currentJobs.filter { isTerminalTrainingStatus(it.status) }.map { it.id }
            snapshot = snapshot.copy(jobs = snapshot.jobs?.copy(items = currentJobs.filterNot { it.id in cleared }, count = currentJobs.count { it.id !in cleared }))
            return ClearTrainingHistoryResultDto(cleared.size, currentJobs.count { isActiveTrainingStatus(it.status) }, cleared).also { lastClearResult = it }
        }
    }
}
