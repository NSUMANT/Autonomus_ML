package com.autonomousml.engine.auth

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
import org.junit.Before
import org.junit.Test
import com.autonomousml.engine.data.remote.AccountRepository
import com.autonomousml.engine.data.remote.AuthResponse
import com.autonomousml.engine.data.remote.DatasetListDto
import com.autonomousml.engine.data.remote.UserDto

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
        val viewModel = AuthViewModel(repository)

        viewModel.signIn("not-an-email", "password")

        assertEquals("Enter a valid email address.", viewModel.state.value.errorMessage)
        assertNull(viewModel.state.value.user)
        assertEquals(0, repository.loginCalls)
    }

    @Test
    fun registrationRejectsMismatchedPasswords() {
        val repository = FakeAccountRepository()
        val viewModel = AuthViewModel(repository)

        viewModel.register("Sam", "sam@example.com", "secret123", "different")

        assertEquals("Passwords do not match.", viewModel.state.value.errorMessage)
        assertNull(viewModel.state.value.user)
        assertEquals(0, repository.registerCalls)
    }

    @Test
    fun successfulApiLoginLoadsCurrentUserAndSignOutClearsSession() = runTest(dispatcher) {
        val viewModel = AuthViewModel(FakeAccountRepository())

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

        override suspend fun datasets(token: String) = DatasetListDto(emptyList(), 0)
    }
}
