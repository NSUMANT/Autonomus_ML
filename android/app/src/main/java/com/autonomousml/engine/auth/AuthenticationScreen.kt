package com.autonomousml.engine.auth

import androidx.compose.foundation.background
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.OutlinedTextFieldDefaults
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.togetherWith
import androidx.compose.animation.core.tween
import androidx.compose.foundation.border
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.unit.dp
import androidx.lifecycle.viewmodel.compose.viewModel
import com.autonomousml.engine.ui.theme.Palette
import com.autonomousml.engine.ui.components.TechnicalLabel
import com.autonomousml.engine.data.remote.BackendConnectionManager
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import kotlinx.coroutines.launch
import com.autonomousml.engine.R

@Composable
fun AuthenticationScreen(
    state: AuthUiState,
    onSignIn: (String, String) -> Unit,
    onRegister: (String, String, String, String) -> Unit,
    onForgotPassword: () -> Unit,
    viewModel: AuthViewModel = viewModel(),
) {
    Surface(modifier = Modifier.fillMaxSize(), color = Palette.Background) {
        androidx.compose.foundation.layout.Box(
            Modifier.fillMaxSize().background(
                Brush.radialGradient(
                    colors = listOf(Palette.Accent.copy(alpha = .12f), Palette.Background.copy(alpha = .01f), Palette.Background),
                    radius = 820f,
                ),
            ),
        ) {
        AuthForm(
                state = state,
                onModeChange = viewModel::switchMode,
                onSignIn = onSignIn,
                onRegister = onRegister,
                onForgotPassword = onForgotPassword,
            )
        }
    }
}

