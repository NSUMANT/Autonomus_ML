package com.autonomousml.engine.auth

import android.animation.ValueAnimator
import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.LinearEasing

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.togetherWith
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Image
import androidx.compose.foundation.BorderStroke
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
import androidx.compose.foundation.shape.RoundedCornerShape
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
    Models("MODELS", "▣", EditorialIconKind.Layers),
    Prediction("PREDICT", "◎", EditorialIconKind.Prediction),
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
    var tab by rememberSaveable { mutableStateOf(if (initialJobId != null) WorkspaceTab.Training else WorkspaceTab.Models) }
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
        modifier = Modifier.background(androidx.compose.ui.graphics.Brush.radialGradient(listOf(Palette.Accent.copy(alpha = .08f), Palette.Background), radius = 1500f)),
        containerColor = androidx.compose.ui.graphics.Color.Transparent,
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
            .padding(horizontal = 18.dp, vertical = 8.dp)) {
            Row(Modifier.fillMaxWidth().heightIn(min = 46.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                    Image(painterResource(R.drawable.brand_orbit_white), contentDescription = "AutonomousML orbital logo", modifier = Modifier.size(27.dp))
                    Column(verticalArrangement = Arrangement.spacedBy(1.dp)) {
                        Text("AUTONOMOUS ML", style = MaterialTheme.typography.labelSmall.copy(color = Palette.Ink, fontSize = 10.sp), maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                        TechnicalLabel("ENGINEER", color = Palette.Muted)
                    }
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
            Box(Modifier.weight(1f).fillMaxWidth()) {
                Column(Modifier.widthIn(max = 760.dp).fillMaxWidth().align(Alignment.TopCenter)) {
                    androidx.compose.animation.AnimatedContent(
                        targetState = tab,
                        transitionSpec = { androidx.compose.animation.fadeIn(tween(210)) togetherWith androidx.compose.animation.fadeOut(tween(160)) },
                        label = "workspace-screen-transition",
                    ) { destination ->
                    tabStateHolder.SaveableStateProvider(destination.name) {
                        when (destination) {
                            WorkspaceTab.Models -> ModelsPage(
                                state = state,
                                connection = connection,
                                token = accessToken,
                                vm = monitoringViewModel,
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
                            WorkspaceTab.Prediction -> PredictionPage(state, accessToken, monitoringViewModel)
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
        Modifier.fillMaxWidth().graphicsLayer {
            alpha = entryProgress
            translationY = (1f - entryProgress) * 7.dp.toPx()
        },
        verticalArrangement = Arrangement.spacedBy(11.dp),
    ) {
        Spacer(Modifier.height(1.dp))
        TechnicalLabel("MODEL SYSTEMS  /  01", color = Palette.Ink)
        Text("Your workspace.", style = MaterialTheme.typography.headlineLarge)
        Text(connectionMessage, style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)

        Box(Modifier.fillMaxWidth().height(96.dp), contentAlignment = Alignment.Center) {
            Box(Modifier.size(96.dp).background(androidx.compose.ui.graphics.Brush.radialGradient(listOf(Palette.Accent.copy(alpha = .12f), Palette.Background.copy(alpha = 0f))), CircleShape))
            AutonomousMlLogo(Modifier.size(92.dp).clip(CircleShape).graphicsLayer { rotationZ = rotation.value })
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

        PrimaryActionButton("Explore models", onClick = showModels, modifier = Modifier.fillMaxWidth(), pressFeedback = true, endIcon = true)
        Spacer(Modifier.height(5.dp))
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
        modifier = modifier.heightIn(min = 96.dp),
        contentDescription = "$label, $value",
        containerColor = Palette.Surface,
        borderColor = Palette.Border,
        pressedBackground = Palette.SurfaceRaised,
        shape = RoundedCornerShape(8.dp),
        content = {
            Column(Modifier.fillMaxWidth().padding(horizontal = 12.dp, vertical = 11.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
                    EditorialIcon(icon, Modifier.size(17.dp), Palette.AccentSoft)
                    Spacer(Modifier.weight(1f))
                    EditorialIcon(EditorialIconKind.ChevronRight, Modifier.size(16.dp), Palette.Muted)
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
        "running" -> Palette.Cyan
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
        containerColor = Palette.Surface,
        borderColor = Palette.Border,
        pressedBackground = Palette.SurfaceRaised,
        shape = RoundedCornerShape(7.dp),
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

@Composable
private fun ModelsPage(
    state: MonitoringUiState,
    connection: BackendConnectionState,
    token: String,
    vm: MonitoringViewModel,
    showTraining: (RunFilter) -> Unit,
    openRun: (String) -> Unit,
) {
    var retrainModel by remember { mutableStateOf<SavedModelDto?>(null) }
    var predictModel by remember { mutableStateOf<SavedModelDto?>(null) }
    var query by rememberSaveable { mutableStateOf("") }
    val searchInteractionSource = remember { MutableInteractionSource() }
    val searchFocused by searchInteractionSource.collectIsFocusedAsState()
    val searchBorderColor by animateColorAsState(
        targetValue = if (searchFocused) Palette.Accent else Palette.Border,
        animationSpec = tween(170, easing = FastOutSlowInEasing),
        label = "model-search-border",
    )
    val searchIconColor by animateColorAsState(
        targetValue = if (searchFocused) Palette.AccentSoft else Palette.SecondaryInk,
        animationSpec = tween(170, easing = FastOutSlowInEasing),
        label = "model-search-icon",
    )
    val listState = rememberLazyListState()
    val scope = rememberCoroutineScope()
    LaunchedEffect(state.message) {
        if (state.message?.startsWith("Retraining job ") == true) {
            retrainModel = null
            vm.dismissMessage()
            showTraining(RunFilter.All)
        }
    }
    LaunchedEffect(token) { vm.refreshModels(token) }
    val visibleModels = state.models.filter { model ->
        val latest = model.versions.maxByOrNull { it.versionNumber }
        val dataset = latest?.let { versionDatasetName(model, it, state.datasets) }.orEmpty()
        "${model.name} ${latest?.algorithm.orEmpty()} ${model.problemType} $dataset".contains(query.trim(), ignoreCase = true)
    }
    LazyColumn(state = listState, modifier = Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(0.dp), contentPadding = PaddingValues(bottom = 18.dp)) {
        item(key = "workspace-overview") {
            HomePage(
                state = state,
                connection = connection,
                showModels = { scope.launch { listState.animateScrollToItem(1) } },
                showTraining = showTraining,
                openRun = openRun,
            )
        }
        item(key = "models-heading") {
            Row(Modifier.fillMaxWidth().padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                    Text("Saved models", style = MaterialTheme.typography.headlineSmall)
                    TechnicalLabel("${state.models.size.toString().padStart(2, '0')} MODELS · SEARCH AND MANAGE", color = Palette.SecondaryInk)
                }
                IconButton(onClick = { vm.refreshModels(token) }, enabled = !state.modelsRefreshing,
                    modifier = Modifier.sizeIn(minWidth = 48.dp, minHeight = 48.dp).semantics { contentDescription = "Refresh saved models" }) {
                    if (state.modelsRefreshing || state.isRefreshing) CircularProgressIndicator(Modifier.size(19.dp), strokeWidth = 1.7.dp, color = Palette.Accent)
                    else Text("↻", style = MaterialTheme.typography.titleLarge, color = Palette.SecondaryInk)
                }
            }
        }
        item(key = "models-search") {
            OutlinedTextField(
                value = query,
                onValueChange = { query = it },
                modifier = Modifier.fillMaxWidth(),
                interactionSource = searchInteractionSource,
                singleLine = true,
                placeholder = { Text("Search models, algorithms or datasets", color = Palette.Muted) },
                leadingIcon = { Text("⌕", color = searchIconColor, style = MaterialTheme.typography.titleLarge) },
                trailingIcon = if (query.isNotEmpty()) ({
                    IconButton(onClick = { query = "" }, modifier = Modifier.sizeIn(minWidth = 48.dp, minHeight = 48.dp).semantics { contentDescription = "Clear search" }) { Text("×") }
                }) else null,
                shape = RoundedCornerShape(7.dp),
                textStyle = MaterialTheme.typography.bodyMedium,
                colors = OutlinedTextFieldDefaults.colors(
                    focusedBorderColor = searchBorderColor,
                    unfocusedBorderColor = searchBorderColor,
                    focusedContainerColor = Palette.Surface,
                    unfocusedContainerColor = Palette.Surface,
                    focusedTextColor = Palette.Ink,
                    unfocusedTextColor = Palette.Ink,
                    cursorColor = Palette.AccentSoft,
                ),
            )
        }
        item(key = "models-feedback") {
            if (state.modelsError != null) {
                Notice(state.modelsError, true)
                TextButton(onClick = { vm.refreshModels(token) }, modifier = Modifier.heightIn(min = 48.dp)) { Text("RETRY", style = MaterialTheme.typography.labelSmall) }
            }
            if (state.partialErrors.isNotEmpty()) {
                Text("Some workspace information is temporarily unavailable.", style = MaterialTheme.typography.bodySmall, color = Palette.Warning)
                TextButton(onClick = { vm.refresh(token) }, modifier = Modifier.heightIn(min = 44.dp)) { Text("RETRY WORKSPACE DATA", style = MaterialTheme.typography.labelSmall) }
            }
            ErrorPanel(state) { vm.refresh(token) }
            EditorialDivider(Modifier.padding(top = 8.dp, bottom = 4.dp))
        }
        if (state.models.isEmpty() && !state.modelsRefreshing && state.modelsError == null) {
            item { EditorialEmptyState("No saved models yet.", "Save a completed candidate from the web workspace to see it here.") }
        }
        if (visibleModels.isEmpty() && state.models.isNotEmpty() && query.isNotBlank()) {
            item { EditorialEmptyState("No matches.", "Try another model, algorithm, or dataset name.") }
        }
        items(visibleModels, key = { it.id }) { model ->
            var showVersionHistory by remember(model.id) { mutableStateOf(false) }
            val latestModelVersion = model.versions.maxByOrNull { it.versionNumber }
            val latestDatasetName = latestModelVersion?.let { versionDatasetName(model, it, state.datasets) }
                ?: state.datasets.firstOrNull { it.id == model.sourceDatasetId }?.name
                ?: "Source dataset"
            WorkspaceCard(Modifier.padding(vertical = 7.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(11.dp)) {
                    Surface(shape = RoundedCornerShape(7.dp), color = Palette.Accent.copy(alpha = .12f)) {
                        Box(Modifier.size(38.dp), contentAlignment = Alignment.Center) {
                            EditorialIcon(EditorialIconKind.Layers, Modifier.size(21.dp), Palette.AccentSoft)
                        }
                    }
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        Text(readableModelName(model.name), style = MaterialTheme.typography.titleLarge, maxLines = 2, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                        TechnicalLabel("${latestModelVersion?.algorithm ?: "MODEL"} · ${model.problemType}", color = Palette.AccentSoft)
                    }
                    latestModelVersion?.let { TechnicalLabel("V${it.versionNumber}", color = Palette.Cyan) }
                }
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        TechnicalLabel("TRAINING DATA", color = Palette.Muted)
                        Text(latestDatasetName, style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                    }
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        TechnicalLabel("LAST TRAINED", color = Palette.Muted)
                        Text(latestModelVersion?.let { formatLocalTimestamp(it.createdAt) } ?: "Unavailable", style = MaterialTheme.typography.bodySmall, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                    }
                }
                latestModelVersion?.let { version ->
                    val sourceVersionId = version.trainingParameters["source_model_version_id"]?.takeIf { it.isJsonPrimitive }?.asString
                    val sourceVersionNumber = model.versions.firstOrNull { it.id == sourceVersionId }?.versionNumber
                    if (sourceVersionNumber != null) TechnicalLabel("RETRAINED FROM V$sourceVersionNumber", color = Palette.SecondaryInk)
                    val keys = if (model.problemType.equals("classification", true)) listOf("accuracy", "f1") else listOf("rmse", "r2")
                    MetricGrid(keys.map { key -> key.uppercase() to formatModelMetric(version.metrics[key], key == "accuracy" || key == "f1") })
                }
                Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    PrimaryActionButton(
                        "Predict",
                        { predictModel = model; vm.openPrediction(token, model.id) },
                        Modifier.weight(1f),
                        enabled = state.activeAction == null && latestModelVersion != null,
                        pressFeedback = true,
                    )
                    SecondaryActionButton("Retrain", { retrainModel = model }, Modifier.weight(1f), state.activeAction == null && latestModelVersion != null, pressFeedback = true)
                }
                if (model.versions.isNotEmpty()) {
                    TextButton(
                        onClick = { showVersionHistory = !showVersionHistory },
                        modifier = Modifier.fillMaxWidth().heightIn(min = 44.dp),
                        contentPadding = PaddingValues(horizontal = 8.dp, vertical = 2.dp),
                    ) {
                        Text(
                            if (showVersionHistory) "HIDE VERSION HISTORY" else "VERSION HISTORY · ${model.versions.size}",
                            style = MaterialTheme.typography.labelSmall,
                            color = Palette.AccentSoft,
                        )
                    }
                    androidx.compose.animation.AnimatedVisibility(
                        visible = showVersionHistory,
                        enter = androidx.compose.animation.fadeIn(tween(180)) + androidx.compose.animation.expandVertically(tween(180)),
                        exit = androidx.compose.animation.fadeOut(tween(130)) + androidx.compose.animation.shrinkVertically(tween(130)),
                    ) {
                        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                            model.versions.sortedByDescending { it.versionNumber }.forEach { version ->
                                Column(
                                    Modifier.fillMaxWidth().clip(RoundedCornerShape(6.dp)).background(Palette.Background).padding(10.dp),
                                    verticalArrangement = Arrangement.spacedBy(4.dp),
                                ) {
                                    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
                                        Text("VERSION ${version.versionNumber}", style = MaterialTheme.typography.labelSmall, color = if (version.id == latestModelVersion?.id) Palette.Cyan else Palette.AccentSoft)
                                        if (version.id == latestModelVersion?.id) TechnicalLabel("LATEST", color = Palette.Cyan)
                                    }
                                    Text(version.algorithm, style = MaterialTheme.typography.bodyMedium)
                                    Text("${versionDatasetName(model, version, state.datasets)} · ${formatLocalTimestamp(version.createdAt)}", style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)
                                    val versionKeys = if (model.problemType.equals("classification", true)) listOf("accuracy", "f1") else listOf("rmse", "r2")
                                    MetricGrid(versionKeys.map { key -> key.uppercase() to formatModelMetric(version.metrics[key], key == "accuracy" || key == "f1") })
                                    version.trainingParameters["test_size"]?.takeIf { it.isJsonPrimitive }?.let { value ->
                                        TechnicalLabel("TEST SIZE · ${value.asString}", color = Palette.Muted)
                                    }
                                }
                            }
                        }
                    }
                } else {
                    Text("No saved versions are available yet.", style = MaterialTheme.typography.bodySmall, color = Palette.Warning)
                }
            }
        }
    }
    retrainModel?.let { model ->
        val latest = model.versions.maxByOrNull { it.versionNumber }
        val available = if (model.problemType.equals("classification", true)) state.algorithms.classification else state.algorithms.regression
        val sourceAlgorithm = latest?.algorithm
        val algorithmAvailable = sourceAlgorithm != null && sourceAlgorithm in available
        AlertDialog(onDismissRequest = { retrainModel = null }, title = { Text("Retrain ${readableModelName(model.name)}") },
            text = { Column(Modifier.heightIn(max = 360.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text("The backend uses the latest version's dataset and saved preprocessing settings by default.", color = Palette.Muted)
                TechnicalLabel("SOURCE VERSION · V${latest?.versionNumber ?: "—"}", color = Palette.Cyan)
                TechnicalLabel("ALGORITHM · ${sourceAlgorithm ?: "UNAVAILABLE"} · LOCKED", color = Palette.AccentSoft)
                Text("Dataset · ${latest?.let { versionDatasetName(model, it, state.datasets) } ?: state.datasets.firstOrNull { it.id == model.sourceDatasetId }?.name ?: "Source dataset"}", style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)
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

@Composable
private fun PredictionPage(state: MonitoringUiState, token: String, vm: MonitoringViewModel) {
    var predictModel by remember { mutableStateOf<SavedModelDto?>(null) }
    LazyColumn(Modifier.fillMaxSize(), verticalArrangement = Arrangement.spacedBy(0.dp), contentPadding = PaddingValues(bottom = 18.dp)) {
        item(key = "prediction-heading") {
            EditorialScreenHeader("Prediction.", "INFERENCE WORKSPACE · SAVED MODEL VERSIONS")
            WorkspaceCard {
                TechnicalLabel("SELECT A MODEL", color = Palette.AccentSoft)
                Text("Choose a saved model to load its actual feature schema.", style = MaterialTheme.typography.bodyMedium, color = Palette.SecondaryInk)
                TechnicalLabel("INPUTS AND CATEGORIES COME FROM THE MODEL SCHEMA", color = Palette.Muted)
            }
        }
        item(key = "prediction-feedback") {
            ErrorPanel(state) { vm.refresh(token) }
            state.actionError?.let { Notice(it, true) }
            state.predictionResult?.let { result ->
                WorkspaceCard(borderColor = Palette.Success.copy(alpha = .4f), containerColor = Palette.Success.copy(alpha = .06f)) {
                    TechnicalLabel("LATEST PREDICTION · ${result.algorithm} · V${result.version}", color = Palette.Success)
                    Text(
                        result.predictedLabel?.takeUnless { it.isJsonNull }?.asString ?: result.predictions.firstOrNull()?.takeUnless { it.isJsonNull }?.asString ?: "Result unavailable",
                        style = MaterialTheme.typography.headlineMedium,
                    )
                    result.probabilityPairs?.firstOrNull()?.forEach { pair ->
                        Text("${pair.classLabel.asString} · ${"%.1f".format(pair.probability * 100)}%", style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)
                    }
                }
            }
        }
        if (state.models.isEmpty() && !state.isLoading && state.modelsError == null) {
            item { EditorialEmptyState("No saved models.", "Save a model before running predictions.") }
        }
        if (state.modelsError != null) {
            item { Notice(state.modelsError, true); TextButton(onClick = { vm.refreshModels(token) }, modifier = Modifier.heightIn(min = 48.dp)) { Text("RETRY MODELS", style = MaterialTheme.typography.labelSmall) } }
        }
        items(state.models, key = { "prediction-${it.id}" }) { model ->
            val latest = model.versions.maxByOrNull { it.versionNumber }
            WorkspaceCard(Modifier.padding(vertical = 6.dp)) {
                Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                    Surface(shape = RoundedCornerShape(7.dp), color = Palette.Cyan.copy(alpha = .1f)) {
                        Box(Modifier.size(36.dp), contentAlignment = Alignment.Center) { EditorialIcon(EditorialIconKind.Prediction, Modifier.size(20.dp), Palette.Cyan) }
                    }
                    Column(Modifier.weight(1f), verticalArrangement = Arrangement.spacedBy(3.dp)) {
                        Text(readableModelName(model.name), style = MaterialTheme.typography.titleMedium, maxLines = 1, overflow = androidx.compose.ui.text.style.TextOverflow.Ellipsis)
                        TechnicalLabel("${latest?.algorithm ?: "NO SAVED VERSION"} · ${model.problemType}", color = Palette.SecondaryInk)
                    }
                    latest?.let { TechnicalLabel("V${it.versionNumber}", color = Palette.Cyan) }
                }
                Text(
                    latest?.let { versionDatasetName(model, it, state.datasets) } ?: "This model has no version to predict with.",
                    style = MaterialTheme.typography.bodySmall,
                    color = if (latest == null) Palette.Warning else Palette.SecondaryInk,
                )
                PrimaryActionButton(
                    "Use this model",
                    { predictModel = model; vm.openPrediction(token, model.id) },
                    Modifier.fillMaxWidth(),
                    enabled = latest != null && state.activeAction == null,
                    pressFeedback = true,
                    endIcon = true,
                )
            }
        }
    }
    predictModel?.let { model -> PredictionDialog(model, state, token, vm) { predictModel = null } }
}

private fun versionDatasetName(model: SavedModelDto, version: ModelVersionDto, datasets: List<DatasetDto>): String =
    version.trainingParameters["dataset_name"]?.takeIf { it.isJsonPrimitive }?.asString
        ?: datasets.firstOrNull { it.id == model.sourceDatasetId }?.name
        ?: "Source dataset"

@Composable private fun PredictionDialog(model: SavedModelDto, state: MonitoringUiState, token: String, vm: MonitoringViewModel, close: () -> Unit) {
    var values by remember(model.id) { mutableStateOf<Map<String, String>>(emptyMap()) }
    var inputError by remember(model.id) { mutableStateOf<String?>(null) }
    val schema = state.predictionSchema
    AlertDialog(onDismissRequest = { close(); vm.closePrediction() }, title = { Text("Run prediction · ${readableModelName(model.name)}") },
        text = { Column(Modifier.heightIn(max = 520.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
            when {
                state.activeAction == "prediction-schema" -> {
                    CircularProgressIndicator(Modifier.size(22.dp), strokeWidth = 2.dp, color = Palette.Accent)
                    Text("Loading the saved model's feature schema…", style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)
                }
                schema == null -> {
                    Notice(state.actionError ?: "Model feature details are unavailable.", true)
                    TextButton(onClick = { vm.openPrediction(token, model.id) }, enabled = state.activeAction == null, modifier = Modifier.heightIn(min = 48.dp)) {
                        Text("RETRY MODEL SCHEMA", style = MaterialTheme.typography.labelSmall)
                    }
                }
                else -> {
                    WorkspaceCard {
                        TechnicalLabel("SAVED VERSION · V${schema.version} · ${schema.problemType}", color = Palette.AccentSoft)
                        Text(schema.algorithm, style = MaterialTheme.typography.titleMedium)
                        Text("Training data · ${schema.datasetName}", style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)
                        TechnicalLabel("ENTER VALUES FOR ${schema.features.size} FEATURES", color = Palette.Muted)
                    }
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
                                    modifier = Modifier.fillMaxWidth().clickable { expanded = true }, shape = RoundedCornerShape(6.dp),
                                    trailingIcon = { Text("⌄", modifier = Modifier.padding(horizontal = 12.dp)) },
                                    colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = Palette.Accent, unfocusedBorderColor = Palette.Border, focusedContainerColor = Palette.Surface, unfocusedContainerColor = Palette.Surface, focusedTextColor = Palette.Ink, unfocusedTextColor = Palette.Ink, cursorColor = Palette.AccentSoft))
                                DropdownMenu(expanded = expanded, onDismissRequest = { expanded = false }, modifier = Modifier.fillMaxWidth(.86f).background(Palette.Surface)) {
                                    choices.forEach { choice -> DropdownMenuItem(text = { Text(choice, style = MaterialTheme.typography.bodyMedium) }, onClick = {
                                        values = values + (feature.name to choice); inputError = null; expanded = false
                                    }) }
                                }
                            }
                        } else {
                            OutlinedTextField(value = values[feature.name].orEmpty(), onValueChange = { values = values + (feature.name to it); inputError = null },
                                label = { Text(feature.name + if (feature.required) " *" else "") }, singleLine = true, modifier = Modifier.fillMaxWidth(), shape = RoundedCornerShape(6.dp),
                                keyboardOptions = KeyboardOptions(keyboardType = if (feature.type == "number") KeyboardType.Decimal else KeyboardType.Text),
                                colors = OutlinedTextFieldDefaults.colors(focusedBorderColor = Palette.Accent, unfocusedBorderColor = Palette.Border, focusedContainerColor = Palette.Surface, unfocusedContainerColor = Palette.Surface, focusedTextColor = Palette.Ink, unfocusedTextColor = Palette.Ink, cursorColor = Palette.AccentSoft))
                        }
                        Text(when { feature.type == "number" -> "FINITE NUMBER"; feature.type == "boolean" -> "BOOLEAN"; feature.categories.isNotEmpty() -> "SELECT A KNOWN CATEGORY"; else -> "TEXT INPUT" }, style = MaterialTheme.typography.labelSmall, color = Palette.SecondaryInk)
                    }
                    inputError?.let { Notice(it, true) }; state.actionError?.let { Notice(it, true) }
                    state.predictionResult?.let { result ->
                        val output = result.predictedLabel ?: result.predictions.firstOrNull()
                        WorkspaceCard(borderColor = Palette.Success.copy(alpha = .4f), containerColor = Palette.Success.copy(alpha = .07f)) {
                            TechnicalLabel("PREDICTION RESULT · V${result.version}", color = Palette.Success)
                            Text(output?.takeUnless { it.isJsonNull }?.asString ?: "N/A", style = MaterialTheme.typography.headlineMedium)
                            if (result.problemType.equals("classification", true)) result.probabilityPairs?.firstOrNull()?.filter { it.probability.isFinite() && it.probability in 0.0..1.0 }?.forEach { pair ->
                                Text("${pair.classLabel.asString} · ${"%.1f".format(pair.probability * 100)}%", style = MaterialTheme.typography.bodySmall, color = Palette.SecondaryInk)
                            }
                            Text("${result.algorithm} · v${result.version}", style = MaterialTheme.typography.labelSmall, color = Palette.SecondaryInk)
                        }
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
                Text(job.progressPercentage.takeIf { it in 1..100 }?.let { "$it%" } ?: "RUNNING", style = MaterialTheme.typography.displaySmall.copy(fontSize = 39.sp, lineHeight = 44.sp), color = Palette.AccentSoft)
                if (job.progressPercentage in 1..100) LinearProgressIndicator(progress = { job.progressPercentage / 100f }, modifier = Modifier.fillMaxWidth().height(4.dp), color = Palette.Accent, trackColor = Palette.Border)
                else LinearProgressIndicator(modifier = Modifier.fillMaxWidth().height(4.dp), color = Palette.Accent, trackColor = Palette.Border)
                TechnicalLabel("${stage?.replace('_', ' ') ?: job.currentAlgorithm ?: "MODEL FITTING"} · ${job.elapsedSeconds?.takeIf { it.isFinite() && it >= 0 }?.toInt()?.let { "${it / 60}M ${it % 60}S" } ?: "ELAPSED TIME UNAVAILABLE"}", color = Palette.SecondaryInk)
            }
            Text(modelName ?: job.currentAlgorithm ?: job.algorithms.joinToString().ifBlank { "Training pipeline" }, style = MaterialTheme.typography.titleMedium)
            SemanticStatus(displayJobStatus(job.status), job.status)
            Text("${state.datasets.firstOrNull { it.id == job.datasetId }?.name ?: "Dataset"} · ${job.problemType}", color = Palette.SecondaryInk, style = MaterialTheme.typography.bodySmall)
            TechnicalLabel("STARTED · ${formatLocalTimestamp(job.createdAt)} · JOB ${job.id.take(8)}", color = Palette.Muted)
            stage?.let { Text("Current stage · ${it.replace('_', ' ')}", color = Palette.AccentSoft, style = MaterialTheme.typography.bodySmall) }
            val elapsed = job.elapsedSeconds?.takeIf { it.isFinite() && it >= 0 }?.toInt()?.let { "$it s elapsed" } ?: "Duration unavailable"
            Text(if (job.progressPercentage > 0) "${job.progressPercentage}% · $elapsed" else elapsed, style = MaterialTheme.typography.bodySmall)
            job.errorMessage?.let { Notice(it, true) }
            val recentLogs = job.executionLogs.takeLast(4)
            if (recentLogs.isNotEmpty()) {
                Surface(shape = RoundedCornerShape(6.dp), color = Palette.Background, border = BorderStroke(1.dp, Palette.Border)) {
                    Column(Modifier.fillMaxWidth().padding(10.dp), verticalArrangement = Arrangement.spacedBy(5.dp)) {
                        TechnicalLabel("LATEST TRAINING LOGS", color = Palette.AccentSoft)
                        recentLogs.forEach { log ->
                            Text(
                                listOfNotNull(log.time?.let(::formatLocalTimestamp), log.stage?.replace('_', ' '), log.message).joinToString(" · ").ifBlank { "Training update" },
                                style = MaterialTheme.typography.labelSmall,
                                color = Palette.SecondaryInk,
                            )
                        }
                    }
                }
            }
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
        items(state.notifications, key = { it.id }) { event -> InfoCard(borderColor = if (event.isRead) Palette.Border else Palette.Accent.copy(alpha = .52f)) {
            Text(formatLocalTimestamp(event.createdAt), style = MaterialTheme.typography.labelSmall)
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(7.dp)) {
                Text(if (event.isRead) "○" else "●", color = if (event.isRead) Palette.Decorative else Palette.Accent, modifier = Modifier.semantics { contentDescription = if (event.isRead) "Read" else "Unread" })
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
@Composable private fun InfoCard(borderColor: androidx.compose.ui.graphics.Color = Palette.Border, content: @Composable ColumnScope.() -> Unit) { WorkspaceCard(Modifier.padding(vertical = 6.dp), borderColor = borderColor, content = content) }
@Composable private fun EmptyCard(title: String, text: String) { EditorialEmptyState(title, text) }
@Composable private fun Notice(message: String, error: Boolean = false) { Text(message, color = if (error) Palette.Error else Palette.Success, style = MaterialTheme.typography.bodySmall) }
