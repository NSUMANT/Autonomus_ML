package com.autonomousml.engine.auth

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.compose.LocalLifecycleOwner
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleEventObserver
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.compose.ui.platform.LocalContext
import android.Manifest
import android.content.pm.PackageManager
import android.os.Build
import androidx.core.content.ContextCompat
import com.autonomousml.engine.data.remote.*
import com.autonomousml.engine.monitoring.MonitoringUiState
import com.autonomousml.engine.monitoring.MonitoringViewModel
import com.autonomousml.engine.monitoring.displayJobStatus
import com.autonomousml.engine.monitoring.isActiveTrainingStatus
import com.autonomousml.engine.ui.theme.Palette
import com.autonomousml.engine.notifications.TrainingNotifications

private enum class WorkspaceTab(val title: String, val glyph: String) {
    Home("Home", "⌂"), Models("Models", "▣"), Training("Training", "◷"), Notifications("Notifications", "♧")
}

@Composable
fun WorkspaceScreen(user: UserDto, accessToken: String, onSignOut: () -> Unit,
                    initialJobId: String? = null, initialNotificationId: String? = null,
                    monitoringViewModel: MonitoringViewModel = viewModel()) {
    var tab by rememberSaveable { mutableStateOf(if (initialJobId != null) WorkspaceTab.Training else WorkspaceTab.Home) }
    var showAccount by rememberSaveable { mutableStateOf(false) }
    val state by monitoringViewModel.state.collectAsStateWithLifecycle()
    val lifecycleOwner = LocalLifecycleOwner.current
    val context = LocalContext.current
    val permissionLauncher = rememberLauncherForActivityResult(ActivityResultContracts.RequestPermission()) { }
    LaunchedEffect(Unit) {
        TrainingNotifications.ensureChannel(context)
        if (Build.VERSION.SDK_INT >= 33 && ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            permissionLauncher.launch(Manifest.permission.POST_NOTIFICATIONS)
        }
    }
    LaunchedEffect(state.loaded, state.notifications) { TrainingNotifications.notifyNewEvents(context, state.notifications, state.loaded) }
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
    Scaffold(containerColor = Palette.Background, bottomBar = {
        NavigationBar(containerColor = Palette.Surface) {
            WorkspaceTab.entries.forEach { item ->
                NavigationBarItem(selected = tab == item, onClick = { tab = item },
                    icon = { Text(item.glyph) }, label = { Text(item.title) }, alwaysShowLabel = true)
            }
        }
    }) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).padding(horizontal = 16.dp, vertical = 12.dp)) {
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Text("Autonomous ML", style = MaterialTheme.typography.titleLarge, color = Palette.DeepGreen, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                when (state.apiConnected) {
                    true -> Text("Backend connected", style = MaterialTheme.typography.labelSmall, color = Palette.DeepGreen, modifier = Modifier.padding(top = 12.dp))
                    false -> Text("Backend unavailable", style = MaterialTheme.typography.labelSmall, color = Palette.Error, modifier = Modifier.padding(top = 12.dp))
                    null -> Unit
                }
                TextButton(onClick = { showAccount = true }) { Text("Account") }
            }
            when (tab) {
                WorkspaceTab.Home -> HomePage(user, state, refresh = { monitoringViewModel.refresh(accessToken) },
                    showModels = { tab = WorkspaceTab.Models }, showTraining = { tab = WorkspaceTab.Training })
                WorkspaceTab.Models -> ModelsPage(state, accessToken, monitoringViewModel) { tab = WorkspaceTab.Training }
                WorkspaceTab.Training -> TrainingPage(state, accessToken, monitoringViewModel)
                WorkspaceTab.Notifications -> NotificationsPage(state, accessToken, monitoringViewModel) { event ->
                    monitoringViewModel.focusJob(event.entityId); tab = WorkspaceTab.Training
                }
            }
        }
    }
    if (showAccount) AlertDialog(onDismissRequest = { showAccount = false }, title = { Text("Account settings") },
        text = { Column(verticalArrangement = Arrangement.spacedBy(4.dp)) { Text(user.username, fontWeight = FontWeight.SemiBold); Text(user.email, color = Palette.Muted) } },
        confirmButton = { TextButton(onClick = { showAccount = false; onSignOut() }) { Text("Sign out") } },
        dismissButton = { TextButton(onClick = { showAccount = false }) { Text("Close") } })
}

