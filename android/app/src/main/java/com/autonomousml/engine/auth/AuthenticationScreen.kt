package com.autonomousml.engine.auth

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.autonomousml.engine.ui.theme.Palette

@Composable
fun AuthenticationScreen(
    state: AuthUiState,
    onSignIn: (String, String) -> Unit,
    onRegister: (String, String, String, String) -> Unit,
    onForgotPassword: () -> Unit,
    viewModel: AuthViewModel = viewModel(),
) {
    Surface(modifier = Modifier.fillMaxSize(), color = Palette.Background) {
        AuthForm(
                state = state,
                onModeChange = viewModel::switchMode,
                onSignIn = onSignIn,
                onRegister = onRegister,
                onForgotPassword = onForgotPassword,
            )
    }
}

@Composable
fun SessionRecoveryScreen(message: String, onRetry: () -> Unit, onSignOut: () -> Unit) {
    Surface(modifier = Modifier.fillMaxSize(), color = Palette.Background) {
        Column(
            modifier = Modifier.fillMaxSize().padding(24.dp),
            verticalArrangement = Arrangement.Center,
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Text("Reconnect to your workspace", style = MaterialTheme.typography.headlineSmall, color = Palette.Ink, fontWeight = FontWeight.SemiBold)
            Text(message, modifier = Modifier.padding(vertical = 16.dp), color = Palette.Error)
            Button(onClick = onRetry, modifier = Modifier.fillMaxWidth().height(50.dp), colors = ButtonDefaults.buttonColors(containerColor = Palette.DeepGreen)) {
                Text("Retry")
            }
            TextButton(onClick = onSignOut) { Text("Sign in with another account", color = Palette.DeepGreen) }
        }
    }
}

