package com.autonomousml.engine.auth

import android.animation.ValueAnimator
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.layout.WindowInsetsSides
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsFocusedAsState
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.runtime.*
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.saveable.rememberSaveableStateHolder
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.ui.text.input.KeyboardType
import kotlinx.coroutines.launch
import kotlinx.coroutines.isActive
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.repeatOnLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.platform.LocalContext
import com.autonomousml.engine.data.remote.BackendConnectionManager
import com.autonomousml.engine.data.remote.BackendConnectionStatus
import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import java.time.Instant
import java.time.OffsetDateTime
import java.time.ZoneId
import java.time.format.DateTimeFormatter
import java.time.format.FormatStyle
import java.time.temporal.ChronoUnit
import java.util.Locale
import androidx.core.content.ContextCompat
import com.autonomousml.engine.data.remote.*
import com.autonomousml.engine.monitoring.MonitoringUiState
import com.autonomousml.engine.monitoring.MonitoringViewModel
import com.autonomousml.engine.monitoring.displayJobStatus
import com.autonomousml.engine.monitoring.isActiveTrainingStatus
import com.autonomousml.engine.monitoring.isTerminalTrainingStatus
import com.autonomousml.engine.R
import com.autonomousml.engine.ui.theme.Palette
import com.autonomousml.engine.notifications.TrainingNotifications
import com.autonomousml.engine.ui.components.*

private enum class WorkspaceTab(val title: String, val glyph: String, val icon: EditorialIconKind) {
    Home("HOME", "⌂", EditorialIconKind.Home),
    Models("MODELS", "▣", EditorialIconKind.Layers),
    Training("TRAINING", "◷", EditorialIconKind.Activity),
    Notifications("ALERTS", "○", EditorialIconKind.Bell),
}

internal enum class RunFilter { All, Active, Completed, Failed }

internal fun filterRuns(jobs: List<MonitoringJobDto>, filter: RunFilter): List<MonitoringJobDto> = when (filter) {
    RunFilter.All -> jobs
    RunFilter.Active -> jobs.filter { isActiveTrainingStatus(it.status) }
    RunFilter.Completed -> jobs.filter { it.status.trim().lowercase() in setOf("completed", "partially_completed") }
    RunFilter.Failed -> jobs.filter { it.status.trim().lowercase() == "failed" }
}

@Composable
fun WorkspaceScreen(user: UserDto, accessToken: String, onSignOut: () -> Unit,
                    initialJobId: String? = null, initialNotificationId: String? = null,
                    monitoringViewModel: MonitoringViewModel = viewModel()) {
    var tab by rememberSaveable { mutableStateOf(if (initialJobId != null) WorkspaceTab.Training else WorkspaceTab.Home) }
    var showAccount by rememberSaveable { mutableStateOf(false) }
    var showConnectionDetails by rememberSaveable { mutableStateOf(false) }
    var runFilterName by rememberSaveable { mutableStateOf(RunFilter.All.name) }
    val state by monitoringViewModel.state.collectAsStateWithLifecycle()
    val connection by BackendConnectionManager.state.collectAsStateWithLifecycle()
    val lifecycleOwner = LocalLifecycleOwner.current
    val context = LocalContext.current
    val settingsScope = rememberCoroutineScope()
    val tabStateHolder = rememberSaveableStateHolder()
    val permissionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    LaunchedEffect(Unit) {
        TrainingNotifications.ensureChannel(context)
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            permissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }
    LaunchedEffect(state.loaded, state.notifications) { TrainingNotifications.notifyNewEvents(context, state.notifications, state.loaded) }
    var wasDisconnected by rememberSaveable { mutableStateOf(false) }
    LaunchedEffect(connection.status) {
        when (connection.status) {
            BackendConnectionStatus.Disconnected -> wasDisconnected = true
            BackendConnectionStatus.Connected -> if (wasDisconnected) {
                monitoringViewModel.refresh(accessToken)
                wasDisconnected = false
            }
            BackendConnectionStatus.Checking -> Unit
        }
    }
    LaunchedEffect(initialJobId, initialNotificationId, accessToken) {
        if (initialJobId != null) {
            tab = WorkspaceTab.Training
            monitoringViewModel.focusJob(initialJobId)
            initialNotificationId?.let { id ->
                TrainingNotifications.dismiss(context, id)
                monitoringViewModel.markRead(accessToken, id)
            }
        }
    }
    DisposableEffect(accessToken, lifecycleOwner) {
        val observer = LifecycleEventObserver { _, event ->
            if (event == Lifecycle.Event.ON_START) monitoringViewModel.startPolling(accessToken)
            if (event == Lifecycle.Event.ON_STOP) monitoringViewModel.stopPolling()
        }
        lifecycleOwner.lifecycle.addObserver(observer)
        if (lifecycleOwner.lifecycle.currentState.isAtLeast(Lifecycle.State.STARTED)) monitoringViewModel.startPolling(accessToken)
        onDispose { lifecycleOwner.lifecycle.removeObserver(observer); monitoringViewModel.clear() }
    }
    LaunchedEffect(state.sessionExpired) { if (state.sessionExpired) onSignOut() }
    Scaffold(
        containerColor = Palette.Background,
        contentWindowInsets = WindowInsets(0.dp, 0.dp, 0.dp, 0.dp),
        bottomBar = {
            MinimalBottomNavigation(
                items = WorkspaceTab.entries.map {
                    EditorialNavigationItem(
                        it.name,
                        it.title,
                        it.glyph,
                        icon = it.icon,
                        badgeCount = if (it == WorkspaceTab.Notifications) state.unreadCount else 0,
                    )
                },
                selectedKey = tab.name,
                onSelect = { key ->
                    val destination = WorkspaceTab.valueOf(key)
                    if (destination == WorkspaceTab.Training) {
                        runFilterName = RunFilter.All.name
                        monitoringViewModel.focusJob(null)
                    }
                    tab = destination
                },
                highlightKey = WorkspaceTab.Models.name,
            )
    }) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)
            .windowInsetsPadding(WindowInsets.safeDrawing.only(WindowInsetsSides.Top + WindowInsetsSides.Horizontal))
            .padding(horizontal = 22.dp, vertical = 10.dp)) {
            Row(Modifier.fillMaxWidth().heightIn(min = 46.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                    Image(painterResource(R.drawable.brand_orbit_black), contentDescription = "AutonomousML orbital logo", modifier = Modifier.size(23.dp))
                    Text("AUTONOMOUSML", style = MaterialTheme.typography.labelSmall.copy(color = Palette.Ink, fontSize = 10.sp), maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                }
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                    ConnectionStatusButton(connection.status, onClick = { showConnectionDetails = true })
                    IconButton(
                        onClick = { showAccount = true },
                        modifier = Modifier.sizeIn(minWidth = 48.dp, minHeight = 48.dp).semantics { contentDescription = "Account" },
                    ) {
                        EditorialIcon(EditorialIconKind.Account, Modifier.size(21.dp), Palette.Ink)
                    }
                }
            }
            if (connection.status == BackendConnectionStatus.Disconnected) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text(connection.message ?: "Backend unavailable. Your saved session is preserved.", Modifier.weight(1f), color = Palette.Error, style = MaterialTheme.typography.bodySmall)
                    TextButton(onClick = { settingsScope.launch { BackendConnectionManager.checkConnection() } }, modifier = Modifier.heightIn(min = 48.dp)) {
                        Text("RETRY", style = MaterialTheme.typography.labelSmall)
                    }
                }
            }
            Column(Modifier.weight(1f).fillMaxWidth()) {
                tabStateHolder.SaveableStateProvider(tab.name) {
                    when (tab) {
                        WorkspaceTab.Home -> HomePage(
                            state = state,
                            connection = connection,
                            refresh = { monitoringViewModel.refresh(accessToken) },
                            showModels = { tab = WorkspaceTab.Models },
                            showTraining = { filter ->
                                monitoringViewModel.focusJob(null)
                                runFilterName = filter.name
                                tab = WorkspaceTab.Training
                            },
                            openRun = { jobId ->
                                runFilterName = RunFilter.All.name
                                monitoringViewModel.focusJob(jobId)
                                tab = WorkspaceTab.Training
                            },
                        )
                        WorkspaceTab.Models -> ModelsPage(state, accessToken, monitoringViewModel) { tab = WorkspaceTab.Training }
                        WorkspaceTab.Training -> TrainingPage(state, accessToken, monitoringViewModel, RunFilter.valueOf(runFilterName))
                        WorkspaceTab.Notifications -> NotificationsPage(state, accessToken, monitoringViewModel) { event ->
                            runFilterName = RunFilter.All.name
                            monitoringViewModel.focusJob(event.entityId); tab = WorkspaceTab.Training
                        }
                    }
                }
            }
        }
    }
    if (showAccount) AlertDialog(onDismissRequest = { showAccount = false }, title = { Text("Your workspace") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                Text(user.username, fontWeight = FontWeight.SemiBold)
                Text(user.email, color = Palette.Muted)
            }
        },
        confirmButton = { TextButton(onClick = { showAccount = false; onSignOut() }) { Text("Sign out") } },
        dismissButton = { TextButton(onClick = { showAccount = false }) { Text("Close") } })
    if (showConnectionDetails) AlertDialog(
        onDismissRequest = { showConnectionDetails = false },
        title = { Text("Backend connection") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                ConnectionDetail("STATUS", connection.status.name)
                ConnectionDetail("METHOD", if (connection.mode == BackendConnectionMode.Usb) "USB / emulator bridge" else "Hosted backend")
                ConnectionDetail(
                    "AVAILABILITY",
                    when (connection.status) {
                        BackendConnectionStatus.Connected -> "Verified and ready"
                        BackendConnectionStatus.Checking -> "Checking readiness"
                        BackendConnectionStatus.Disconnected -> "Unavailable"
                    },
                )
                connection.lastSuccessfulConnection?.let { ConnectionDetail("LAST SUCCESS", formatLocalTimestamp(it)) }
                connection.message?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = if (connection.status == BackendConnectionStatus.Disconnected) Palette.Error else Palette.SecondaryInk) }
            }
        },
        confirmButton = {
            TextButton(
                enabled = connection.status != BackendConnectionStatus.Checking,
                onClick = { settingsScope.launch { BackendConnectionManager.checkConnection() } },
                modifier = Modifier.heightIn(min = 48.dp),
            ) { Text(if (connection.status == BackendConnectionStatus.Checking) "CHECKING…" else "RETRY CONNECTION", style = MaterialTheme.typography.labelSmall) }
        },
        dismissButton = { TextButton(onClick = { showConnectionDetails = false }, modifier = Modifier.heightIn(min = 48.dp)) { Text("CLOSE", style = MaterialTheme.typography.labelSmall) } },
    )
}