@Composable
fun SessionRecoveryScreen(message: String, onRetry: () -> Unit, onSignOut: () -> Unit) {
    val connection by BackendConnectionManager.state.collectAsStateWithLifecycle()
    Surface(modifier = Modifier.fillMaxSize(), color = Palette.Background) {
        androidx.compose.foundation.layout.Box(Modifier.fillMaxSize().background(Brush.radialGradient(listOf(Palette.Accent.copy(alpha = .1f), Palette.Background), radius = 800f)), contentAlignment = Alignment.Center) {
            Column(
                modifier = Modifier.fillMaxWidth().widthIn(max = 460.dp).padding(22.dp)
                    .clip(RoundedCornerShape(12.dp)).background(Palette.Surface)
                    .border(BorderStroke(1.dp, Palette.Border), RoundedCornerShape(12.dp)).padding(22.dp),
                verticalArrangement = Arrangement.spacedBy(13.dp),
                horizontalAlignment = Alignment.Start,
            ) {
                Image(painterResource(R.drawable.brand_orbit_white), contentDescription = "AutonomousML orbital logo", modifier = Modifier.size(52.dp), contentScale = ContentScale.Fit)
                TechnicalLabel("AUTONOMOUSML · CONNECTION", color = Palette.AccentSoft)
                Text("Reconnect to your workspace.", style = MaterialTheme.typography.displaySmall, color = Palette.Ink)
                Text("${connection.status.name.uppercase()} · $message", color = Palette.Error, style = MaterialTheme.typography.bodyMedium)
                Button(onClick = onRetry, modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp), shape = RoundedCornerShape(6.dp), colors = ButtonDefaults.buttonColors(containerColor = Palette.Primary)) {
                    Text("RETRY CONNECTION", style = MaterialTheme.typography.labelLarge)
                }
                TextButton(onClick = onSignOut, modifier = Modifier.heightIn(min = 48.dp)) { Text("SIGN IN WITH ANOTHER ACCOUNT", color = Palette.AccentSoft, style = MaterialTheme.typography.labelSmall) }
            }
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
    val connection by BackendConnectionManager.state.collectAsStateWithLifecycle()
    val connectionScope = rememberCoroutineScope()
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
        Column(
            Modifier.fillMaxWidth().widthIn(max = 460.dp)
                .clip(RoundedCornerShape(12.dp))
                .background(Palette.Surface)
                .border(BorderStroke(1.dp, Palette.Border), RoundedCornerShape(12.dp))
                .padding(horizontal = 22.dp, vertical = 23.dp),
            verticalArrangement = Arrangement.spacedBy(13.dp),
        ) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                Image(
                    painter = painterResource(R.drawable.brand_orbit_white),
                    contentDescription = "AutonomousML orbital logo",
                    modifier = Modifier.size(48.dp),
                    contentScale = ContentScale.Fit,
                )
                Column(verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Text("AUTONOMOUS ML", style = MaterialTheme.typography.titleSmall, color = Palette.Ink)
                    TechnicalLabel("ENGINEER · WORKSPACE", color = Palette.SecondaryInk)
                }
            }
            Spacer(Modifier.height(4.dp))
            AnimatedContent(
                targetState = registering,
                transitionSpec = { fadeIn(tween(190)) togetherWith fadeOut(tween(130)) },
                label = "authentication-mode-heading",
            ) { isRegistering ->
                Column(verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    TechnicalLabel(if (isRegistering) "CREATE ACCOUNT / 01" else "SECURE ACCESS / 01", color = Palette.AccentSoft)
                    Text(if (isRegistering) "Create your workspace." else "Intelligence, refined.", style = MaterialTheme.typography.displaySmall)
                    Text(
                        if (isRegistering) "A shared environment for your models and training." else "Sign in to continue to your model workspace.",
                        style = MaterialTheme.typography.bodyMedium,
                        color = Palette.SecondaryInk,
                    )
                }
            }
            Spacer(Modifier.height(3.dp))
            val connectionLabel = when (connection.status) {
                com.autonomousml.engine.data.remote.BackendConnectionStatus.Connected -> "CONNECTED"
                com.autonomousml.engine.data.remote.BackendConnectionStatus.Checking -> "VERIFYING CONNECTION"
                com.autonomousml.engine.data.remote.BackendConnectionStatus.Disconnected -> "BACKEND UNAVAILABLE"
            }
            val connectionColor = when (connection.status) {
                com.autonomousml.engine.data.remote.BackendConnectionStatus.Connected -> Palette.Success
                com.autonomousml.engine.data.remote.BackendConnectionStatus.Checking -> Palette.SecondaryInk
                com.autonomousml.engine.data.remote.BackendConnectionStatus.Disconnected -> Palette.Error
            }
            Surface(shape = RoundedCornerShape(6.dp), color = Palette.SurfaceRaised, border = BorderStroke(1.dp, Palette.Border)) {
                Row(Modifier.fillMaxWidth().padding(horizontal = 11.dp, vertical = 8.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    androidx.compose.foundation.layout.Box(Modifier.size(6.dp).background(connectionColor, RoundedCornerShape(50)))
                    TechnicalLabel(connectionLabel, modifier = Modifier.weight(1f), color = connectionColor)
                    if (connection.status == com.autonomousml.engine.data.remote.BackendConnectionStatus.Disconnected) {
                        TextButton(onClick = { connectionScope.launch { BackendConnectionManager.checkConnection() } }, modifier = Modifier.heightIn(min = 40.dp)) {
                            Text("RETRY", color = Palette.AccentSoft, style = MaterialTheme.typography.labelSmall)
                        }
                    }
                }
            }
            if (connection.status == com.autonomousml.engine.data.remote.BackendConnectionStatus.Disconnected) {
                Text(connection.message ?: "Unable to connect to the backend.", color = Palette.Error, style = MaterialTheme.typography.bodySmall)
            }

            if (registering) AuthField(value = username, onValueChange = { username = it }, label = "Username")
            AuthField(value = email, onValueChange = { email = it }, label = "Email address")
            AuthField(value = password, onValueChange = { password = it }, label = "Password", password = true,
                passwordVisible = passwordVisible, onTogglePassword = { passwordVisible = !passwordVisible })
            if (registering) AuthField(value = confirmPassword, onValueChange = { confirmPassword = it }, label = "Confirm password", password = true,
                passwordVisible = passwordVisible, onTogglePassword = { passwordVisible = !passwordVisible })
            else TextButton(onClick = onForgotPassword, modifier = Modifier.align(Alignment.End).heightIn(min = 48.dp)) {
                Text("PASSWORD RECOVERY", color = Palette.Ink, style = MaterialTheme.typography.labelSmall)
            }

            state.errorMessage?.takeUnless { it == connection.message && connection.status == com.autonomousml.engine.data.remote.BackendConnectionStatus.Disconnected }?.let {
                ErrorMessage(it)
                TextButton(onClick = { if (registering) onRegister(username, email, password, confirmPassword) else onSignIn(email, password) }, modifier = Modifier.heightIn(min = 48.dp)) { Text("RETRY", style = MaterialTheme.typography.labelSmall) }
            }
            state.message?.let { InfoMessage(it) }
            Button(onClick = { if (registering) onRegister(username, email, password, confirmPassword) else onSignIn(email, password) },
                enabled = !state.isLoading, modifier = Modifier.fillMaxWidth().heightIn(min = 52.dp), shape = RoundedCornerShape(6.dp),
                colors = ButtonDefaults.buttonColors(containerColor = Palette.Primary, contentColor = Palette.OnPrimary)) {
                if (state.isLoading) CircularProgressIndicator(Modifier.size(20.dp), color = Palette.Surface, strokeWidth = 2.dp)
                else Text(if (registering) "CREATE ACCOUNT" else "SIGN IN", style = MaterialTheme.typography.labelLarge, color = Palette.OnPrimary)
            }
            if (state.isLoading && state.isVerifyingConnection) Text("VERIFYING CONNECTION BEFORE SIGN-IN", color = Palette.SecondaryInk, style = MaterialTheme.typography.labelSmall)
            Row(Modifier.align(Alignment.CenterHorizontally), verticalAlignment = Alignment.CenterVertically) {
                Text(if (registering) "Already have an account?" else "New to AutonomousML?", color = Palette.SecondaryInk)
                TextButton(onClick = { onModeChange(if (registering) AuthMode.SignIn else AuthMode.Register) }, modifier = Modifier.heightIn(min = 48.dp)) {
                    Text(if (registering) "SIGN IN" else "CREATE ACCOUNT", color = Palette.Ink, style = MaterialTheme.typography.labelSmall)
                }
            }
            Text("Your account is shared with the AutonomousML web workspace.", style = MaterialTheme.typography.labelSmall, color = Palette.SecondaryInk)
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
            shape = RoundedCornerShape(6.dp),
            placeholder = { Text(if (label == "Email address") "you@example.com" else "Enter $label", color = Palette.SecondaryInk) },
            visualTransformation = if (password && !passwordVisible) PasswordVisualTransformation() else VisualTransformation.None,
            trailingIcon = if (password) {
                { TextButton(onClick = onTogglePassword, modifier = Modifier.heightIn(min = 48.dp)) { Text(if (passwordVisible) "HIDE" else "SHOW", color = Palette.Ink, style = MaterialTheme.typography.labelSmall) } }
            } else null,
            colors = OutlinedTextFieldDefaults.colors(
                focusedBorderColor = Palette.Accent,
                unfocusedBorderColor = Palette.Border,
                focusedContainerColor = Palette.Background,
                unfocusedContainerColor = Palette.Background,
                focusedTextColor = Palette.Ink,
                unfocusedTextColor = Palette.Ink,
                cursorColor = Palette.AccentSoft,
                focusedLabelColor = Palette.AccentSoft,
                unfocusedLabelColor = Palette.SecondaryInk,
            ),
        )
    }
}

@Composable
private fun ErrorMessage(message: String) {
    Text(message, modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).background(Palette.Error.copy(alpha = .11f)).border(1.dp, Palette.Error.copy(alpha = .24f), RoundedCornerShape(6.dp)).padding(11.dp), color = Palette.Error, style = MaterialTheme.typography.bodySmall)
}

@Composable
private fun InfoMessage(message: String) {
    Text(message, modifier = Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).background(Palette.Success.copy(alpha = .1f)).border(1.dp, Palette.Success.copy(alpha = .22f), RoundedCornerShape(6.dp)).padding(11.dp), color = Palette.Success, style = MaterialTheme.typography.bodySmall)
}
