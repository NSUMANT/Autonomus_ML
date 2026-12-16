package com.autonomousml.engine

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.compose.runtime.getValue
import com.autonomousml.engine.auth.AuthViewModel
import com.autonomousml.engine.auth.AuthenticationScreen
import com.autonomousml.engine.auth.SecureSessionStore
import com.autonomousml.engine.auth.WorkspaceScreen
import com.autonomousml.engine.ui.theme.AutonomousMlTheme

class MainActivity : ComponentActivity() {
    private val authViewModel: AuthViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        authViewModel.restoreSession(SecureSessionStore(applicationContext))
        setContent {
            val state by authViewModel.state.collectAsStateWithLifecycle()
            val user = state.user
            val accessToken = state.accessToken
            AutonomousMlTheme {
                if (user == null && state.isLoading) {
                    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
                } else if (user == null || accessToken == null) {
                    AuthenticationScreen(
                        state = state,
                        onSignIn = authViewModel::signIn,
                        onRegister = authViewModel::register,
                        onForgotPassword = authViewModel::showPasswordRecoveryUnavailable,
                    )
                } else {
                    WorkspaceScreen(user = user, accessToken = accessToken, onSignOut = authViewModel::signOut)
                }
            }
        }
    }
}