@Composable
private fun ConnectionStatusButton(status: BackendConnectionStatus, onClick: () -> Unit) {
    val targetColor = when (status) {
        BackendConnectionStatus.Connected -> Palette.Success
        BackendConnectionStatus.Checking -> Palette.SecondaryInk
        BackendConnectionStatus.Disconnected -> Palette.Error
    }
    val color by animateColorAsState(
        targetValue = targetColor,
        animationSpec = tween(150, easing = FastOutSlowInEasing),
        label = "backend-status-color",
    )
    val label = when (status) {
        BackendConnectionStatus.Connected -> "ONLINE"
        BackendConnectionStatus.Checking -> "CHECKING"
        BackendConnectionStatus.Disconnected -> "OFFLINE"
    }
    TextButton(
        onClick = onClick,
        modifier = Modifier.heightIn(min = 48.dp).semantics { contentDescription = "Backend connection: ${status.name}. Open connection details." },
    ) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(5.dp)) {
            Box(Modifier.size(6.dp).background(color, CircleShape))
            Text(label, style = MaterialTheme.typography.labelSmall.copy(fontSize = 9.sp), color = color, maxLines = 1)
        }
    }
}

@Composable
private fun ConnectionDetail(label: String, value: String) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.SpaceBetween) {
        TechnicalLabel(label, color = Palette.SecondaryInk)
        Spacer(Modifier.width(14.dp))
        Text(value, style = MaterialTheme.typography.bodySmall, color = Palette.Ink, modifier = Modifier.weight(1f), textAlign = androidx.compose.ui.text.style.TextAlign.End)
    }
}

