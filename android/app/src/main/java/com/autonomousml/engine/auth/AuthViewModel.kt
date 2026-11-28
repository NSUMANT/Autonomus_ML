package com.autonomousml.engine.auth

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class DemoUser(val username: String, val email: String)

data class AuthUiState(
    val mode: AuthMode = AuthMode.SignIn,
    val isLoading: Boolean = false,
    val errorMessage: String? = null,
    val message: String? = null,
    val user: DemoUser? = null,
)

enum class AuthMode { SignIn, Register }

class AuthViewModel : ViewModel() {
    private val _state = MutableStateFlow(AuthUiState())
    val state: StateFlow<AuthUiState> = _state.asStateFlow()

    fun switchMode(mode: AuthMode) {
        _state.update { it.copy(mode = mode, errorMessage = null, message = null) }
    }

    fun signIn(email: String, password: String) {
        val validationError = validateCredentials(email, password)
        if (validationError != null) {
            _state.update { it.copy(errorMessage = validationError, message = null) }
            return
        }
        authenticate(DemoUser(email.trim().substringBefore('@'), email.trim()))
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
        authenticate(DemoUser(username.trim(), email.trim()))
    }

    fun clearMessage() = _state.update { it.copy(message = null) }

    fun showPasswordRecoveryUnavailable() {
        _state.update { it.copy(message = "Password recovery is unavailable in this frontend demonstration.") }
    }

    fun signOut() {
        _state.value = AuthUiState()
    }

    private fun authenticate(user: DemoUser) {
        viewModelScope.launch {
            _state.update { it.copy(isLoading = true, errorMessage = null, message = null) }
            delay(300)
            _state.update {
                it.copy(
                    isLoading = false,
                    user = user,
                    message = "Demo sign-in complete. No account was verified with a server.",
                )
            }
        }
    }

    private fun validateCredentials(email: String, password: String): String? {
        if (email.isBlank() || password.isBlank()) return "Enter your email and password."
        val emailPattern = Regex("^[A-Za-z0-9+_.-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}$")
        if (!emailPattern.matches(email.trim())) {
            return "Enter a valid email address."
        }
        return null
    }
}
