package com.autonomousml.engine.auth

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.NavigationBar
import androidx.compose.material3.NavigationBarItem
import androidx.compose.material3.Scaffold
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.autonomousml.engine.data.remote.DatasetDto
import com.autonomousml.engine.data.remote.UserDto
import com.autonomousml.engine.ui.theme.Palette

private enum class WorkspaceTab(val label: String, val glyph: String) {
    Home("Home", "⌂"),
    Monitoring("Monitor", "⌁"),
    Models("Models", "▣"),
    Notifications("Alerts", "♧"),
    Profile("Profile", "●"),
}

@Composable
fun WorkspaceScreen(
    user: UserDto,
    accessToken: String,
    onSignOut: () -> Unit,
    workspaceViewModel: WorkspaceViewModel = viewModel(),
) {
    var selectedTab by rememberSaveable { mutableStateOf(WorkspaceTab.Home) }
    val workspaceState by workspaceViewModel.state.collectAsStateWithLifecycle()
    DisposableEffect(accessToken) {
        onDispose { workspaceViewModel.clear() }
    }
    LaunchedEffect(accessToken) { workspaceViewModel.loadDatasets(accessToken) }
    LaunchedEffect(workspaceState.sessionExpired) { if (workspaceState.sessionExpired) onSignOut() }

    Scaffold(
        containerColor = Palette.Background,
        bottomBar = {
            NavigationBar(containerColor = Palette.Surface) {
                WorkspaceTab.entries.forEach { tab ->
                    NavigationBarItem(
                        selected = selectedTab == tab,
                        onClick = { selectedTab = tab },
                        icon = { Text(tab.glyph, style = MaterialTheme.typography.titleMedium) },
                        label = { Text(tab.label, style = MaterialTheme.typography.labelSmall) },
                    )
                }
            }
        },
    ) { innerPadding ->
        Column(
            modifier = Modifier
                .fillMaxSize()
                .padding(innerPadding)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 20.dp, vertical = 22.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            when (selectedTab) {
                WorkspaceTab.Home -> HomeScreen(user, workspaceState, onRetryDatasets = { workspaceViewModel.loadDatasets(accessToken, force = true) })
                WorkspaceTab.Monitoring -> MonitoringEmptyScreen()
                WorkspaceTab.Models -> ModelsEmptyScreen()
                WorkspaceTab.Notifications -> NotificationsEmptyScreen()
                WorkspaceTab.Profile -> ProfileScreen(user, onSignOut)
            }
        }
    }
}

@Composable
private fun HomeScreen(user: UserDto, state: WorkspaceUiState, onRetryDatasets: () -> Unit) {
    PageHeader(title = "Welcome, ${user.username}", subtitle = "Your ML workspace at a glance.")
    BackendNotice("Dataset information is fetched from your shared account. Other services are not available yet.")
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        CountCard("Datasets", if (state.isLoadingDatasets) "…" else if (state.datasetError != null) "—" else state.datasets.size.toString(), Modifier.weight(1f))
        CountCard("Saved models", "—", Modifier.weight(1f))
    }
    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        CountCard("Active jobs", "—", Modifier.weight(1f))
        CountCard("Notifications", "—", Modifier.weight(1f))
    }
    DatasetListSection(state, onRetryDatasets)
    EmptyCard(
        title = "Activity history unavailable",
        message = "The backend does not yet provide an activity-history API.",
    )
}

@Composable
private fun DatasetListSection(state: WorkspaceUiState, onRetry: () -> Unit) {
    Text("Your datasets", style = MaterialTheme.typography.titleMedium, color = Palette.Ink, fontWeight = FontWeight.SemiBold)
    when {
        state.isLoadingDatasets -> Text("Loading your datasets…", style = MaterialTheme.typography.bodyMedium, color = Palette.Muted)
        state.datasetError != null -> EmptyCard("Could not load datasets", state.datasetError, retry = onRetry)
        state.datasets.isEmpty() -> EmptyCard("No datasets uploaded yet", "Datasets you upload through the website will appear here for this account.")
        else -> state.datasets.forEach { DatasetCard(it) }
    }
}