@Composable
private fun HomePage(
    state: MonitoringUiState,
    connection: BackendConnectionState,
    refresh: () -> Unit,
    showModels: () -> Unit,
    showTraining: (RunFilter) -> Unit,
    openRun: (String) -> Unit,
) {
    val jobsAvailable = state.loaded && state.partialErrors.none { it.startsWith("Jobs:") }
    val modelsAvailable = state.loaded && state.partialErrors.none { it.startsWith("Models:") }
    val active = state.jobs.firstOrNull { isActiveTrainingStatus(it.status) }.takeIf { jobsAvailable }
    val connectionMessage = when {
        connection.status == BackendConnectionStatus.Disconnected || state.apiConnected == false -> "Backend connection unavailable."
        active != null -> "Model training in progress."
        state.isLoading -> "Loading workspace activity."
        connection.status == BackendConnectionStatus.Connected && state.loaded -> "Ready for your next experiment."
        else -> "Workspace details will appear when the backend is available."
    }
    var entered by rememberSaveable { mutableStateOf(false) }
    val entryProgress by animateFloatAsState(
        targetValue = if (entered) 1f else 0f,
        animationSpec = tween(230, easing = FastOutSlowInEasing),
        label = "home-entry",
    )
    LaunchedEffect(Unit) { entered = true }

    val lifecycleOwner = LocalLifecycleOwner.current
    val rotation = remember { Animatable(0f) }
    LaunchedEffect(lifecycleOwner, active != null) {
        if (!ValueAnimator.areAnimatorsEnabled()) {
            rotation.snapTo(0f)
            return@LaunchedEffect
        }
        lifecycleOwner.lifecycle.repeatOnLifecycle(Lifecycle.State.STARTED) {
            while (isActive) {
                rotation.animateTo(
                    targetValue = 360f,
                    animationSpec = tween(
                        durationMillis = if (active != null) 62_000 else 88_000,
                        easing = LinearEasing,
                    ),
                )
                rotation.snapTo(0f)
            }
        }
    }

    Column(
        Modifier.fillMaxSize().graphicsLayer {
            alpha = entryProgress
            translationY = (1f - entryProgress) * 7.dp.toPx()
        }.verticalScroll(rememberScrollState()),
        verticalArrangement = Arrangement.spacedBy(11.dp),
    ) {
        Spacer(Modifier.height(1.dp))
        TechnicalLabel("MODEL SYSTEMS  /  01", color = Palette.Ink)
        Text("Your workspace.", style = MaterialTheme.typography.headlineLarge)
        Text(connectionMessage, style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)

        Box(Modifier.fillMaxWidth().height(124.dp), contentAlignment = Alignment.Center) {
            AutonomousMlLogo(Modifier.size(124.dp).clip(CircleShape).graphicsLayer { rotationZ = rotation.value })
        }

        ErrorPanel(state, refresh)
        if (state.partialErrors.isNotEmpty() && state.error == null) {
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                Text("Some workspace data could not be loaded.", style = MaterialTheme.typography.bodySmall, color = Palette.Error, modifier = Modifier.weight(1f))
                TextButton(onClick = refresh, modifier = Modifier.heightIn(min = 48.dp)) { Text("RETRY", style = MaterialTheme.typography.labelSmall) }
            }
        }
        EditorialDivider()
        Text("Workspace overview", style = MaterialTheme.typography.titleMedium)
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            StatTile(
                label = "SAVED MODELS",
                value = if (modelsAvailable) state.models.size.toString() else "—",
                icon = EditorialIconKind.Layers,
                onClick = showModels,
                modifier = Modifier.weight(1f),
            )
            StatTile(
                label = "ACTIVE TRAINING",
                value = if (jobsAvailable) state.activeJobCount.toString() else "—",
                icon = EditorialIconKind.Activity,
                onClick = { showTraining(RunFilter.Active) },
                modifier = Modifier.weight(1f),
            )
        }
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            StatTile(
                label = "COMPLETED RUNS",
                value = if (jobsAvailable) state.completedJobCount.toString() else "—",
                icon = EditorialIconKind.CheckCircle,
                onClick = { showTraining(RunFilter.Completed) },
                modifier = Modifier.weight(1f),
            )
            StatTile(
                label = "FAILED RUNS",
                value = if (jobsAvailable) state.failedJobCount.toString() else "—",
                icon = EditorialIconKind.AlertCircle,
                onClick = { showTraining(RunFilter.Failed) },
                modifier = Modifier.weight(1f),
            )
        }

        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text("Recent Activity", style = MaterialTheme.typography.headlineSmall, modifier = Modifier.weight(1f))
            TextButton(onClick = { showTraining(RunFilter.All) }, modifier = Modifier.heightIn(min = 48.dp)) {
                Text("VIEW ALL", style = MaterialTheme.typography.labelSmall)
            }
        }
        val recent = if (jobsAvailable) state.jobs.take(3) else emptyList()
        if (recent.isEmpty()) {
            when {
                state.isLoading -> Text("Loading training runs…", style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk, modifier = Modifier.padding(vertical = 10.dp))
                !jobsAvailable && state.partialErrors.any { it.startsWith("Jobs:") } -> EditorialEmptyState("Activity unavailable.", "Training runs could not be loaded. Retry to check the backend again.")
                (state.error != null && !state.loaded) || state.partialErrors.any { it.startsWith("Jobs:") } -> EditorialEmptyState("Activity unavailable.", "Training runs will appear when the backend connection is restored.")
                else -> EditorialEmptyState("No recent activity.", "Training updates from the shared workspace will appear here.")
            }
        } else {
            recent.forEach { job ->
                val modelName = job.sourceModelId?.let { id -> state.models.firstOrNull { it.id == id }?.let { readableModelName(it.name) } }
                RecentRunRow(
                    title = modelName ?: job.currentAlgorithm ?: job.algorithms.joinToString().ifBlank { "Training pipeline" },
                    status = job.status,
                    createdAt = job.createdAt,
                    onClick = { openRun(job.id) },
                )
            }
        }

        if (active != null) {
            EditorialDivider()
            Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                TechnicalLabel("LIVE TRAINING", color = Palette.Warning, modifier = Modifier.weight(1f))
                TextButton(onClick = { showTraining(RunFilter.Active) }, modifier = Modifier.heightIn(min = 48.dp)) {
                    Text("OPEN RUN", style = MaterialTheme.typography.labelSmall)
                }
            }
            Text(active.currentAlgorithm ?: active.algorithms.joinToString().ifBlank { "Training pipeline" }, style = MaterialTheme.typography.titleMedium)
            Text(
                "${displayJobStatus(active.status)} · ${active.progressPercentage.takeIf { it in 1..100 }?.let { "$it%" } ?: "Progress unavailable"}",
                style = MaterialTheme.typography.labelSmall,
                color = Palette.SecondaryInk,
            )
            if (active.progressPercentage in 1..100) {
                LinearProgressIndicator(progress = { active.progressPercentage / 100f }, modifier = Modifier.fillMaxWidth().height(2.dp), color = Palette.Ink, trackColor = Palette.Border)
            }
        }

        PrimaryActionButton(
            "Explore models",
            onClick = showModels,
            modifier = Modifier.fillMaxWidth(),
            pressFeedback = true,
            endIcon = true,
        )
        Spacer(Modifier.height(3.dp))
    }
}

@Composable
private fun StatTile(
    label: String,
    value: String,
    icon: EditorialIconKind,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
) {
    EditorialInteractiveSurface(
        onClick = onClick,
        modifier = modifier.heightIn(min = 112.dp),
        contentDescription = "$label, $value",
        pressedBackground = Palette.Ink.copy(alpha = 0.035f),
        content = {
            Column(Modifier.fillMaxWidth().padding(horizontal = 11.dp, vertical = 10.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    EditorialIcon(icon, Modifier.size(17.dp), Palette.SecondaryInk)
                    Spacer(Modifier.weight(1f))
                    EditorialIcon(EditorialIconKind.ChevronRight, Modifier.size(16.dp), Palette.Decorative)
                }
                Text(value, style = MaterialTheme.typography.displaySmall.copy(fontSize = 32.sp, lineHeight = 36.sp))
                Text(label, style = MaterialTheme.typography.labelSmall, color = Palette.SecondaryInk, maxLines = 2)
            }
        },
    )
}

