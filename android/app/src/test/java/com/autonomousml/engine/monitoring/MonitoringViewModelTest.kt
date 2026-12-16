package com.autonomousml.engine.monitoring

import com.autonomousml.engine.data.remote.MonitoringRepository
import com.autonomousml.engine.data.remote.MonitoringSnapshot
import com.autonomousml.engine.data.remote.PreprocessingJobDto
import com.autonomousml.engine.data.remote.PreprocessingJobListDto
import com.google.gson.Gson
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runCurrent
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
    fun refreshUsesAuthenticatedTokenAndPublishesPreprocessingJobsAndConnectivity() = runTest(dispatcher) {
        val jobs = PreprocessingJobListDto(items = listOf(
            PreprocessingJobDto(
                id = "prep-a", datasetId = "dataset-a", mode = "automatic", status = "running",
                progressPercentage = 35, currentOperation = "impute", startTime = "2026-12-16T10:00:00Z",
            ),
        ), count = 1)
        val repository = FakeMonitoringRepository(MonitoringSnapshot(
            jobs = com.autonomousml.engine.data.remote.MonitoringJobListDto(emptyList(), 0),
            preprocessingJobs = jobs,
        ))
        val viewModel = MonitoringViewModel(repository)

        viewModel.refresh("authenticated-token")
        runCurrent()

        assertEquals("authenticated-token", repository.receivedToken)
        assertEquals(jobs.items, viewModel.state.value.preprocessingJobs)
        assertEquals(1, viewModel.state.value.activePreprocessingJobCount)
        assertTrue(viewModel.state.value.apiConnected == true)
        assertTrue(viewModel.state.value.loaded)
        assertFalse(viewModel.state.value.isLoading)
    }

    @Test
    fun preprocessingJobResponseDecodesBackendSnakeCaseFields() {
        val json = """{"id":"prep-a","dataset_id":"dataset-a","source_version_id":null,"mode":"manual","status":"completed","progress_percentage":100,"current_operation":null,"start_time":"2026-12-16T10:00:00Z","end_time":"2026-12-16T10:01:00Z","elapsed_time":60.0,"error_details":null,"resulting_dataset_version_id":"version-a"}"""

        val decoded = Gson().fromJson(json, PreprocessingJobDto::class.java)

        assertEquals("dataset-a", decoded.datasetId)
        assertEquals(100, decoded.progressPercentage)
        assertEquals("2026-12-16T10:01:00Z", decoded.endTime)
        assertEquals("version-a", decoded.resultingDatasetVersionId)
    }

    private class FakeMonitoringRepository(private val snapshot: MonitoringSnapshot) : MonitoringRepository() {
        var receivedToken: String? = null
        override suspend fun load(token: String): MonitoringSnapshot {
            receivedToken = token
            return snapshot
        }
    }
}