@Composable private fun HomePage(user: UserDto, state: MonitoringUiState, refresh: () -> Unit, showModels: () -> Unit, showTraining: () -> Unit) {
    Column(Modifier.fillMaxSize().verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
    Page("Welcome, ${user.username}", "Your models and training activity")
    ErrorPanel(state, refresh)
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        StatCard("Saved models", state.models.size.toString(), Modifier.weight(1f))
        StatCard("Active training", state.activeJobCount.toString(), Modifier.weight(1f))
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        StatCard("Completed", state.completedJobCount.toString(), Modifier.weight(1f))
        StatCard("Failed", state.failedJobCount.toString(), Modifier.weight(1f))
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        OutlinedButton(onClick = showModels, modifier = Modifier.weight(1f)) { Text("Saved models") }
        OutlinedButton(onClick = showTraining, modifier = Modifier.weight(1f)) { Text("Training activity") }
    }
    val active = state.jobs.firstOrNull { isActiveTrainingStatus(it.status) }
    if (active != null) InfoCard {
        Text("Current training · ${displayJobStatus(active.status)}", fontWeight = FontWeight.SemiBold)
        Text(active.currentAlgorithm ?: active.algorithms.joinToString(), color = Palette.Muted)
        if (active.progressPercentage in 1..100) LinearProgressIndicator(progress = { active.progressPercentage / 100f }, modifier = Modifier.fillMaxWidth())
        else LinearProgressIndicator(modifier = Modifier.fillMaxWidth())
        Text(if (active.progressPercentage > 0) "${active.progressPercentage}%" else "${active.currentAlgorithm ?: "Training in progress"}", style = MaterialTheme.typography.bodySmall)
    }
    Text("Recent training", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
    val recent = state.jobs.take(5)
    if (recent.isEmpty() && !state.isLoading) EmptyCard("No training activity", "Training jobs started from web or Android appear here.")
    recent.forEach { job -> InfoCard {
        Text(job.currentAlgorithm ?: job.algorithms.joinToString().ifBlank { "Training pipeline" }, fontWeight = FontWeight.SemiBold)
        Text("${displayJobStatus(job.status)} · ${job.createdAt}", color = Palette.Muted, style = MaterialTheme.typography.bodySmall)
    } }
    }
}