@Composable
private fun DatasetCard(dataset: DatasetDto) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(12.dp),
        colors = CardDefaults.cardColors(containerColor = Palette.Surface),
        border = androidx.compose.foundation.BorderStroke(1.dp, Palette.Border),
    ) {
        Column(modifier = Modifier.padding(15.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
            Text(dataset.name, style = MaterialTheme.typography.titleSmall, color = Palette.Ink, fontWeight = FontWeight.SemiBold)
            Text("${dataset.rowCount} rows · ${dataset.columnCount} columns · ${(dataset.fileSize / 1024).coerceAtLeast(1)} KB", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
            Text(dataset.columns.joinToString { it.name }, style = MaterialTheme.typography.labelSmall, color = Palette.DeepGreen, maxLines = 2)
        }
    }
}

@Composable
private fun MonitoringEmptyScreen() {
    PageHeader("System Monitoring", "Review jobs, performance, drift, and activity.")
    BackendNotice("Monitoring APIs are not implemented. No job, metric, or alert records are being shown.")
    EmptyCard("Job data unavailable", "The backend does not yet provide job or progress APIs.")
    EmptyCard("Performance data unavailable", "Model and monitoring APIs are not implemented; no performance records have been queried.")
    EmptyCard("Drift monitoring unavailable", "The backend does not yet provide drift detection or alert APIs.")
    EmptyCard("Monitoring activity unavailable", "The backend does not yet provide activity history APIs.")
}

@Composable
private fun ModelsEmptyScreen() {
    PageHeader("Models", "Saved models and their versions.")
    BackendNotice("Model APIs are not implemented. No model records are available to display.")
    EmptyCard(
        title = "Model data unavailable",
        message = "The backend does not yet provide saved-model APIs. No model records have been queried.",
    )
}

@Composable
private fun NotificationsEmptyScreen() {
    PageHeader("Notifications", "Important training and system updates.")
    BackendNotice("Notification APIs are not implemented. No notifications have been queried.")
    EmptyCard("Notifications unavailable", "The backend does not yet provide a notification API; no notification records have been queried.")
}

@Composable
private fun ProfileScreen(user: UserDto, onSignOut: () -> Unit) {
    PageHeader("Profile", "Your current sign-in information.")
    BackendNotice("Profile details were fetched from the authenticated account.")
    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = Palette.Surface),
        border = androidx.compose.foundation.BorderStroke(1.dp, Palette.Border),
    ) {
        Column(modifier = Modifier.padding(18.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) {
            Surface(modifier = Modifier.size(44.dp), shape = CircleShape, color = Palette.Green.copy(alpha = .18f)) {
                androidx.compose.foundation.layout.Box(contentAlignment = Alignment.Center) {
                    Text(user.username.firstOrNull()?.uppercase() ?: "?", color = Palette.DeepGreen, fontWeight = FontWeight.SemiBold)
                }
            }
            Text(user.username, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, color = Palette.Ink)
            Text(user.email, style = MaterialTheme.typography.bodyMedium, color = Palette.Muted)
            Text("Shared account", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
        }
    }
    TextButton(onClick = onSignOut, modifier = Modifier.fillMaxWidth()) {
        Text("Sign out", color = Palette.DeepGreen, fontWeight = FontWeight.SemiBold)
    }
}

@Composable
private fun PageHeader(title: String, subtitle: String) {
    Text(title, style = MaterialTheme.typography.headlineSmall, color = Palette.Ink, fontWeight = FontWeight.SemiBold)
    Text(subtitle, style = MaterialTheme.typography.bodyMedium, color = Palette.Muted)
}

@Composable
private fun BackendNotice(message: String) {
    Text(
        message,
        modifier = Modifier.fillMaxWidth().background(Palette.Green.copy(alpha = .1f), RoundedCornerShape(9.dp)).padding(12.dp),
        style = MaterialTheme.typography.bodySmall,
        color = Palette.DeepGreen,
    )
}

@Composable
private fun CountCard(label: String, value: String, modifier: Modifier = Modifier) {
    Card(
        modifier = modifier,
        shape = RoundedCornerShape(12.dp),
        colors = CardDefaults.cardColors(containerColor = Palette.Surface),
        border = androidx.compose.foundation.BorderStroke(1.dp, Palette.Border),
    ) {
        Column(modifier = Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(label, style = MaterialTheme.typography.labelMedium, color = Palette.Muted)
            Text(value, style = MaterialTheme.typography.headlineSmall, color = Palette.DeepGreen, fontWeight = FontWeight.SemiBold)
        }
    }
}

@Composable
private fun EmptyCard(title: String, message: String, actionLabel: String? = null, retry: (() -> Unit)? = null) {
    Card(
        modifier = Modifier.fillMaxWidth(),
        shape = RoundedCornerShape(14.dp),
        colors = CardDefaults.cardColors(containerColor = Palette.Surface),
        border = androidx.compose.foundation.BorderStroke(1.dp, Palette.Border),
    ) {
        Column(
            modifier = Modifier.fillMaxWidth().padding(18.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.Center,
        ) {
            Surface(modifier = Modifier.size(38.dp), shape = RoundedCornerShape(11.dp), color = Palette.Green.copy(alpha = .13f)) {
                androidx.compose.foundation.layout.Box(contentAlignment = Alignment.Center) {
                    Text("· · ·", color = Palette.DeepGreen, fontWeight = FontWeight.Bold)
                }
            }
            Spacer(Modifier.height(10.dp))
            Text(title, style = MaterialTheme.typography.titleSmall, color = Palette.Ink, fontWeight = FontWeight.SemiBold)
            Spacer(Modifier.height(5.dp))
            Text(message, style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
            if (actionLabel != null) {
                Spacer(Modifier.height(8.dp))
                Text(actionLabel, style = MaterialTheme.typography.labelMedium, color = Palette.Muted)
            }
            if (retry != null) {
                Spacer(Modifier.height(8.dp))
                TextButton(onClick = retry) { Text("Retry", color = Palette.DeepGreen) }
            }
        }
    }
}
