package com.autonomousml.engine.auth

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.autonomousml.engine.data.remote.AccountRepository
import com.autonomousml.engine.data.remote.ApiException
import com.autonomousml.engine.data.remote.ApiRepository
import com.autonomousml.engine.data.remote.BackendCheckResult
import com.autonomousml.engine.data.remote.BackendConnectionManager
import com.autonomousml.engine.data.remote.UserDto
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.launch
import java.util.concurrent.atomic.AtomicBoolean

data class AuthUiState(
    val mode: AuthMode = AuthMode.SignIn,
    val isLoading: Boolean = false,
    val isVerifyingConnection: Boolean = false,
    val errorMessage: String? = null,
    val message: String? = null,
    val user: UserDto? = null,
    val accessToken: String? = null,
)

enum class AuthMode { SignIn, Register }

class AuthViewModel(
    private val repository: AccountRepository = ApiRepository(),
    private val ensureBackendReady: suspend () -> BackendCheckResult = { BackendConnectionManager.ensureVerified() },
) : ViewModel() {
    private val _state = MutableStateFlow(AuthUiState())
    val state: StateFlow<AuthUiState> = _state.asStateFlow()
    private var sessionStore: SecureSessionStore? = null
    private val authenticationInFlight = AtomicBoolean(false)

    fun restoreSession(store: SecureSessionStore) {
        sessionStore = store
        val token = store.read() ?: return
        _state.update { it.copy(isLoading = true, errorMessage = null, accessToken = token) }
        viewModelScope.launch {
            try {
                val user = repository.currentUser(token)
                _state.update { it.copy(isLoading = false, user = user, accessToken = token) }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                if (error is ApiException && error.statusCode == 401) {
                    store.clear()
                    _state.update { it.copy(isLoading = false, user = null, accessToken = null, errorMessage = "Your saved session expired. Please sign in again.") }
                } else {
                    _state.update {
                        it.copy(
                            isLoading = false,
                            user = null,
                            accessToken = token,
                            errorMessage = error.message ?: "Could not reconnect to the backend. Check the API URL and retry.",
                        )
                    }
                }
            }
        }
    }

    fun retrySessionOnForeground() {
        val current = _state.value
        val store = sessionStore
        if (!current.isLoading && current.user == null && current.accessToken != null && store != null) {
            restoreSession(store)
        }
    }

    fun switchMode(mode: AuthMode) {
        _state.update { it.copy(mode = mode, errorMessage = null, message = null) }
    }

    fun signIn(email: String, password: String) {
        val validationError = validateCredentials(email, password)
        if (validationError != null) {
            _state.update { it.copy(errorMessage = validationError, message = null) }
            return
        }
        authenticate { repository.login(email.trim(), password) }
    }

    fun register(username: String, email: String, password: String, confirmPassword: String) {
        if (username.isBlank()) {
            _state.update { it.copy(errorMessage = "Enter a username.", message = null) }
            return
        }
        val validationError = validateCredentials(email, password)
        if (validationError != null) {
            _state.update { it.copy(errorMessage = validationError, message = null) }
            return
        }
        if (password != confirmPassword) {
            _state.update { it.copy(errorMessage = "Passwords do not match.", message = null) }
            return
        }
        authenticate {
            repository.register(username.trim(), email.trim(), password)
            repository.login(email.trim(), password)
        }
    }

    fun showPasswordRecoveryUnavailable() {
        _state.update { it.copy(message = "Password recovery is not available yet.") }
    }

    fun signOut() {
        sessionStore?.clear()
        _state.value = AuthUiState()
    }

    private fun authenticate(loginCall: suspend () -> com.autonomousml.engine.data.remote.AuthResponse) {
        if (!authenticationInFlight.compareAndSet(false, true)) return
        viewModelScope.launch {
            try {
                _state.update { it.copy(isLoading = true, isVerifyingConnection = true, errorMessage = null, message = null) }
                val readiness = ensureBackendReady()
                if (!readiness.connected) {
                    _state.update {
                        it.copy(
                            isLoading = false,
                            isVerifyingConnection = false,
                            errorMessage = readiness.message ?: "Unable to verify the backend. Sign-in was not sent.",
                        )
                    }
                    return@launch
                }
                _state.update { it.copy(isVerifyingConnection = false) }
                val session = loginCall()
                val user = repository.currentUser(session.accessToken)
                runCatching { sessionStore?.save(session.accessToken) }
                _state.update {
                    it.copy(isLoading = false, isVerifyingConnection = false, user = user, accessToken = session.accessToken, errorMessage = null)
                }
            } catch (error: CancellationException) {
                throw error
            } catch (error: Exception) {
                val message = if (error is ApiException) error.message else "Could not connect to the authentication service."
                _state.update { it.copy(isLoading = false, isVerifyingConnection = false, errorMessage = message ?: "Authentication failed.") }
            } finally {
                authenticationInFlight.set(false)
                _state.update { if (it.isLoading) it.copy(isLoading = false, isVerifyingConnection = false) else it }
            }
        }
    }

    private fun validateCredentials(email: String, password: String): String? {
        if (email.isBlank() || password.isBlank()) return "Enter your email and password."
        val emailPattern = Regex("^[A-Za-z0-9+_.-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$")
        if (!emailPattern.matches(email.trim())) return "Enter a valid email address."
        if (password.length < 8) return "Password must be at least 8 characters."
        return null
    }
}