@Composable
private fun RecentRunRow(title: String, status: String, createdAt: String, onClick: () -> Unit) {
    val displayStatus = displayJobStatus(status)
    val statusColor = when (status.trim().lowercase()) {
        "completed", "partially_completed" -> Palette.Success
        "failed", "error" -> Palette.Error
        "running" -> Palette.Ink
        "cancelled", "canceled" -> Palette.Cancelled
        else -> Palette.Warning
    }
    val statusIcon = when (status.trim().lowercase()) {
        "completed", "partially_completed" -> EditorialIconKind.CheckCircle
        "failed", "error" -> EditorialIconKind.AlertCircle
        "running" -> EditorialIconKind.Activity
        "cancelled", "canceled" -> EditorialIconKind.AlertCircle
        else -> EditorialIconKind.Clock
    }
    EditorialInteractiveSurface(
        onClick = onClick,
        modifier = Modifier.fillMaxWidth().heightIn(min = 62.dp),
        contentDescription = "$title, $displayStatus, ${formatLocalTimestamp(createdAt)}. Open training run.",
        containerColor = Palette.Background,
        pressedBackground = Palette.Ink.copy(alpha = 0.035f),
        content = {
            Row(
                Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 9.dp),
                verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(9.dp),
            ) {
                EditorialIcon(statusIcon, Modifier.size(19.dp), statusColor, "$displayStatus status")
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    Text(title, style = MaterialTheme.typography.titleSmall, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                    Text("${displayStatus.uppercase()} · ${formatLocalTimestamp(createdAt)}", style = MaterialTheme.typography.labelSmall, color = statusColor, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                }
                EditorialIcon(EditorialIconKind.ChevronRight, Modifier.size(17.dp), Palette.SecondaryInk)
            }
        },
    )
}

