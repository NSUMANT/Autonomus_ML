package com.autonomousml.engine.auth

import com.autonomousml.engine.data.remote.AccountRepository
import com.autonomousml.engine.data.remote.AuthResponse
import com.autonomousml.engine.data.remote.DatasetColumnDto
import com.autonomousml.engine.data.remote.DatasetDto
import com.autonomousml.engine.data.remote.DatasetListDto
import com.autonomousml.engine.data.remote.UserDto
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
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test

@OptIn(ExperimentalCoroutinesApi::class)
class WorkspaceViewModelTest {
    private val dispatcher = StandardTestDispatcher()

    @Before
    fun setUp() {
        Dispatchers.setMain(dispatcher)
    }

    @After
    fun tearDown() {
        Dispatchers.resetMain()
    }

    @Test
    fun loadsOnlyDatasetRecordsReturnedByTheAuthenticatedRepository() = runTest(dispatcher) {
        val dataset = DatasetDto(
            id = "dataset-a",
            name = "customers.csv",
            originalFilename = "customers.csv",
            fileSize = 128,
            rowCount = 4,
            columnCount = 2,
            columns = listOf(DatasetColumnDto("name", "object"), DatasetColumnDto("age", "int64")),
            createdAt = "2026-01-01T00:00:00Z",
        )
        val viewModel = WorkspaceViewModel(FakeRepository(DatasetListDto(listOf(dataset), 1)))

        viewModel.loadDatasets("server-token")
        runCurrent()

        assertEquals(listOf(dataset), viewModel.state.value.datasets)
        assertEquals(1, viewModel.state.value.datasets.size)
        assertNull(viewModel.state.value.datasetError)
        assertFalse(viewModel.state.value.isLoadingDatasets)
    }

    @Test
    fun showsApiErrorsInsteadOfTreatingThemAsAnEmptyDatasetList() = runTest(dispatcher) {
        val viewModel = WorkspaceViewModel(FakeRepository(error = IllegalStateException("server unavailable")))

        viewModel.loadDatasets("server-token")
        runCurrent()

        assertTrue(viewModel.state.value.datasets.isEmpty())
        assertEquals("Could not load your datasets.", viewModel.state.value.datasetError)
        assertFalse(viewModel.state.value.isLoadingDatasets)
    }

    private class FakeRepository(
        private val response: DatasetListDto = DatasetListDto(emptyList(), 0),
        private val error: Exception? = null,
    ) : AccountRepository {
        override suspend fun register(username: String, email: String, password: String) = UserDto("id", username, email, "")
        override suspend fun login(email: String, password: String) = AuthResponse("token", "bearer", UserDto("id", "User", email, ""))
        override suspend fun currentUser(token: String) = UserDto("id", "User", "user@example.com", "")
        override suspend fun datasets(token: String): DatasetListDto {
            error?.let { throw it }
            return response
        }
    }
}
