package com.autonomousml.engine.ui.components

import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import com.autonomousml.engine.data.remote.BackendConnectionManager
import com.autonomousml.engine.data.remote.BackendConnectionMode
import com.autonomousml.engine.data.remote.BackendConnectionStatus
import com.autonomousml.engine.ui.theme.Palette
import kotlinx.coroutines.launch

@Composable
fun BackendConnectionSettingsDialog(onDismiss: () -> Unit) {
    val connection by BackendConnectionManager.state.collectAsState()
    val scope = rememberCoroutineScope()
    var lanUrl by rememberSaveable { mutableStateOf(connection.backendUrl) }
    var feedback by remember { mutableStateOf<String?>(null) }
    LaunchedEffect(connection.mode, connection.backendUrl) {
        if (connection.mode == BackendConnectionMode.Lan) lanUrl = connection.backendUrl
    }
    LaunchedEffect(connection.status, connection.message) {
        if (connection.status != BackendConnectionStatus.Checking) feedback = null
    }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("Developer connection") },
        text = {
            Column(
                Modifier.heightIn(max = 560.dp).verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                TechnicalLabel("${connection.mode.name.uppercase()} · ${connection.status.name.uppercase()}")
                Text("Effective URL: ${connection.backendUrl}", style = MaterialTheme.typography.bodySmall)
                TextButton(onClick = { feedback = "Trying USB first; the saved LAN endpoint is tried automatically if USB fails."; BackendConnectionManager.selectAutomatic() }, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) { Text("AUTOMATIC (USB, THEN SAVED LAN)") }
                TextButton(onClick = { feedback = null; BackendConnectionManager.selectUsb() }, modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp)) { Text("USB / EMULATOR REVERSE") }
                connection.lastSuccessfulConnection?.let {
                    Text("Last connected · ${formatConnectionTimestamp(it)}", style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)
                }
                (connection.message ?: feedback)?.let { Text(it, color = Palette.Error, style = MaterialTheme.typography.bodySmall) }
                OutlinedTextField(
                    value = lanUrl,
                    onValueChange = { lanUrl = it },
                    modifier = Modifier.fillMaxWidth(),
                    label = { Text("Trusted Mac LAN backend URL") },
                    placeholder = { Text("http://192.168.x.x:8000/") },
                    singleLine = true,
                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Uri),
                )
                Text("Use the current address printed by scripts/setup_android_debug.sh --lan-only. Both devices must share a trusted Wi-Fi network.", style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)
                TextButton(
                    onClick = {
                        feedback = BackendConnectionManager.selectLan(lanUrl)
                            ?: "Wi-Fi endpoint selected; checking service identity and readiness…"
                    },
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                ) { Text("SAVE AND USE WI-FI ADDRESS") }
                TextButton(
                    onClick = { scope.launch { BackendConnectionManager.checkConnection() } },
                    modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp),
                ) { Text(if (connection.status == BackendConnectionStatus.Checking) "CHECKING…" else "TEST CONNECTION / RETRY") }
            }
        },
        confirmButton = { TextButton(onClick = onDismiss) { Text("CLOSE") } },
    )
}

private fun formatConnectionTimestamp(value: String): String =
    runCatching { java.time.Instant.parse(value).atZone(java.time.ZoneId.systemDefault()).format(java.time.format.DateTimeFormatter.ofLocalizedDateTime(java.time.format.FormatStyle.MEDIUM)) }
        .getOrDefault(value)