@Composable private fun ModelsPage(state: MonitoringUiState, token: String, vm: MonitoringViewModel, openTraining: () -> Unit) {
    var retrainModel by remember { mutableStateOf<SavedModelDto?>(null) }
    var predictModel by remember { mutableStateOf<SavedModelDto?>(null) }
    var query by rememberSaveable { mutableStateOf("") }
    val searchInteractionSource = remember { MutableInteractionSource() }
    val searchFocused by searchInteractionSource.collectIsFocusedAsState()
    val searchBorderColor by animateColorAsState(
        targetValue = if (searchFocused) Palette.Ink else Palette.Border,
        animationSpec = tween(150, easing = FastOutSlowInEasing),
        label = "model-search-border",
    )
    val searchIconColor by animateColorAsState(
        targetValue = if (searchFocused) Palette.Ink else Palette.SecondaryInk,
        animationSpec = tween(150, easing = FastOutSlowInEasing),
        label = "model-search-icon",
    )
    val listState = rememberLazyListState()
    LaunchedEffect(state.message) {
        if (state.message?.startsWith("Retraining job ") == true) {
            retrainModel = null
            vm.dismissMessage()
            openTraining()
        }
    }
    LaunchedEffect(token) { vm.refreshModels(token) }
    val visibleModels = state.models.filter { model ->
        val text = "${model.name} ${model.versions.lastOrNull()?.algorithm.orEmpty()} ${model.problemType} ${state.datasets.firstOrNull { it.id == model.sourceDatasetId }?.name.orEmpty()}"
        text.contains(query.trim(), ignoreCase = true)
    }
    LazyColumn(state = listState, modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(0.dp), contentPadding = PaddingValues(bottom = 16.dp)) {
        item(key = "models-heading") {
            EditorialScreenHeader("Saved models.", "${state.models.size.toString().padStart(2, '0')} MODELS · YOUR WORKSPACE") {
                IconButton(onClick = { vm.refreshModels(token) }, enabled = !state.modelsRefreshing,
                    modifier = Modifier.sizeIn(minWidth = 48.dp, minHeight = 48.dp).semantics { contentDescription = "Refresh saved models" }) {
                    if (state.modelsRefreshing || state.isRefreshing) CircularProgressIndicator(Modifier.size(20.dp), strokeWidth = 1.5.dp, color = Palette.Ink)
                    else Text("↻", style = MaterialTheme.typography.titleLarge, color = Palette.Ink)
                }
            }
        }
        item(key = "models-search") {
            OutlinedTextField(value = query, onValueChange = { query = it }, modifier = Modifier.fillMaxWidth(),
                interactionSource = searchInteractionSource,
                singleLine = true, placeholder = { Text("Search models", color = Palette.SecondaryInk) }, leadingIcon = { Text("⌕", color = searchIconColor) },
                trailingIcon = if (query.isNotEmpty()) ({ IconButton(onClick = { query = "" }, modifier = Modifier.sizeIn(minWidth = 48.dp, minHeight = 48.dp).semantics { contentDescription = "Clear search" }) { Text("×") } }) else null,
                shape = RectangleShape, textStyle = MaterialTheme.typography.bodyMedium, colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor = searchBorderColor, unfocusedBorderColor = searchBorderColor, focusedContainerColor = Palette.Surface, unfocusedContainerColor = Palette.Surface))
        }
        item(key = "models-feedback") {
            if (state.modelsError != null) {
                Notice(state.modelsError, true)
                TextButton(onClick = { vm.refreshModels(token) }, modifier = Modifier.heightIn(min = 48.dp)) { Text("RETRY", style = MaterialTheme.typography.labelSmall) }
            }
            ErrorPanel(state) { vm.refresh(token) }
            EditorialDivider(Modifier.padding(top = 4.dp))
        }
        if (state.models.isEmpty() && !state.modelsRefreshing && state.modelsError == null) item { EditorialEmptyState("No saved models.", "Save a completed candidate from the web workspace to see it here.") }
        if (visibleModels.isEmpty() && state.models.isNotEmpty() && query.isNotBlank()) item { EditorialEmptyState("No matches.", "Try another model, algorithm, or dataset name.") }
        items(visibleModels, key = { it.id }) { model ->
            var showVersionHistory by remember(model.id) { mutableStateOf(false) }
            Column(Modifier.fillMaxWidth().padding(vertical = 15.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                Text(readableModelName(model.name), style = MaterialTheme.typography.titleLarge)
                TechnicalLabel("${model.versions.lastOrNull()?.algorithm ?: "MODEL"} · ${model.problemType}")
                val latestModelVersion = model.versions.maxByOrNull { it.versionNumber }
                val latestDatasetName = latestModelVersion?.trainingParameters?.get("dataset_name")
                    ?.takeIf { it.isJsonPrimitive }?.asString
                    ?: state.datasets.firstOrNull { it.id == model.sourceDatasetId }?.name
                    ?: "Source dataset"
                Text("$latestDatasetName · ${model.versions.size} version(s)", style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)
                latestModelVersion?.let { version ->
                    Text("VERSION ${version.versionNumber} · ${formatLocalTimestamp(version.createdAt)}", style = MaterialTheme.typography.labelSmall)
                    val sourceVersionId = version.trainingParameters["source_model_version_id"]?.takeIf { it.isJsonPrimitive }?.asString
                    val sourceVersionNumber = model.versions.firstOrNull { it.id == sourceVersionId }?.versionNumber
                    if (sourceVersionNumber != null) Text("RETRAINED FROM V$sourceVersionNumber · $latestDatasetName", style = MaterialTheme.typography.labelSmall, color = Palette.SecondaryInk)
                    val keys = if (model.problemType.equals("classification", true)) listOf("accuracy", "f1") else listOf("rmse", "r2")
                    MetricGrid(keys.map { key -> key.uppercase() to formatModelMetric(version.metrics[key], key == "accuracy" || key == "f1") })
                }
                if (model.versions.size > 1) {
                    TextButton(onClick = { showVersionHistory = !showVersionHistory }, modifier = Modifier.heightIn(min = 40.dp)) {
                        Text(if (showVersionHistory) "HIDE VERSION HISTORY" else "VERSION HISTORY · ${model.versions.size - 1}", style = MaterialTheme.typography.labelSmall)
                    }
                    if (showVersionHistory) model.versions.sortedByDescending { it.versionNumber }.drop(1).forEach { version ->
                        val versionDataset = version.trainingParameters["dataset_name"]?.takeIf { it.isJsonPrimitive }?.asString
                            ?: state.datasets.firstOrNull { it.id == model.sourceDatasetId }?.name
                            ?: "Source dataset"
                        Text("V${version.versionNumber} · ${version.algorithm} · $versionDataset · ${formatLocalTimestamp(version.createdAt)}", style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)
                    }
                }
                Row(Modifier.fillMaxWidth().padding(top = 5.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    PrimaryActionButton("Predict", { predictModel = model; vm.openPrediction(token, model.id) }, Modifier.weight(1f), state.activeAction == null, pressFeedback = true)
                    SecondaryActionButton("Retrain", { retrainModel = model }, Modifier.weight(1f), state.activeAction == null, pressFeedback = true)
                }
                Spacer(Modifier.height(7.dp)); EditorialDivider()
            }
        }
    }
    retrainModel?.let { model ->
        val latest = model.versions.maxByOrNull { it.versionNumber }
        val available = if (model.problemType.equals("classification", true)) state.algorithms.classification else state.algorithms.regression
        val sourceAlgorithm = latest?.algorithm
        val algorithmAvailable = sourceAlgorithm != null && sourceAlgorithm in available
        AlertDialog(onDismissRequest = { retrainModel = null }, title = { Text("Retrain ${readableModelName(model.name)}") },
            text = { Column(Modifier.heightIn(max = 360.dp).verticalScroll(rememberScrollState())) {
                Text("The backend uses the latest version's dataset and saved preprocessing settings by default.", color = Palette.Muted)
                Text("ALGORITHM · ${sourceAlgorithm ?: "UNAVAILABLE"} (LOCKED)", style = MaterialTheme.typography.labelSmall)
                Text("Dataset · ${latest?.trainingParameters?.get("dataset_name")?.takeIf { it.isJsonPrimitive }?.asString ?: state.datasets.firstOrNull { it.id == model.sourceDatasetId }?.name ?: "Source dataset"}", style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)
                if (!algorithmAvailable) Text("The saved algorithm is not available for this task. Retraining is disabled.", color = Palette.Error)
                state.actionError?.let { Notice(it, true) }
            } },
            confirmButton = { FeedbackTextButton(enabled = algorithmAvailable && state.activeAction == null, onClick = {
                vm.startRetraining(token, model, RetrainingRequestDto(listOfNotNull(sourceAlgorithm), testSize = latest?.trainingParameters?.get("test_size")?.takeIf { it.isJsonPrimitive }?.asDouble ?: 0.2,
                    randomState = latest?.trainingParameters?.get("random_state")?.takeIf { it.isJsonPrimitive }?.asInt ?: 42, preprocessingEnabled = null))
            }) { Text(if (state.activeAction == "retraining") "Starting…" else "Start retraining") } },
            dismissButton = { TextButton(onClick = { retrainModel = null }) { Text("Cancel") } })
    }
    predictModel?.let { model -> PredictionDialog(model, state, token, vm) { predictModel = null } }
}

@Composable private fun PredictionDialog(model: SavedModelDto, state: MonitoringUiState, token: String, vm: MonitoringViewModel, close: () -> Unit) {
    var values by remember(model.id) { mutableStateOf<Map<String, String>>(emptyMap()) }
    var inputError by remember(model.id) { mutableStateOf<String?>(null) }
    val schema = state.predictionSchema
    AlertDialog(onDismissRequest = { close(); vm.closePrediction() }, title = { Text("Run prediction · ${readableModelName(model.name)}") },
        text = { Column(Modifier.heightIn(max = 520.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            when {
                state.activeAction == "prediction-schema" -> CircularProgressIndicator()
                schema == null -> Notice(state.actionError ?: "Model feature details are unavailable. Retry.", true)
                else -> {
                    TechnicalLabel("${schema.algorithm} · V${schema.version} · ${schema.problemType}")
                    schema.features.forEach { feature ->
                        val choices = when {
                            feature.type == "boolean" -> listOf("true", "false")
                            feature.categories.isNotEmpty() -> feature.categories
                            else -> emptyList()
                        }
                        if (choices.isNotEmpty()) {
                            var expanded by remember(feature.name) { mutableStateOf(false) }
                            Box {
                                OutlinedTextField(value = values[feature.name].orEmpty(), onValueChange = {}, readOnly = true,
                                    label = { Text(feature.name + if (feature.required) " *" else "") }, singleLine = true,
                                    modifier = Modifier.fillMaxWidth().clickable { expanded = true }, shape = RectangleShape,
                                    trailingIcon = { Text("⌄", modifier = Modifier.padding(horizontal = 12.dp)) },
                                    colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = Palette.Ink, unfocusedBorderColor = Palette.Border))
                                DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }, modifier = Modifier.fillMaxWidth(.86f).background(Palette.Surface)) {
                                    choices.forEach { choice -> DropdownMenuItem(text = { Text(choice, style = MaterialTheme.typography.bodyMedium) }, onClick = {
                                        values = values + (feature.name to choice); inputError = null; expanded = false
                                    }) }
                                }
                            }
                        } else {
                            OutlinedTextField(value = values[feature.name].orEmpty(), onValueChange = { values = values + (feature.name to it); inputError = null },
                                label = { Text(feature.name + if (feature.required) " *" else "") }, singleLine = true, modifier = Modifier.fillMaxWidth(), shape = RectangleShape,
                                keyboardOptions = KeyboardOptions(keyboardType = if (feature.type == "number") KeyboardType.Decimal else KeyboardType.Text),
                                colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = Palette.Ink, unfocusedBorderColor = Palette.Border))
                        }
                        Text(when { feature.type == "number" -> "FINITE NUMBER"; feature.type == "boolean" -> "BOOLEAN"; feature.categories.isNotEmpty() -> "SELECT A KNOWN CATEGORY"; else -> "TEXT INPUT" }, style = MaterialTheme.typography.labelSmall, color = Palette.SecondaryInk)
                    }
                    inputError?.let { Notice(it, true) }; state.actionError?.let { Notice(it, true) }
                    state.predictionResult?.let { result ->
                        val output = result.predictedLabel ?: result.predictions.firstOrNull()
                        Text("Prediction: ${output?.takeUnless { it.isJsonNull }?.asString ?: "N/A"}", fontWeight = FontWeight.SemiBold)
                        if (result.problemType.equals("classification", true)) result.probabilityPairs?.firstOrNull()?.filter { it.probability.isFinite() && it.probability in 0.0..1.0 }?.forEach { pair ->
                            Text("${pair.classLabel.asString}: ${"%.1f".format(pair.probability * 100)}%", style = MaterialTheme.typography.bodySmall)
                        }
                        Text("${result.algorithm} · v${result.version}", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
                    }
                }
            }
        } },
        confirmButton = { PrimaryActionButton(if (state.activeAction == "prediction") "Predicting…" else "Run prediction", onClick = {
            try {
                val input = requireNotNull(schema).features.associate { feature ->
                    val raw = values[feature.name]?.trim().orEmpty()
                    require(!feature.required || raw.isNotEmpty()) { "${feature.name} is required." }
                    val value: Any = when (feature.type) {
                        "number" -> raw.toDoubleOrNull()?.takeIf { it.isFinite() } ?: throw IllegalArgumentException("${feature.name} must be a finite number.")
                        "boolean" -> when (raw.lowercase()) { "true" -> true; "false" -> false; else -> throw IllegalArgumentException("${feature.name} must be true or false.") }
                        else -> raw
                    }
                    feature.name to value
                }
                inputError = null; vm.runPrediction(token, model.id, input)
            } catch (error: IllegalArgumentException) { inputError = error.message }
        }, modifier = Modifier.fillMaxWidth(), enabled = schema != null && state.activeAction == null, pressFeedback = true) },
        dismissButton = { TextButton(onClick = { close(); vm.closePrediction() }) { Text("Close") } })
}