@Composable private fun ModelsPage(state: MonitoringUiState, token: String, vm: MonitoringViewModel, openTraining: () -> Unit) {
    var retrainModel by remember { mutableStateOf<SavedModelDto?>(null) }
    var predictModel by remember { mutableStateOf<SavedModelDto?>(null) }
    LaunchedEffect(state.message) {
        if (state.message?.startsWith("Retraining job ") == true) {
            retrainModel = null
            vm.dismissMessage()
            openTraining()
        }
    }
    LaunchedEffect(token) { vm.refreshModels(token) }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        Column(Modifier.weight(1f)) {
            Text("Saved models", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold, color = Palette.DeepGreen)
            Text("Models shared with your web workspace", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
        }
        TextButton(enabled = !state.modelsRefreshing, onClick = { vm.refreshModels(token) }) {
            if (state.modelsRefreshing || state.isRefreshing) CircularProgressIndicator(Modifier.size(18.dp), strokeWidth = 2.dp) else Text("↻")
            Spacer(Modifier.width(5.dp)); Text("Refresh")
        }
    }
    state.modelsError?.let { Column { Notice(it, true); TextButton(onClick = { vm.refreshModels(token) }) { Text("Retry") } } }
    ErrorPanel(state) { vm.refresh(token) }
    LazyColumn(verticalArrangement = Arrangement.spacedBy(9.dp), contentPadding = PaddingValues(bottom = 12.dp)) {
        if (state.models.isEmpty() && !state.modelsRefreshing && state.modelsError == null) item { EmptyCard("No saved models", "Save a completed candidate in the web Pipeline to see it here.") }
        items(state.models, key = { it.id }) { model ->
            InfoCard {
                Text(readableModelName(model.name), style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold)
                Text("${model.versions.lastOrNull()?.algorithm ?: "Model"} · ${model.problemType}", color = Palette.Muted)
                Text("${state.datasets.firstOrNull { it.id == model.sourceDatasetId }?.name ?: "Source dataset"} · ${model.versions.size} version(s)", color = Palette.Muted, style = MaterialTheme.typography.bodySmall)
                model.versions.maxByOrNull { it.versionNumber }?.let { version ->
                    Text("v${version.versionNumber} · ${version.createdAt}", style = MaterialTheme.typography.bodySmall)
                    val keys = if (model.problemType.equals("classification", true)) listOf("accuracy", "f1") else listOf("rmse", "r2")
                    Text(keys.joinToString(" · ") { key -> "$key ${formatModelMetric(version.metrics[key], key == "accuracy" || key == "f1")}" }, color = Palette.Muted, style = MaterialTheme.typography.bodySmall)
                }
                Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                    TextButton(enabled = state.activeAction == null, onClick = { predictModel = model; vm.openPrediction(token, model.id) }) { Text("Run prediction") }
                    TextButton(enabled = state.activeAction == null, onClick = { retrainModel = model }) { Text("Retrain") }
                }
            }
        }
    }
    retrainModel?.let { model ->
        val latest = model.versions.maxByOrNull { it.versionNumber }
        val available = if (model.problemType.equals("classification", true)) state.algorithms.classification else state.algorithms.regression
        val initial = latest?.algorithm?.takeIf { it in available } ?: available.firstOrNull()
        var selected by remember(model.id) { mutableStateOf(initial?.let(::setOf) ?: emptySet()) }
        AlertDialog(onDismissRequest = { retrainModel = null }, title = { Text("Retrain ${readableModelName(model.name)}") },
            text = { Column(Modifier.heightIn(max = 360.dp).verticalScroll(rememberScrollState())) {
                Text("The backend will reuse the saved dataset, target, preprocessing settings, and training defaults.", color = Palette.Muted)
                if (available.isEmpty()) Text("Training options are unavailable. Retry after reconnecting.", color = Palette.Error)
                available.forEach { algorithm -> Row {
                    Checkbox(checked = algorithm in selected, onCheckedChange = { checked -> selected = if (checked) selected + algorithm else selected - algorithm })
                    Text(algorithm, modifier = Modifier.padding(top = 12.dp))
                } }
                state.actionError?.let { Notice(it, true) }
            } },
            confirmButton = { TextButton(enabled = selected.isNotEmpty() && state.activeAction == null, onClick = {
                vm.startRetraining(token, model, RetrainingRequestDto(selected.toList(), testSize = latest?.trainingParameters?.get("test_size")?.takeIf { it.isJsonPrimitive }?.asDouble ?: 0.2,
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
                    Text("${schema.algorithm} · v${schema.version} · ${schema.problemType}", color = Palette.Muted)
                    schema.features.forEach { feature ->
                        OutlinedTextField(value = values[feature.name].orEmpty(), onValueChange = { values = values + (feature.name to it); inputError = null },
                            label = { Text(feature.name + if (feature.required) " *" else "") }, singleLine = true, modifier = Modifier.fillMaxWidth())
                        Text(when { feature.type == "number" -> "Enter a finite number"; feature.type == "boolean" -> "Enter true or false"; feature.categories.isNotEmpty() -> "Known: ${feature.categories.take(8).joinToString()}"; else -> "Text input" }, style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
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
        confirmButton = { TextButton(enabled = schema != null && state.activeAction == null, onClick = {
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
        }) { Text(if (state.activeAction == "prediction") "Predicting…" else "Predict") } },
        dismissButton = { TextButton(onClick = { close(); vm.closePrediction() }) { Text("Close") } })
}

@Composable private fun TrainingPage(state: MonitoringUiState, token: String, vm: MonitoringViewModel) {
    var cancelJob by remember { mutableStateOf<MonitoringJobDto?>(null) }
    var saveCandidate by remember { mutableStateOf<Pair<MonitoringJobDto, TrainingCandidateDto>?>(null) }
    val listState = rememberLazyListState()
    LaunchedEffect(state.focusedJobId, state.jobs) {
        val index = state.jobs.indexOfFirst { it.id == state.focusedJobId }
        if (index >= 0) listState.animateScrollToItem(index)
    }
    Page("Training activity", "Training and retraining from all your devices")
    ErrorPanel(state) { vm.refresh(token) }
    state.actionError?.let { Notice(it, true) }; state.message?.let { Notice(it) }
    LazyColumn(state = listState, verticalArrangement = Arrangement.spacedBy(9.dp), contentPadding = PaddingValues(bottom = 12.dp)) {
        if (state.jobs.isEmpty() && !state.isLoading) item { EmptyCard("No training jobs", "Jobs started on the web or Android appear here.") }
        items(state.jobs, key = { it.id }) { job -> InfoCard {
            val modelName = job.sourceModelId?.let { id -> state.models.firstOrNull { it.id == id }?.let { readableModelName(it.name) } }
            val stage = job.executionLogs.lastOrNull { !it.stage.isNullOrBlank() }?.stage
            Text("${modelName ?: job.currentAlgorithm ?: job.algorithms.joinToString().ifBlank { "Training pipeline" }} · ${displayJobStatus(job.status)}", fontWeight = FontWeight.SemiBold)
            Text("${state.datasets.firstOrNull { it.id == job.datasetId }?.name ?: "Dataset"} · ${job.problemType} · ${job.createdAt}", color = Palette.Muted, style = MaterialTheme.typography.bodySmall)
            stage?.let { Text("Stage: ${it.replace('_', ' ')}", color = Palette.DeepGreen, style = MaterialTheme.typography.bodySmall) }
            when { job.progressPercentage in 1..100 -> LinearProgressIndicator(progress = { job.progressPercentage / 100f }, modifier = Modifier.fillMaxWidth()); isActiveTrainingStatus(job.status) -> LinearProgressIndicator(modifier = Modifier.fillMaxWidth()) }
            val elapsed = job.elapsedSeconds?.takeIf { it.isFinite() && it >= 0 }?.toInt()?.let { "$it s elapsed" } ?: "Duration unavailable"
            Text(if (job.progressPercentage > 0) "${job.progressPercentage}% · $elapsed" else elapsed, style = MaterialTheme.typography.bodySmall)
            job.errorMessage?.let { Notice(it, true) }
            if (job.status.lowercase() in setOf("pending", "queued", "running", "cancelling")) TextButton(enabled = state.activeAction == null, onClick = { cancelJob = job }) { Text(if (job.status == "cancelling") "Retry cancellation" else "Cancel training") }
            if (job.experiments.isNotEmpty()) {
                HorizontalDivider(Modifier.padding(vertical = 5.dp))
                Text("Candidate results", style = MaterialTheme.typography.titleSmall, fontWeight = FontWeight.SemiBold)
                job.experiments.forEach { candidate ->
                    val alreadySaved = state.models.any { model -> model.versions.any { it.experimentId == candidate.id } }
                    Column(Modifier.fillMaxWidth().padding(vertical = 5.dp), verticalArrangement = Arrangement.spacedBy(2.dp)) {
                        Text(candidate.algorithm, fontWeight = FontWeight.Medium)
                        Text("${displayJobStatus(candidate.status)}${candidate.executionSeconds?.takeIf { it.isFinite() && it >= 0 }?.let { " · ${"%.1f".format(it)} s" } ?: ""}", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
                        if (candidate.status.equals("completed", true)) {
                            val metrics = if (job.problemType.equals("classification", true)) listOf("accuracy", "precision", "recall", "f1") else listOf("mae", "rmse", "r2")
                            Text(metrics.joinToString(" · ") { key -> "$key ${formatCandidateMetric(candidate.metrics[key], key in setOf("accuracy", "precision", "recall", "f1"))}" }, style = MaterialTheme.typography.bodySmall)
                            TextButton(enabled = !alreadySaved && state.activeAction == null, onClick = { saveCandidate = job to candidate }) { Text(if (alreadySaved) "Saved" else if (state.activeAction == "save:${candidate.id}") "Saving…" else "Save model") }
                        } else {
                            candidate.errorMessage?.takeIf { it.isNotBlank() }?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Palette.Error) }
                        }
                    }
                }
            }
        } }
    }
    cancelJob?.let { job -> AlertDialog(onDismissRequest = { cancelJob = null }, title = { Text("Cancel training?") }, text = { Text("The backend will confirm cancellation. New training remains blocked until then.") },
        confirmButton = { TextButton(onClick = { cancelJob = null; vm.cancelJob(token, job.id) }) { Text("Cancel training") } }, dismissButton = { TextButton(onClick = { cancelJob = null }) { Text("Keep running") } }) }
    saveCandidate?.let { (job, candidate) ->
        var name by remember(candidate.id) { mutableStateOf(candidate.algorithm) }
        AlertDialog(onDismissRequest = { if (state.activeAction != "save:${candidate.id}") saveCandidate = null },
            title = { Text("Save ${candidate.algorithm} model?") },
            text = { Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                Text("The completed candidate and its trained artifact will be added to your shared Models collection.")
                OutlinedTextField(value = name, onValueChange = { name = it }, label = { Text("Model name") }, singleLine = true)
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
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        Column(Modifier.weight(1f)) {
            Text("Notifications", style = MaterialTheme.typography.titleLarge, fontWeight = FontWeight.SemiBold, color = Palette.DeepGreen)
            Text("Training lifecycle updates from the shared backend", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
        }
        TextButton(enabled = state.notifications.isNotEmpty() && state.activeAction == null, onClick = { confirmClear = true }) { Text("Clear all") }
    }
    ErrorPanel(state) { vm.refresh(token) }
    state.actionError?.let { Notice(it, true) }
    LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp), contentPadding = PaddingValues(bottom = 12.dp)) {
        if (state.notifications.isEmpty() && !state.isLoading) item { EmptyCard("You're all caught up", "Training lifecycle updates will appear here.") }
        if (state.notifications.any { !it.isRead }) item { TextButton(enabled = state.activeAction == null, onClick = { vm.markAllRead(token); TrainingNotifications.dismissAll(context) }) { Text("Mark all as read") } }
        items(state.notifications, key = { it.id }) { event -> InfoCard {
            Text(event.title, fontWeight = FontWeight.SemiBold)
            Text(event.description, color = Palette.Muted)
            Text("${event.status.replace('_', ' ')} · ${event.createdAt}", style = MaterialTheme.typography.bodySmall, color = Palette.DeepGreen)
            Row {
                TextButton(onClick = { openTraining(event) }) { Text("View training") }
                if (!event.isRead) TextButton(enabled = state.activeAction == null, onClick = { vm.markRead(token, event.id); TrainingNotifications.dismiss(context, event.id) }) { Text("Mark read") }
                TextButton(enabled = state.activeAction == null, onClick = { vm.clearNotification(token, event.id); TrainingNotifications.dismiss(context, event.id) }) { Text("Dismiss") }
            }
        } }
    }
    if (confirmClear) AlertDialog(onDismissRequest = { confirmClear = false }, title = { Text("Clear all notifications?") },
        text = { Text("This only clears notifications. Training history, saved models, and model artifacts will remain unchanged.") },
        confirmButton = { TextButton(enabled = state.activeAction == null, onClick = { confirmClear = false; vm.clearNotifications(token); TrainingNotifications.dismissAll(context) }) { Text("Clear all") } },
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

@Composable private fun ErrorPanel(state: MonitoringUiState, retry: () -> Unit) {
    if (state.isLoading) LinearProgressIndicator(Modifier.fillMaxWidth())
    state.error?.let { Notice(it, true); TextButton(onClick = retry) { Text("Retry") } }
    if (state.isRefreshing) Text("Syncing…", color = Palette.Muted, style = MaterialTheme.typography.labelSmall)
}
@Composable private fun Page(title: String, subtitle: String) { Text(title, style = MaterialTheme.typography.headlineSmall, color = Palette.Ink, fontWeight = FontWeight.SemiBold); Text(subtitle, style = MaterialTheme.typography.bodySmall, color = Palette.Muted); Spacer(Modifier.height(8.dp)) }
@Composable private fun StatCard(label: String, value: String, modifier: Modifier = Modifier) { Card(modifier, colors = CardDefaults.cardColors(containerColor = Palette.Surface), border = BorderStroke(1.dp, Palette.Border)) { Column(Modifier.padding(12.dp)) { Text(value, style = MaterialTheme.typography.titleLarge, color = Palette.DeepGreen, fontWeight = FontWeight.Bold); Text(label, style = MaterialTheme.typography.labelSmall, color = Palette.Muted) } } }
@Composable private fun InfoCard(content: @Composable ColumnScope.() -> Unit) { Card(Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp), colors = CardDefaults.cardColors(containerColor = Palette.Surface), border = BorderStroke(1.dp, Palette.Border)) { Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(5.dp), content = content) } }
@Composable private fun EmptyCard(title: String, text: String) { InfoCard { Text(title, fontWeight = FontWeight.SemiBold); Text(text, color = Palette.Muted) } }
@Composable private fun Notice(message: String, error: Boolean = false) { Text(message, color = if (error) Palette.Error else Palette.DeepGreen, style = MaterialTheme.typography.bodySmall) }
