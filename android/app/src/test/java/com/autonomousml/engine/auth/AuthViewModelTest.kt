package com.autonomousml.engine.auth

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.resetMain
import kotlinx.coroutines.test.runCurrent
import kotlinx.coroutines.test.runTest
import kotlinx.coroutines.test.setMain
import kotlinx.coroutines.CompletableDeferred
import kotlinx.coroutines.test.advanceUntilIdle
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Before
import org.junit.Test
import com.autonomousml.engine.data.remote.AccountRepository
import com.autonomousml.engine.data.remote.AuthResponse
import com.autonomousml.engine.data.remote.UserDto
import com.autonomousml.engine.data.remote.BackendCheckResult

@OptIn(ExperimentalCoroutinesApi::class)
class AuthViewModelTest {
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
    fun signInRejectsInvalidEmailWithoutAuthenticating() {
        val repository = FakeAccountRepository()
        val viewModel = AuthViewModel(repository) { BackendCheckResult(true) }

        viewModel.signIn("not-an-email", "password")

        assertEquals("Enter a valid email address.", viewModel.state.value.errorMessage)
        assertNull(viewModel.state.value.user)
        assertEquals(0, repository.loginCalls)
    }

    @Test
    fun registrationRejectsMismatchedPasswords() {
        val repository = FakeAccountRepository()
        val viewModel = AuthViewModel(repository) { BackendCheckResult(true) }

        viewModel.register("Sam", "sam@example.com", "secret123", "different")

        assertEquals("Passwords do not match.", viewModel.state.value.errorMessage)
        assertNull(viewModel.state.value.user)
        assertEquals(0, repository.registerCalls)
    }

    @Test
    fun successfulApiLoginLoadsCurrentUserAndSignOutClearsSession() = runTest(dispatcher) {
        val viewModel = AuthViewModel(FakeAccountRepository()) { BackendCheckResult(true) }

        viewModel.signIn("sam@example.com", "strong-password")
        runCurrent()
        assertEquals("Sam", viewModel.state.value.user?.username)
        assertEquals("token-a", viewModel.state.value.accessToken)
        assertFalse(viewModel.state.value.isLoading)

        viewModel.signOut()
        assertNull(viewModel.state.value.user)
        assertNull(viewModel.state.value.accessToken)
        assertEquals(AuthMode.SignIn, viewModel.state.value.mode)
    }

    @Test
    fun signInWaitsForReadinessBeforeSendingCredentials() = runTest(dispatcher) {
        val repository = FakeAccountRepository()
        val verification = CompletableDeferred<BackendCheckResult>()
        val viewModel = AuthViewModel(repository) { verification.await() }

        viewModel.signIn("sam@example.com", "strong-password")
        runCurrent()

        assertEquals(0, repository.loginCalls)
        assertEquals(true, viewModel.state.value.isLoading)
        assertEquals(true, viewModel.state.value.isVerifyingConnection)

        verification.complete(BackendCheckResult(true))
        advanceUntilIdle()
        assertEquals(1, repository.loginCalls)
        assertEquals("Sam", viewModel.state.value.user?.username)
    }

    @Test
    fun failedReadinessPreventsLoginAndShowsConnectionFailure() = runTest(dispatcher) {
        val repository = FakeAccountRepository()
        val viewModel = AuthViewModel(repository) {
            BackendCheckResult(false, "USB backend connection unavailable.")
        }

        viewModel.signIn("sam@example.com", "strong-password")
        advanceUntilIdle()

        assertEquals(0, repository.loginCalls)
        assertEquals("USB backend connection unavailable.", viewModel.state.value.errorMessage)
        assertEquals(false, viewModel.state.value.isLoading)
    }

    @Test
    fun rapidSignInClicksSubmitOnlyOnceWhileReadinessIsPending() = runTest(dispatcher) {
        val repository = FakeAccountRepository()
        val verification = CompletableDeferred<BackendCheckResult>()
        val viewModel = AuthViewModel(repository) { verification.await() }

        viewModel.signIn("sam@example.com", "strong-password")
        viewModel.signIn("sam@example.com", "strong-password")
        runCurrent()
        verification.complete(BackendCheckResult(true))
        advanceUntilIdle()

        assertEquals(1, repository.loginCalls)
    }

    private class FakeAccountRepository : AccountRepository {
        var registerCalls = 0
        var loginCalls = 0
        private val user = UserDto("id-a", "Sam", "sam@example.com", "2026-01-01T00:00:00Z")

        override suspend fun register(username: String, email: String, password: String): UserDto {
            registerCalls += 1
            return user
        }

        override suspend fun login(email: String, password: String): AuthResponse {
            loginCalls += 1
            return AuthResponse("token-a", "bearer", user)
        }

        override suspend fun currentUser(token: String) = user

    }
}
