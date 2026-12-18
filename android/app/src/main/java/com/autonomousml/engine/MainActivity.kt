package com.autonomousml.engine

import android.os.Bundle
import android.graphics.Color
import androidx.lifecycle.lifecycleScope
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.enableEdgeToEdge
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.runtime.mutableStateOf
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import com.autonomousml.engine.auth.AuthViewModel
import com.autonomousml.engine.auth.AuthenticationScreen
import com.autonomousml.engine.auth.SecureSessionStore
import com.autonomousml.engine.auth.SessionRecoveryScreen
import com.autonomousml.engine.auth.WorkspaceScreen
import com.autonomousml.engine.data.remote.BackendConnectionManager
import com.autonomousml.engine.ui.theme.AutonomousMlTheme
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {
    private val authViewModel: AuthViewModel by viewModels()
    private var initialRestoreStarted = false
    private var trainingJobId by mutableStateOf<String?>(null)
    private var notificationId by mutableStateOf<String?>(null)

    companion object {
        const val EXTRA_TRAINING_JOB_ID = "training_job_id"
        const val EXTRA_NOTIFICATION_ID = "notification_id"
    }

    override fun onStart() {
        super.onStart()
        BackendConnectionManager.startForegroundRecovery()
        if (initialRestoreStarted) {
            lifecycleScope.launch {
                if (BackendConnectionManager.checkConnection().connected) authViewModel.retrySessionOnForeground()
            }
        }
    }

    override fun onStop() {
        BackendConnectionManager.stopForegroundRecovery()
        super.onStop()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        BackendConnectionManager.initialize(applicationContext)
        val systemBarSurface = Color.rgb(250, 250, 248)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.light(systemBarSurface, systemBarSurface),
            navigationBarStyle = SystemBarStyle.light(systemBarSurface, systemBarSurface),
        )
        trainingJobId = intent.getStringExtra(EXTRA_TRAINING_JOB_ID)
        notificationId = intent.getStringExtra(EXTRA_NOTIFICATION_ID)
        lifecycleScope.launch {
            BackendConnectionManager.checkConnection()
            authViewModel.restoreSession(SecureSessionStore(applicationContext))
            initialRestoreStarted = true
        }
        setContent {
            val state by authViewModel.state.collectAsStateWithLifecycle()
            val user = state.user
            val accessToken = state.accessToken
            AutonomousMlTheme {
                if (user == null && state.isLoading) {
                    Box(Modifier.fillMaxSize(), contentAlignment = Alignment.Center) { CircularProgressIndicator() }
                } else if (user == null && accessToken != null) {
                    SessionRecoveryScreen(
                        message = state.errorMessage ?: "Could not restore your saved session.",
                        onRetry = {
                            lifecycleScope.launch {
                                if (BackendConnectionManager.checkConnection().connected) {
                                    authViewModel.restoreSession(SecureSessionStore(applicationContext))
                                }
                            }
                        },
                        onSignOut = authViewModel::signOut,
                    )
                } else if (user == null || accessToken == null) {
                    AuthenticationScreen(
                        state = state,
                        onSignIn = authViewModel::signIn,
                        onRegister = authViewModel::register,
                        onForgotPassword = authViewModel::showPasswordRecoveryUnavailable,
                    )
                } else {
                    WorkspaceScreen(user = user, accessToken = accessToken, onSignOut = authViewModel::signOut,
                        initialJobId = trainingJobId, initialNotificationId = notificationId)
                }
            }
        }
    }

    override fun onNewIntent(intent: android.content.Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        trainingJobId = intent.getStringExtra(EXTRA_TRAINING_JOB_ID)
        notificationId = intent.getStringExtra(EXTRA_NOTIFICATION_ID)
    }
}