@Composable private fun TrainingPage(state: MonitoringUiState, token: String, vm: MonitoringViewModel, filter: RunFilter = RunFilter.All) {
    var cancelJob by remember { mutableStateOf<MonitoringJobDto?>(null) }
    var saveCandidate by remember { mutableStateOf<Pair<MonitoringJobDto, TrainingCandidateDto>?>(null) }
    var confirmClearHistory by remember { mutableStateOf(false) }
    val listState = rememberLazyListState()
    val visibleJobs = filterRuns(state.jobs, filter)
    val hasClearableHistory = state.jobs.any { isTerminalTrainingStatus(it.status) }
    val hasUnsavedCandidates = state.jobs.any { job ->
        job.experiments.any { candidate ->
            candidate.status.equals("completed", true) && state.models.none { model ->
                model.versions.any { version -> version.experimentId == candidate.id }
            }
        }
    }
    LaunchedEffect(filter) { listState.scrollToItem(0) }
    LaunchedEffect(state.focusedJobId, visibleJobs) {
        val index = visibleJobs.indexOfFirst { it.id == state.focusedJobId }
        if (index >= 0) listState.animateScrollToItem(index + 3)
    }
    val activeJob = visibleJobs.firstOrNull { isActiveTrainingStatus(it.status) }
    val latestStatus = visibleJobs.firstOrNull()?.status?.lowercase()
    val heading = when (filter) {
        RunFilter.Active -> "Active training."
        RunFilter.Completed -> "Completed runs."
        RunFilter.Failed -> "Failed runs."
        RunFilter.All -> when {
            activeJob != null -> "Learning in progress."
            latestStatus == "completed" -> "Training complete."
            latestStatus == "partially_completed" -> "Pipeline complete."
            latestStatus == "failed" -> "Training failed."
            latestStatus == "cancelled" || latestStatus == "canceled" -> "Training cancelled."
            else -> "Training activity."
        }
    }
    LazyColumn(state = listState, modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(0.dp), contentPadding = PaddingValues(bottom = 16.dp)) {
        item(key = "training-heading") {
            Page(heading, "${filter.name} · TRAINING AND RETRAINING · SHARED WORKSPACE")
        }
        item(key = "training-feedback") {
            ErrorPanel(state) { vm.refresh(token) }
            state.actionError?.let { Notice(it, true) }
            state.message?.let { Notice(it) }
            EditorialDivider(Modifier.padding(top = 8.dp))
        }
        item(key = "training-history-controls") {
            TrainingHistoryControls(
                hasClearableHistory = hasClearableHistory && state.activeAction == null,
                onClearAll = { confirmClearHistory = true },
            )
        }
        if (visibleJobs.isEmpty() && !state.isLoading) item {
            val emptyTitle = when (filter) {
                RunFilter.Active -> "No active training."
                RunFilter.Completed -> "No completed runs."
                RunFilter.Failed -> "No failed runs."
                RunFilter.All -> "A fresh start."
            }
            val emptyBody = if (filter == RunFilter.All) "Your future training sessions will appear here." else "Training sessions in this category will appear here."
            EditorialEmptyState(emptyTitle, emptyBody)
        }
        items(visibleJobs, key = { it.id }) { job -> InfoCard {
            val modelName = job.sourceModelId?.let { id -> state.models.firstOrNull { it.id == id }?.let { readableModelName(it.name) } }
            val stage = job.executionLogs.lastOrNull { !it.stage.isNullOrBlank() }?.stage
            if (isActiveTrainingStatus(job.status)) {
                Text(job.progressPercentage.takeIf { it in 1..100 }?.let { "$it%" } ?: "…", style = MaterialTheme.typography.displayLarge.copy(fontSize = 72.sp, lineHeight = 74.sp))
                if (job.progressPercentage in 1..100) LinearProgressIndicator(progress = { job.progressPercentage / 100f }, modifier = Modifier.fillMaxWidth(), color = Palette.Ink, trackColor = Palette.Border)
                else LinearProgressIndicator(modifier = Modifier.fillMaxWidth(), color = Palette.Ink, trackColor = Palette.Border)
                TechnicalLabel("${stage?.replace('_', ' ') ?: job.currentAlgorithm ?: "MODEL FITTING"} · ${job.elapsedSeconds?.takeIf { it.isFinite() && it >= 0 }?.toInt()?.let { "${it / 60}M ${it % 60}S" } ?: "ELAPSED TIME UNAVAILABLE"}")
            }
            Text("${modelName ?: job.currentAlgorithm ?: job.algorithms.joinToString().ifBlank { "Training pipeline" }} · ${displayJobStatus(job.status)}", fontWeight = FontWeight.SemiBold)
            Text("${state.datasets.firstOrNull { it.id == job.datasetId }?.name ?: "Dataset"} · ${job.problemType} · ${formatLocalTimestamp(job.createdAt)}", color = Palette.Muted, style = MaterialTheme.typography.bodySmall)
            stage?.let { Text("Stage: ${it.replace('_', ' ')}", color = Palette.DeepGreen, style = MaterialTheme.typography.bodySmall) }
            val elapsed = job.elapsedSeconds?.takeIf { it.isFinite() && it >= 0 }?.toInt()?.let { "$it s elapsed" } ?: "Duration unavailable"
            Text(if (job.progressPercentage > 0) "${job.progressPercentage}% · $elapsed" else elapsed, style = MaterialTheme.typography.bodySmall)
            job.errorMessage?.let { Notice(it, true) }
            if (job.status.lowercase() in setOf("pending", "queued", "running", "cancelling")) TextButton(enabled = state.activeAction == null, onClick = { cancelJob = job }) { Text(if (job.status == "cancelling") "Retry cancellation" else "Cancel training") }
            if (job.experiments.isNotEmpty()) {
                HorizontalDivider(Modifier.padding(vertical = 5.dp))
                TechnicalLabel("Candidate results")
                job.experiments.forEach { candidate ->
                    val alreadySaved = state.models.any { model -> model.versions.any { it.experimentId == candidate.id } }
                    Column(Modifier.fillMaxWidth().padding(vertical = 5.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(candidate.algorithm, style = MaterialTheme.typography.titleMedium)
                        SemanticStatus(displayJobStatus(candidate.status), candidate.status)
                        candidate.executionSeconds?.takeIf { it.isFinite() && it >= 0 }?.let { TechnicalLabel("DURATION · ${"%.1f".format(it)} S") }
                        if (candidate.status.equals("completed", true)) {
                            val metrics = if (job.problemType.equals("classification", true)) listOf("accuracy", "precision", "recall", "f1") else listOf("mae", "rmse", "r2")
                            MetricGrid(metrics.map { key -> key.uppercase() to formatCandidateMetric(candidate.metrics[key], key in setOf("accuracy", "precision", "recall", "f1")) })
                            if (alreadySaved) TechnicalLabel("SAVED TO MODELS", color = Palette.Success)
                            else SecondaryActionButton(if (state.activeAction == "save:${candidate.id}") "Saving…" else "Save model", { saveCandidate = job to candidate }, Modifier.fillMaxWidth(), state.activeAction == null)
                        } else {
                            candidate.errorMessage?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Palette.Error) }
                        }
                    }
                }
            }
        } }
    }
    if (confirmClearHistory) AlertDialog(
        onDismissRequest = { if (state.activeAction != "clear-training-history") confirmClearHistory = false },
        title = { Text("Clear training history?") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("This will remove previous training sessions and their results from your Training Activity screen. Saved models and active training sessions will not be affected.")
                if (hasUnsavedCandidates) Text(
                    "Unsaved models from cleared sessions will no longer be accessible through this training history screen. Save any models you want to keep before continuing.",
                    color = Palette.Warning,
                )
                state.actionError?.let { Notice(it, true) }
            }
        },
        confirmButton = {
            TextButton(
                enabled = state.activeAction == null,
                onClick = { confirmClearHistory = false; vm.clearTrainingHistory(token) },
            ) { Text(if (state.activeAction == "clear-training-history") "CLEARING…" else "CLEAR ALL", style = MaterialTheme.typography.labelSmall, color = Palette.Error) }
        },
        dismissButton = {
            TextButton(
                enabled = state.activeAction != "clear-training-history",
                onClick = { confirmClearHistory = false },
            ) { Text("CANCEL", style = MaterialTheme.typography.labelSmall) }
        },
    )
    cancelJob?.let { job -> AlertDialog(onDismissRequest = { cancelJob = null }, title = { Text("Cancel this run?") }, text = { Text("The backend will confirm cancellation. New training remains blocked until then.") },
        confirmButton = { TextButton(onClick = { cancelJob = null; vm.cancelJob(token, job.id) }) { Text("CANCEL TRAINING") } }, dismissButton = { TextButton(onClick = { cancelJob = null }) { Text("KEEP RUNNING") } }) }
    saveCandidate?.let { (job, candidate) ->
        var name by remember(candidate.id) { mutableStateOf(candidate.algorithm) }
        AlertDialog(onDismissRequest = { if (state.activeAction != "save:${candidate.id}") saveCandidate = null },
            title = { Text("Save ${candidate.algorithm} model?") },
            text = { Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("The completed candidate and its trained artifact will be added to your shared Models collection.")
                OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("Model name") }, singleLine = true, shape = RectangleShape)
                state.actionError?.let { Notice(it, true) }
            } },
            confirmButton = { TextButton(enabled = name.isNotBlank() && state.activeAction == null, onClick = { vm.saveCandidate(token, candidate.id, name) }) { Text(if (state.activeAction == "save:${candidate.id}") "Saving…" else "Save model") } },
            dismissButton = { TextButton(enabled = state.activeAction != "save:${candidate.id}", onClick = { saveCandidate = null }) { Text("Cancel") } })
        LaunchedEffect(state.message) { if (state.message?.let { it.contains(" was saved to Models.") || it.startsWith("This candidate was already saved") } == true) saveCandidate = null }
    }
}

