package com.autonomousml.engine.auth

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import com.autonomousml.engine.data.remote.AccountRepository
import com.autonomousml.engine.data.remote.ApiException
import com.autonomousml.engine.data.remote.ApiRepository
import com.autonomousml.engine.data.remote.DatasetDto
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch

data class WorkspaceUiState(
    val datasets: List<DatasetDto> = emptyList(),
    val isLoadingDatasets: Boolean = false,
    val datasetError: String? = null,
    val datasetsLoaded: Boolean = false,
    val sessionExpired: Boolean = false,
)

class WorkspaceViewModel(private val repository: AccountRepository = ApiRepository()) : ViewModel() {
    private val _state = MutableStateFlow(WorkspaceUiState())
    val state: StateFlow<WorkspaceUiState> = _state.asStateFlow()
    private var activeToken: String? = null
    private var loadJob: Job? = null

    fun loadDatasets(token: String, force: Boolean = false) {
        if (!force && activeToken == token && (_state.value.isLoadingDatasets || _state.value.datasetsLoaded)) return
        activeToken = token
        loadJob?.cancel()
        _state.value = WorkspaceUiState(isLoadingDatasets = true)
        loadJob = viewModelScope.launch {
            try {
                val result = repository.datasets(token)
                if (activeToken == token) {
                    _state.value = WorkspaceUiState(datasets = result.items, datasetsLoaded = true)
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                val message = if (error is ApiException) error.message else "Could not load your datasets."
                if (activeToken == token) {
                    _state.value = WorkspaceUiState(
                        datasetError = message ?: "Could not load your datasets.",
                        datasetsLoaded = false,
                        sessionExpired = error is ApiException && error.statusCode == 401,
                    )
                }
            }
        }
    }

    fun clear() {
        loadJob?.cancel()
        loadJob = null
        activeToken = null
        _state.value = WorkspaceUiState()
    }
}
