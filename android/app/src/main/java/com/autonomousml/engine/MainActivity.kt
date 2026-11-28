package com.autonomousml.engine

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.viewModels
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import com.autonomousml.engine.auth.AuthViewModel
import com.autonomousml.engine.auth.AuthenticationScreen
import com.autonomousml.engine.ui.theme.AutonomousMlTheme

class MainActivity : ComponentActivity() {
    private val authViewModel: AuthViewModel by viewModels()

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        setContent {
            val state by authViewModel.state.collectAsState()
            AutonomousMlTheme {
                AuthenticationScreen(
                    state = state,
                    onSignIn = authViewModel::signIn,
                    onRegister = authViewModel::register,
                    onForgotPassword = authViewModel::showPasswordRecoveryUnavailable,
                    onSignOut = authViewModel::signOut,
                )
            }
        }
    }
}