@Composable private fun NotificationsPage(state: MonitoringUiState, token: String, vm: MonitoringViewModel, openTraining: (OperationalEventDto) -> Unit) {
    val context = LocalContext.current
    var confirmClear by remember { mutableStateOf(false) }
    LazyColumn(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(0.dp), contentPadding = PaddingValues(bottom = 16.dp)) {
        item(key = "alerts-heading") {
            EditorialScreenHeader("Stay in\nthe loop.", "${state.unreadCount} UNREAD · TRAINING UPDATES")
        }
        item(key = "alerts-controls") {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                if (state.notifications.any { !it.isRead }) FeedbackTextButton(
                    enabled = state.activeAction == null,
                    onClick = { vm.markAllRead(token); TrainingNotifications.dismissAll(context) },
                    modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                ) { Text("MARK ALL READ", style = MaterialTheme.typography.labelSmall) }
                if (state.notifications.isNotEmpty()) FeedbackTextButton(
                    enabled = state.activeAction == null,
                    onClick = { confirmClear = true },
                    modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                    contentColor = Palette.Error,
                    pressedBackground = Palette.Error.copy(alpha = .08f),
                ) { Text("CLEAR ALL", style = MaterialTheme.typography.labelSmall) }
            }
            ErrorPanel(state) { vm.refresh(token) }
            state.actionError?.let { Notice(it, true) }
            EditorialDivider(Modifier.padding(top = 4.dp))
        }
        if (state.notifications.isEmpty() && !state.isLoading) item { EditorialEmptyState("You're all\ncaught up.", "New training updates will appear here.") }
        items(state.notifications, key = { it.id }) { event -> InfoCard {
            Text(formatLocalTimestamp(event.createdAt), style = MaterialTheme.typography.labelSmall)
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                Text(if (event.isRead) "○" else "●", color = if (event.isRead) Palette.Decorative else Palette.Ink, modifier = Modifier.semantics { contentDescription = if (event.isRead) "Read" else "Unread" })
                Text(event.title, style = MaterialTheme.typography.titleMedium)
            }
            Text(readableNotificationDescription(event.description), color = Palette.SecondaryInk, style = MaterialTheme.typography.bodyMedium)
            SemanticStatus(event.status.replace('_', ' '), event.status)
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(2.dp)) {
                FeedbackTextButton(onClick = { openTraining(event) }, modifier = Modifier.weight(1f).heightIn(min = 48.dp), pressScale = true) { Text("VIEW RUN", style = MaterialTheme.typography.labelSmall) }
                if (!event.isRead) TextButton(enabled = state.activeAction == null, onClick = { vm.markRead(token, event.id); TrainingNotifications.dismiss(context, event.id) }, modifier = Modifier.weight(1f).heightIn(min = 48.dp)) { Text("MARK READ", style = MaterialTheme.typography.labelSmall) }
                FeedbackTextButton(enabled = state.activeAction == null, onClick = { vm.clearNotification(token, event.id); TrainingNotifications.dismiss(context, event.id) }, modifier = Modifier.weight(1f).heightIn(min = 48.dp), pressedBackground = Palette.Ink.copy(alpha = .04f)) { Text("DISMISS", style = MaterialTheme.typography.labelSmall) }
            }
        } }
    }
    if (confirmClear) AlertDialog(onDismissRequest = { confirmClear = false }, title = { Text("Clear all notifications?") },
        text = { Text("This only clears notifications. Training history, saved models, and model artifacts will remain unchanged.") },
        confirmButton = { FeedbackTextButton(enabled = state.activeAction == null, onClick = { confirmClear = false; vm.clearNotifications(token); TrainingNotifications.dismissAll(context) }, contentColor = Palette.Error, pressedBackground = Palette.Error.copy(alpha = .08f)) { Text("Clear all") } },
        dismissButton = { TextButton(onClick = { confirmClear = false }) { Text("Cancel") } })
}

