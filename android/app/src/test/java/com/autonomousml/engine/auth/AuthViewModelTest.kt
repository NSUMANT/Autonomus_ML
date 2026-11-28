package com.autonomousml.engine.auth

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.ExperimentalCoroutinesApi
import kotlinx.coroutines.test.StandardTestDispatcher
import kotlinx.coroutines.test.advanceTimeBy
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
        val viewModel = AuthViewModel()

        viewModel.signIn("not-an-email", "password")

        assertEquals("Enter a valid email address.", viewModel.state.value.errorMessage)
        assertNull(viewModel.state.value.user)
    }

    @Test
    fun registrationRejectsMismatchedPasswords() {
        val viewModel = AuthViewModel()

        viewModel.register("Sam", "sam@example.com", "secret", "different")

        assertEquals("Passwords do not match.", viewModel.state.value.errorMessage)
        assertNull(viewModel.state.value.user)
    }

    @Test
    fun validDemoSignInCompletesAndCanSignOut() = runTest(dispatcher) {
        val viewModel = AuthViewModel()

        viewModel.signIn("sam@example.com", "any-password")
        runCurrent()
        assertEquals(true, viewModel.state.value.isLoading)

        advanceTimeBy(300)
        runCurrent()
        assertEquals(DemoUser("sam", "sam@example.com"), viewModel.state.value.user)
        assertFalse(viewModel.state.value.isLoading)

        viewModel.signOut()
        assertNull(viewModel.state.value.user)
        assertEquals(AuthMode.SignIn, viewModel.state.value.mode)
    }
}