@Composable
private fun AuthForm(
    state: AuthUiState,
    onModeChange: (AuthMode) -> Unit,
    onSignIn: (String, String) -> Unit,
    onRegister: (String, String, String, String) -> Unit,
    onForgotPassword: () -> Unit,
) {
    var username by rememberSaveable { mutableStateOf("") }
    var email by rememberSaveable { mutableStateOf("") }
    var password by rememberSaveable { mutableStateOf("") }
    var confirmPassword by rememberSaveable { mutableStateOf("") }
    var passwordVisible by rememberSaveable { mutableStateOf(false) }
    val registering = state.mode == AuthMode.Register

    Column(
        modifier = Modifier
            .fillMaxSize()
            .verticalScroll(rememberScrollState())
            .imePadding()
            .padding(horizontal = 24.dp, vertical = 30.dp),
        verticalArrangement = Arrangement.Center,
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Surface(
            modifier = Modifier.fillMaxWidth().widthIn(max = 460.dp),
            shape = RoundedCornerShape(20.dp),
            color = Palette.Surface,
            shadowElevation = 3.dp,
            border = androidx.compose.foundation.BorderStroke(1.dp, Palette.Border),
        ) {
            Column(modifier = Modifier.padding(24.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    BrandMark()
                    Spacer(Modifier.width(10.dp))
                    Text("autonomous", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                    Text("ml", style = MaterialTheme.typography.titleMedium, color = Palette.Muted)
                }
                Spacer(Modifier.height(3.dp))
                Text("YOUR ML WORKSPACE", style = MaterialTheme.typography.labelSmall, color = Palette.Green)
                Text(
                    text = if (registering) "Create your account" else "Welcome back",
                    style = MaterialTheme.typography.headlineSmall,
                    fontWeight = FontWeight.SemiBold,
                    color = Palette.Ink,
                )
                Text(
                    text = if (registering) "Get started with your Autonomous ML workspace." else "Sign in to continue to your workspace.",
                    style = MaterialTheme.typography.bodyMedium,
                    color = Palette.Muted,
                )

                if (registering) {
                    AuthField(value = username, onValueChange = { username = it }, label = "Username")
                }
                AuthField(value = email, onValueChange = { email = it }, label = "Email address")
                AuthField(
                    value = password,
                    onValueChange = { password = it },
                    label = "Password",
                    password = true,
                    passwordVisible = passwordVisible,
                    onTogglePassword = { passwordVisible = !passwordVisible },
                )
                if (registering) {
                    AuthField(
                        value = confirmPassword,
                        onValueChange = { confirmPassword = it },
                        label = "Confirm password",
                        password = true,
                        passwordVisible = passwordVisible,
                        onTogglePassword = { passwordVisible = !passwordVisible },
                    )
                } else {
                    TextButton(onClick = onForgotPassword, modifier = Modifier.align(Alignment.End)) {
                        Text("Forgot password?", color = Palette.DeepGreen)
                    }
                }

                state.errorMessage?.let {
                    ErrorMessage(it)
                    TextButton(onClick = {
                        if (registering) onRegister(username, email, password, confirmPassword)
                        else onSignIn(email, password)
                    }) { Text("Retry") }
                }
                state.message?.let { InfoMessage(it) }

                Button(
                    onClick = {
                        if (registering) onRegister(username, email, password, confirmPassword)
                        else onSignIn(email, password)
                    },
                    enabled = !state.isLoading,
                    modifier = Modifier.fillMaxWidth().height(50.dp),
                    shape = RoundedCornerShape(10.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = Palette.DeepGreen),
                ) {
                    if (state.isLoading) {
                        CircularProgressIndicator(modifier = Modifier.size(20.dp), color = Palette.Surface, strokeWidth = 2.dp)
                    } else {
                        Text(if (registering) "Create account" else "Sign in", fontWeight = FontWeight.SemiBold)
                    }
                }

                Row(modifier = Modifier.align(Alignment.CenterHorizontally), verticalAlignment = Alignment.CenterVertically) {
                    Text(if (registering) "Already have an account?" else "New to Autonomous ML?", color = Palette.Muted)
                    TextButton(onClick = { onModeChange(if (registering) AuthMode.SignIn else AuthMode.Register) }) {
                        Text(if (registering) "Sign in" else "Create account", color = Palette.DeepGreen, fontWeight = FontWeight.SemiBold)
                    }
                }

                Text(
                    "Accounts are shared with the web application. Use a secure API URL outside local development.",
                    style = MaterialTheme.typography.labelSmall,
                    color = Palette.Muted,
                )
            }
        }
    }
}

@Composable
private fun AuthField(
    value: String,
    onValueChange: (String) -> Unit,
    label: String,
    password: Boolean = false,
    passwordVisible: Boolean = false,
    onTogglePassword: () -> Unit = {},
) {
    Column(verticalArrangement = Arrangement.spacedBy(5.dp)) {
        Text(label, style = MaterialTheme.typography.labelMedium, color = Palette.Ink)
        OutlinedTextField(
            value = value,
            onValueChange = onValueChange,
            modifier = Modifier.fillMaxWidth(),
            singleLine = true,
            shape = RoundedCornerShape(9.dp),
            placeholder = { Text(if (label == "Email address") "you@example.com" else "Enter $label", color = Palette.Muted) },
            visualTransformation = if (password && !passwordVisible) PasswordVisualTransformation() else VisualTransformation.None,
            trailingIcon = if (password) {
                { TextButton(onClick = onTogglePassword) { Text(if (passwordVisible) "Hide" else "Show", color = Palette.DeepGreen) } }
            } else null,
        )
    }
}

@Composable
private fun BrandMark() {
    Row(horizontalArrangement = Arrangement.spacedBy(3.dp)) {
        Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Box(Modifier.size(10.dp).background(Palette.Green, RoundedCornerShape(3.dp)))
            Box(Modifier.size(10.dp).background(Palette.DeepGreen, RoundedCornerShape(3.dp)))
        }
        Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
            Box(Modifier.size(10.dp).background(Palette.Green.copy(alpha = .55f), RoundedCornerShape(3.dp)))
            Box(Modifier.size(10.dp).background(Palette.Green.copy(alpha = .75f), RoundedCornerShape(3.dp)))
        }
    }
}

@Composable
private fun ErrorMessage(message: String) {
    Text(message, modifier = Modifier.fillMaxWidth().background(Palette.Error.copy(alpha = .08f), RoundedCornerShape(8.dp)).padding(10.dp), color = Palette.Error, style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun InfoMessage(message: String) {
    Text(message, modifier = Modifier.fillMaxWidth().background(Palette.Green.copy(alpha = .1f), RoundedCornerShape(8.dp)).padding(10.dp), color = Palette.DeepGreen, style = MaterialTheme.typography.bodySmall)
}