private fun formatCandidateMetric(value: com.google.gson.JsonElement?, percentage: Boolean): String {
    if (value == null || !value.isJsonPrimitive || !value.asJsonPrimitive.isNumber) return "N/A"
    val number = runCatching { value.asDouble }.getOrNull()?.takeIf { it.isFinite() } ?: return "N/A"
    val shown = if (percentage) number * 100 else number
    return if (percentage) "${"%.1f".format(shown)}%" else "%.3f".format(shown).trimEnd('0').trimEnd('.')
}

private fun readableModelName(raw: String): String {
    val name = raw.trim().replace(Regex("\\s+"), " ")
    return if (name.isBlank() || name.startsWith('{') || name.startsWith('[') || name.contains("\\n")) "Saved model" else name.take(100)
}
private fun formatModelMetric(value: com.google.gson.JsonElement?, percent: Boolean): String {
    if (value == null || !value.isJsonPrimitive || !value.asJsonPrimitive.isNumber) return "N/A"
    val number = runCatching { value.asDouble }.getOrNull()?.takeIf { it.isFinite() } ?: return "N/A"
    return if (percent) "${"%.1f".format(number * 100)}%" else java.math.BigDecimal.valueOf(number).stripTrailingZeros().toPlainString()
}

internal fun formatLocalTimestamp(raw: String?): String {
    if (raw.isNullOrBlank()) return "TIME UNAVAILABLE"
    val instant = runCatching { Instant.parse(raw) }.getOrNull()
        ?: runCatching { OffsetDateTime.parse(raw).toInstant() }.getOrNull()
        ?: return "TIME UNAVAILABLE"
    val zone = ZoneId.systemDefault()
    val local = instant.atZone(zone)
    val today = java.time.ZonedDateTime.now(zone).toLocalDate()
    val date = when (ChronoUnit.DAYS.between(local.toLocalDate(), today)) {
        0L -> "Today"
        1L -> "Yesterday"
        else -> local.format(DateTimeFormatter.ofPattern("d MMM uuuu", Locale.getDefault()))
    }
    val time = local.format(DateTimeFormatter.ofLocalizedTime(FormatStyle.SHORT).withLocale(Locale.getDefault()))
    return "$date · $time"
}

private val notificationUuidPattern = Regex("(?i)\\b[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}\\b")

internal fun readableNotificationDescription(description: String): String =
    description.replace(notificationUuidPattern, "this run").replace(Regex("\\s+"), " ").trim()

@Composable
private fun MetricGrid(metrics: List<Pair<String, String>>) {
    metrics.chunked(2).forEach { rowMetrics ->
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(12.dp)) {
            rowMetrics.forEach { (label, value) ->
                Column(Modifier.weight(1f).padding(vertical = 4.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                    TechnicalLabel(label)
                    Text(value, style = MaterialTheme.typography.bodyLarge, color = Palette.Ink)
                }
            }
            if (rowMetrics.size == 1) Spacer(Modifier.weight(1f))
        }
    }
}

@Composable private fun ErrorPanel(state: MonitoringUiState, retry: () -> Unit) {
    if (state.isLoading) LinearProgressIndicator(Modifier.fillMaxWidth())
    state.error?.let { Notice(it, true); TextButton(onClick = retry, modifier = Modifier.heightIn(min = 48.dp)) { Text("RETRY", style = MaterialTheme.typography.labelSmall) } }
    if (state.isRefreshing) Text("Syncing…", color = Palette.Muted, style = MaterialTheme.typography.labelSmall)
}
@Composable private fun Page(title: String, subtitle: String) { EditorialScreenHeader(title, subtitle) }
@Composable private fun InfoCard(content: @Composable ColumnScope.() -> Unit) { Column(Modifier.fillMaxWidth().padding(vertical = 7.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) { EditorialDivider(); Column(Modifier.padding(vertical = 8.dp), verticalArrangement = Arrangement.spacedBy(7.dp), content = content) } }
@Composable private fun EmptyCard(title: String, text: String) { EditorialEmptyState(title, text) }
@Composable private fun Notice(message: String, error: Boolean = false) { Text(message, color = if (error) Palette.Error else Palette.Success, style = MaterialTheme.typography.bodySmall) }
