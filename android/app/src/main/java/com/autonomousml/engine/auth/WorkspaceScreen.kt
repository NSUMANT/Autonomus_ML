package com.autonomousml.engine.auth

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.lifecycle.viewmodel.compose.viewModel
import com.autonomousml.engine.data.remote.*
import com.autonomousml.engine.monitoring.MonitoringViewModel
import com.autonomousml.engine.monitoring.displayJobStatus
import com.autonomousml.engine.ui.theme.Palette

private enum class WorkspaceTab(val label: String, val glyph: String) {
    Home("Home", "⌂"), Monitoring("Monitor", "⌁"), Models("Models", "▣"), Alerts("Alerts", "♧"), Profile("Profile", "●")
}

@Composable
fun WorkspaceScreen(user: UserDto, accessToken: String, onSignOut: () -> Unit,
                    monitoringViewModel: MonitoringViewModel = viewModel()) {
    var selectedTab by rememberSaveable { mutableStateOf(WorkspaceTab.Home) }
    val state by monitoringViewModel.state.collectAsStateWithLifecycle()
    DisposableEffect(accessToken) { onDispose { monitoringViewModel.clear() } }
    LaunchedEffect(accessToken) { monitoringViewModel.startPolling(accessToken) }
    LaunchedEffect(state.sessionExpired) { if (state.sessionExpired) onSignOut() }
    Scaffold(containerColor = Palette.Background, bottomBar = {
        NavigationBar(containerColor = Palette.Surface) {
            WorkspaceTab.entries.forEach { tab ->
                NavigationBarItem(selectedTab == tab, { selectedTab = tab },
                    icon = { Text(tab.glyph) }, label = { Text(tab.label) },
                    alwaysShowLabel = false)
            }
        }
    }) { padding ->
        Column(Modifier.fillMaxSize().padding(padding).padding(horizontal = 18.dp, vertical = 14.dp)) {
            when (selectedTab) {
                WorkspaceTab.Home -> HomePage(user, state, { monitoringViewModel.refresh(accessToken) })
                WorkspaceTab.Monitoring -> MonitoringPage(state, accessToken, monitoringViewModel)
                WorkspaceTab.Models -> ModelsPage(state, accessToken, monitoringViewModel)
                WorkspaceTab.Alerts -> AlertsPage(state, accessToken, monitoringViewModel)
                WorkspaceTab.Profile -> ProfilePage(user, onSignOut)
            }
        }
    }
}

@Composable private fun HomePage(user: UserDto, state: com.autonomousml.engine.monitoring.MonitoringUiState, refresh: () -> Unit) {
    Page("Welcome, ${user.username}", "Shared workspace overview")
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        StatCard("Datasets", state.datasets.size.toString(), Modifier.weight(1f))
        StatCard("Saved models", state.models.size.toString(), Modifier.weight(1f))
        StatCard("Active jobs", state.activeJobCount.toString(), Modifier.weight(1f))
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        StatCard("Unread alerts", state.unreadCount.toString(), Modifier.weight(1f))
        StatCard("Completed jobs", state.completedJobCount.toString(), Modifier.weight(1f))
        StatCard("Failed jobs", state.failedJobCount.toString(), Modifier.weight(1f))
    }
    InfoCard {
        Text("API connectivity · ${when (state.apiConnected) { true -> "Connected"; false -> "Unavailable"; null -> "Checking…" }}", fontWeight = FontWeight.SemiBold, color = if (state.apiConnected == false) Palette.Error else Palette.DeepGreen)
        Text("Database health is not exposed by the backend health API.", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
    }
    ErrorPanel(state.error, state.partialErrors, state.isLoading, state.isRefreshing, refresh)
    Text("Recent activity", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, color = Palette.Ink)
    ContentList(state.activity.take(8).map { "${it.title}\n${it.description}\n${it.createdAt}" }, "Activity appears here as jobs and monitoring events are recorded.")
    Text("Datasets", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, color = Palette.Ink)
    ContentList(state.datasets.take(8).map { "${it.name} · ${it.rowCount} rows · ${it.columnCount} columns" }, "No datasets in this account yet.")
}

@Composable private fun MonitoringPage(state: com.autonomousml.engine.monitoring.MonitoringUiState, token: String, vm: MonitoringViewModel) {
    var jobToCancel by remember { mutableStateOf<MonitoringJobDto?>(null) }
    var candidateToSave by remember { mutableStateOf<Pair<MonitoringJobDto, String>?>(null) }
    var confirmClearJobs by remember { mutableStateOf(false) }
    var confirmClearActivity by remember { mutableStateOf(false) }
    Page("System Monitoring", "Jobs, retraining, drift, and operational history")
    InfoCard {
        Text("Platform status · ${when (state.apiConnected) { true -> "API connected"; false -> "API unavailable"; null -> "Checking connection" }}", fontWeight = FontWeight.SemiBold, color = if (state.apiConnected == false) Palette.Error else Palette.DeepGreen)
        Text("${state.activeJobCount} active training/retraining · ${state.activePreprocessingJobCount} active preprocessing · ${state.completedJobCount} completed · ${state.failedJobCount} failed", color = Palette.Muted)
        Text("Database health is not exposed by the backend.", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
    }
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        TextButton(onClick = { vm.refresh(token) }) { Text(if (state.isRefreshing) "Refreshing…" else "Refresh") }
        TextButton(enabled = state.clearableJobCount > 0 && state.activeAction == null, onClick = { confirmClearJobs = true }) { Text("Clear finished") }
        if (state.activity.isNotEmpty()) TextButton(onClick = { confirmClearActivity = true }) { Text("Clear activity") }
    }
    ErrorPanel(state.error, state.partialErrors, state.isLoading, state.isRefreshing) { vm.refresh(token) }
    state.actionError?.let { Notice(it, true) }
    state.message?.let { Notice(it) }
    LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp), contentPadding = PaddingValues(bottom = 18.dp)) {
        if (state.jobs.isEmpty() && !state.isLoading) item { EmptyCard("No training jobs", "Training and retraining jobs from the shared backend will appear here.") }
        items(state.jobs, key = { it.id }) { job ->
            InfoCard {
                Text("${if (job.jobType == "retraining") "Retraining" else "Training"} · ${displayJobStatus(job.status)}", fontWeight = FontWeight.SemiBold, color = Palette.Ink)
                Text("${job.problemType} · ${job.algorithms.joinToString()} · ${job.progressPercentage}%", color = Palette.Muted)
                LinearProgressIndicator(progress = { (job.progressPercentage.coerceIn(0, 100) / 100f) }, modifier = Modifier.fillMaxWidth())
                Text("Started: ${job.startedAt ?: job.createdAt}${job.completedAt?.let { " · Finished: $it" } ?: ""}", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
                job.currentAlgorithm?.let { Text("Current: $it", color = Palette.DeepGreen) }
                job.errorMessage?.let { Notice(it, true) }
                Text("${job.experiments.size} candidates · ${job.elapsedSeconds?.toInt() ?: 0}s", color = Palette.Muted)
                job.experiments.forEach { candidate ->
                    Text("${candidate.algorithm}: ${candidate.status}${candidate.metrics.entries.take(3).joinToString(prefix = if (candidate.metrics.isEmpty()) "" else " · ") { (k, v) -> "$k ${v.asString()}" }}", style = MaterialTheme.typography.bodySmall, color = Palette.Ink)
                }
                if (job.status.lowercase() in setOf("pending", "queued", "running", "cancelling")) TextButton(enabled = state.activeAction == null, onClick = { jobToCancel = job }) { Text(if (job.status.lowercase() == "cancelling") "Retry cancellation" else "Request cancellation") }
                if (job.status.lowercase() == "cancelling") Text("Cancelling…", style = MaterialTheme.typography.labelMedium)
                if (job.experiments.any { it.status == "completed" }) TextButton(onClick = { vm.compareJob(token, job.id) }) { Text("Compare candidates") }
                state.comparisons[job.id]?.let { comparison ->
                    Text("${comparison.primaryMetric} · ${comparison.direction}", fontWeight = FontWeight.Medium)
                    comparison.candidates.forEach { candidate ->
                        Text("${candidate.algorithm} · ${candidate.status}${if (candidate.id == comparison.recommendedCandidateId) " · Recommended" else ""}", fontWeight = FontWeight.Medium)
                        if (candidate.metrics.isNotEmpty()) Text(candidate.metrics.entries.joinToString(" · ") { (key, value) -> "$key ${value}" }, style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
                        candidate.executionSeconds?.let { Text("Training duration: ${"%.2f".format(it)}s", style = MaterialTheme.typography.bodySmall, color = Palette.Muted) }
                        candidate.errorMessage?.let { Notice(it, true) }
                        if (candidate.status == "completed") TextButton(enabled = job.jobType == "retraining" && job.sourceModelId != null && state.activeAction == null,
                            onClick = { candidateToSave = job to candidate.id }) {
                            Text(if (job.jobType == "retraining") "Save ${candidate.algorithm} as new version" else "Initial candidate · save in web Pipeline")
                        }
                    }
                }
            }
        }
        item { Text("Preprocessing jobs", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, color = Palette.Ink) }
        if (state.preprocessingJobs.isEmpty() && !state.isLoading) item { EmptyCard("No preprocessing jobs", "Preprocessing job status from the shared backend will appear here.") }
        items(state.preprocessingJobs, key = { "preprocessing-${it.id}" }) { job ->
            InfoCard {
                Text("Preprocessing · ${displayJobStatus(job.status)} · ${job.mode}", fontWeight = FontWeight.SemiBold, color = Palette.Ink)
                Text("${state.datasets.firstOrNull { it.id == job.datasetId }?.name ?: "Dataset"} · ${job.progressPercentage}%", color = Palette.Muted)
                LinearProgressIndicator(progress = { job.progressPercentage.coerceIn(0, 100) / 100f }, modifier = Modifier.fillMaxWidth())
                job.currentOperation?.let { Text("Current operation: $it", color = Palette.DeepGreen) }
                Text("Started: ${job.startTime}${job.endTime?.let { " · Finished: $it" } ?: ""}", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
                job.errorDetails?.let { Notice(it, true) }
                job.resultingDatasetVersionId?.let { Text("Result version: $it", style = MaterialTheme.typography.bodySmall, color = Palette.Muted) }
            }
        }
        item { Text("Drift reports", style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, color = Palette.Ink) }
        items(state.driftReports, key = { it.id }) { report ->
            InfoCard {
                Text("${report.severity.uppercase()} · ${report.status.replace('_', ' ')}", fontWeight = FontWeight.SemiBold, color = Palette.Ink)
                Text("${report.result.driftedFeatureCount}/${report.result.evaluatedFeatureCount} features drifted · ${report.result.referenceRows} reference / ${report.result.currentRows} current rows", color = Palette.Muted)
                Text("Model: ${state.models.firstOrNull { it.id == report.modelId }?.name ?: report.modelId} · ${report.createdAt}", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
                report.result.compatibility?.let { compatibility ->
                    Text(compatibility.message ?: "Schema compatible: ${compatibility.compatible}", color = if (compatibility.compatible) Palette.DeepGreen else Palette.Error)
                    compatibility.missingFeatures.takeIf { it.isNotEmpty() }?.let { Text("Missing: ${it.joinToString()}", color = Palette.Error) }
                    compatibility.additionalFeatures.takeIf { it.isNotEmpty() }?.let { Text("Additional: ${it.joinToString()}", color = Palette.Error) }
                    compatibility.incompatibleFeatures.forEach { Text("${it.feature}: expected ${it.expected}, received ${it.received} (${it.source})", style = MaterialTheme.typography.bodySmall, color = Palette.Error) }
                }
                report.result.features.forEach { feature ->
                    Text("${feature.feature} · ${feature.method} · ${if (feature.drifted == null) "not evaluated" else if (feature.drifted) "drift detected" else "no drift"}${feature.pValue?.let { " · p=${"%.4g".format(it)}" } ?: ""}", style = MaterialTheme.typography.bodySmall, color = if (feature.drifted == true) Palette.Error else Palette.Ink)
                    feature.message?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Palette.Muted) }
                }
                report.result.modelPredictionDrift?.let { prediction ->
                    Text("Prediction distribution · ${prediction.method ?: "unavailable"} · ${prediction.message ?: if (prediction.drifted == true) "drift detected" else if (prediction.drifted == false) "no drift" else "not evaluated"}", style = MaterialTheme.typography.bodySmall, color = if (prediction.drifted == true) Palette.Error else Palette.Ink)
                    prediction.pValue?.let { Text("p=${"%.4g".format(it)}", style = MaterialTheme.typography.bodySmall, color = Palette.Muted) }
                }
                report.result.limitations?.let { Text(it, style = MaterialTheme.typography.bodySmall, color = Palette.Muted) }
            }
        }
    }
    if (confirmClearJobs) AlertDialog(
        onDismissRequest = { confirmClearJobs = false },
        title = { Text("Clear finished jobs?") },
        text = { Text("This hides ${state.clearableJobCount} terminal job(s) from Monitoring. Training history and saved models are retained.") },
        confirmButton = { TextButton(onClick = { confirmClearJobs = false; vm.clearJobs(token) }) { Text("Clear") } },
        dismissButton = { TextButton(onClick = { confirmClearJobs = false }) { Text("Cancel") } },
    )
    if (confirmClearActivity) AlertDialog(
        onDismissRequest = { confirmClearActivity = false },
        title = { Text("Clear operational activity?") },
        text = { Text("This hides activity records from this monitoring view. Jobs and notifications remain available.") },
        confirmButton = { TextButton(onClick = { confirmClearActivity = false; vm.clearActivity(token) }) { Text("Clear activity") } },
        dismissButton = { TextButton(onClick = { confirmClearActivity = false }) { Text("Cancel") } },
    )
    jobToCancel?.let { job -> AlertDialog(
        onDismissRequest = { jobToCancel = null },
        title = { Text("Request job cancellation?") },
        text = { Text("Cancellation stops this ${if (job.jobType == "retraining") "retraining" else "training"} job if it has not reached a terminal state.") },
        confirmButton = { TextButton(onClick = { jobToCancel = null; vm.cancelJob(token, job.id) }) { Text("Request cancellation") } },
        dismissButton = { TextButton(onClick = { jobToCancel = null }) { Text("Keep running") } },
    ) }
    candidateToSave?.let { (job, candidateId) -> AlertDialog(
        onDismissRequest = { candidateToSave = null },
        title = { Text("Save candidate as a new version?") },
        text = { Text("This adds a new version to the saved model and keeps prior versions available.") },
        confirmButton = { TextButton(onClick = { candidateToSave = null; vm.saveCandidate(token, job, candidateId) }) { Text("Save version") } },
        dismissButton = { TextButton(onClick = { candidateToSave = null }) { Text("Cancel") } },
    ) }
}

@Composable private fun ModelsPage(state: com.autonomousml.engine.monitoring.MonitoringUiState, token: String, vm: MonitoringViewModel) {
    var retrainingModel by remember { mutableStateOf<SavedModelDto?>(null) }
    var predictionModel by remember { mutableStateOf<SavedModelDto?>(null) }
    Page("Saved models", "Versions are shared with the web application")
    TextButton(onClick = { vm.refresh(token) }) { Text("Refresh models") }
    ErrorPanel(state.error, state.partialErrors, state.isLoading, state.isRefreshing) { vm.refresh(token) }
    LazyColumn(verticalArrangement = Arrangement.spacedBy(10.dp), contentPadding = PaddingValues(bottom = 18.dp)) {
        if (state.models.isEmpty() && !state.isLoading) item { EmptyCard("No saved models", "Save a candidate from Pipeline or System Monitoring to add it here.") }
        items(state.models, key = { it.id }) { model ->
            InfoCard {
                Text(model.name, style = MaterialTheme.typography.titleMedium, fontWeight = FontWeight.SemiBold, color = Palette.Ink)
                Text("${model.problemType} · ${state.datasets.firstOrNull { it.id == model.sourceDatasetId }?.name ?: "source dataset"}", color = Palette.Muted)
                Text("${model.versions.size} version(s)", color = Palette.DeepGreen)
                model.versions.maxByOrNull { it.versionNumber }?.let { Text("Latest saved version: v${it.versionNumber}", style = MaterialTheme.typography.bodySmall, color = Palette.Muted) }
                TextButton(enabled = state.activeAction == null, onClick = { predictionModel = model; vm.openPrediction(token, model.id) }) { Text("Run prediction") }
                model.versions.sortedByDescending { it.versionNumber }.forEach { version ->
                    HorizontalDivider()
                    Text("v${version.versionNumber} · ${version.algorithm} · ${version.createdAt}", fontWeight = FontWeight.Medium, color = Palette.Ink)
                    Text(version.metrics.entries.joinToString(" · ") { (key, value) -> "$key: ${value.asString()}" }.ifBlank { "No metrics recorded" }, style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
                    val datasetIds = state.datasets.filter { it.id != model.sourceDatasetId }.map { it.id }
                    var selectedDataset by remember(model.id) { mutableStateOf(datasetIds.firstOrNull().orEmpty()) }
                    if (datasetIds.isNotEmpty()) {
                        var expanded by remember(model.id) { mutableStateOf(false) }
                        Box {
                            OutlinedButton(onClick = { expanded = true }) { Text(state.datasets.firstOrNull { it.id == selectedDataset }?.name ?: "Select comparison dataset") }
                            DropdownMenu(expanded, { expanded = false }) {
                                state.datasets.filter { it.id != model.sourceDatasetId }.forEach { dataset ->
                                    DropdownMenuItem(text = { Text(dataset.name) }, onClick = { selectedDataset = dataset.id; expanded = false })
                                }
                            }
                        }
                        TextButton(enabled = state.activeAction == null, onClick = { vm.assessDrift(token, model.id, selectedDataset) }) { Text("Assess drift") }
                    }
                    TextButton(enabled = state.activeAction == null, onClick = { retrainingModel = model }) { Text("Retrain model") }
                }
            }
        }
    }
    retrainingModel?.let { model ->
        val latest = model.versions.maxByOrNull { it.versionNumber }
        val available = if (model.problemType.lowercase() == "classification") state.algorithms.classification else state.algorithms.regression
        val initial = latest?.algorithm?.takeIf { it in available } ?: available.firstOrNull()
        var selected by remember(model.id) { mutableStateOf((initial?.let(::setOf) ?: emptySet())) }
        var testSize by remember(model.id) { mutableFloatStateOf(0.2f) }
        AlertDialog(
            onDismissRequest = { retrainingModel = null },
            title = { Text("Retrain ${model.name}") },
            text = {
                Column(Modifier.heightIn(max = 420.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                    Text("The backend reuses the saved dataset version, target, and preprocessing configuration.", color = Palette.Muted)
                    Text("Algorithms", fontWeight = FontWeight.SemiBold)
                    available.forEach { algorithm ->
                        Row(verticalAlignment = androidx.compose.ui.Alignment.CenterVertically) {
                            Checkbox(checked = algorithm in selected, onCheckedChange = { checked ->
                                selected = if (checked) selected + algorithm else selected - algorithm
                            })
                            Text(algorithm)
                        }
                    }
                    Text("Test split: ${(testSize * 100).toInt()}%", fontWeight = FontWeight.Medium)
                    Slider(value = testSize, onValueChange = { testSize = it }, valueRange = 0.1f..0.5f, steps = 3)
                }
            },
            confirmButton = {
                TextButton(enabled = selected.isNotEmpty() && state.activeAction == null, onClick = {
                    vm.startRetraining(token, model, RetrainingRequestDto(selected.toList(), testSize.toDouble(), 42,
                        preprocessingEnabled = null))
                    retrainingModel = null
                }) { Text("Start retraining") }
            },
            dismissButton = { TextButton(onClick = { retrainingModel = null }) { Text("Cancel") } },
        )
    }
    predictionModel?.let { model ->
        var values by remember(model.id) { mutableStateOf<Map<String, String>>(emptyMap()) }
        var inputError by remember(model.id) { mutableStateOf<String?>(null) }
        val schema = state.predictionSchema
        AlertDialog(
            onDismissRequest = { predictionModel = null; vm.closePrediction() },
            title = { Text("Run prediction · ${model.name}") },
            text = {
                Column(Modifier.heightIn(max = 520.dp).verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    when {
                        state.activeAction == "prediction-schema" -> Text("Loading saved model feature schema…")
                        schema == null -> Text(state.actionError ?: "The saved model feature schema is unavailable.", color = Palette.Error)
                        else -> {
                            Text("${schema.algorithm} · v${schema.version} · ${schema.problemType}", color = Palette.Muted)
                            schema.features.forEach { feature ->
                                OutlinedTextField(
                                    value = values[feature.name].orEmpty(),
                                    onValueChange = { raw -> values = values + (feature.name to raw); inputError = null },
                                    label = { Text(feature.name) },
                                    singleLine = true,
                                    modifier = Modifier.fillMaxWidth(),
                                )
                                Text(
                                    when {
                                        feature.type == "number" -> "Enter a finite number"
                                        feature.type == "boolean" -> "Enter true or false"
                                        feature.categories.isNotEmpty() -> "Known categories: ${feature.categories.joinToString()}. Unknown categories follow the saved model's encoder."
                                        else -> "Enter a text value"
                                    },
                                    style = MaterialTheme.typography.bodySmall,
                                    color = Palette.Muted,
                                )
                            }
                            inputError?.let { Notice(it, true) }
                            state.actionError?.let { Notice(it, true) }
                            state.predictionResult?.let { result ->
                                HorizontalDivider()
                                val firstPrediction = result.predictedLabel ?: result.predictions.firstOrNull()
                                Text("Prediction: ${firstPrediction?.toString()?.trim('"') ?: "Unavailable"}", fontWeight = FontWeight.SemiBold, color = Palette.Ink)
                                Text("${result.modelName} · ${result.algorithm} · v${result.version}", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
                                result.probabilityPairs?.firstOrNull()?.forEach { pair ->
                                    Text("${pair.classLabel.toString().trim('"')}: ${"%.1f".format(pair.probability * 100)}%", style = MaterialTheme.typography.bodySmall, color = Palette.Ink)
                                }
                                if (!result.probabilityPairs.isNullOrEmpty()) Text("Probabilities are model confidence estimates, not guarantees of correctness.", style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
                                result.warnings.forEach { warning -> warning["message"]?.asString()?.let { Notice(it) } }
                            }
                        }
                    }
                }
            },
            confirmButton = {
                TextButton(enabled = schema != null && state.activeAction == null, onClick = {
                    try {
                        val row = predictionInputRow(requireNotNull(schema), values)
                        inputError = null
                        vm.runPrediction(token, model.id, row)
                    } catch (error: IllegalArgumentException) { inputError = error.message }
                }) { Text(if (state.activeAction == "prediction") "Predicting…" else "Run prediction") }
            },
            dismissButton = { TextButton(onClick = { predictionModel = null; vm.closePrediction() }) { Text("Close") } },
        )
    }
}

private fun predictionInputRow(schema: ModelPredictionSchemaDto, values: Map<String, String>): Map<String, Any> {
    return schema.features.associate { feature ->
        val raw = values[feature.name]?.trim().orEmpty()
        require(!feature.required || raw.isNotEmpty()) { "${feature.name} is required." }
        val value: Any = when (feature.type) {
            "number" -> raw.toDoubleOrNull()?.takeIf { it.isFinite() }
                ?: throw IllegalArgumentException("${feature.name} must be a finite number.")
            "boolean" -> when (raw.lowercase()) {
                "true" -> true
                "false" -> false
                else -> throw IllegalArgumentException("${feature.name} must be true or false.")
            }
            else -> raw
        }
        feature.name to value
    }
}

@Composable private fun AlertsPage(state: com.autonomousml.engine.monitoring.MonitoringUiState, token: String, vm: MonitoringViewModel) {
    var confirmClear by remember { mutableStateOf(false) }
    Page("Notifications", "Operational updates from your shared workspace")
    Row {
        TextButton(onClick = { vm.refresh(token) }) { Text("Refresh") }
        TextButton(enabled = state.notifications.isNotEmpty(), onClick = { confirmClear = true }) { Text("Clear all") }
    }
    ErrorPanel(state.error, state.partialErrors, state.isLoading, state.isRefreshing) { vm.refresh(token) }
    LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp), contentPadding = PaddingValues(bottom = 18.dp)) {
        if (state.notifications.isEmpty() && !state.isLoading) item { EmptyCard("You're all caught up", "New job, drift, and model version notifications will appear here.") }
        items(state.notifications, key = { it.id }) { event ->
            InfoCard {
                Text(event.title, fontWeight = FontWeight.SemiBold, color = Palette.Ink)
                Text(event.description, color = Palette.Muted)
                Text("${event.severity.uppercase()} · ${event.createdAt}", style = MaterialTheme.typography.labelSmall, color = Palette.DeepGreen)
                Row {
                    if (!event.isRead) TextButton(onClick = { vm.markRead(token, event.id) }) { Text("Mark read") }
                    TextButton(onClick = { vm.clearNotification(token, event.id) }) { Text("Dismiss") }
                }
            }
        }
    }
    if (confirmClear) AlertDialog(
        onDismissRequest = { confirmClear = false },
        title = { Text("Clear notifications?") },
        text = { Text("This hides all ${state.notifications.size} notifications from this view.") },
        confirmButton = { TextButton(onClick = { confirmClear = false; vm.clearNotifications(token) }) { Text("Clear all") } },
        dismissButton = { TextButton(onClick = { confirmClear = false }) { Text("Cancel") } },
    )
}

@Composable private fun ProfilePage(user: UserDto, signOut: () -> Unit) {
    Page("Account", "One account across web and Android")
    InfoCard { Text(user.username, style = MaterialTheme.typography.titleLarge, color = Palette.Ink); Text(user.email, color = Palette.Muted); Text("Authenticated with the shared FastAPI account", color = Palette.DeepGreen) }
    TextButton(onClick = signOut) { Text("Sign out") }
}

@Composable private fun ErrorPanel(error: String?, partialErrors: List<String>, loading: Boolean, refreshing: Boolean, retry: () -> Unit) {
    if (loading) LinearProgressIndicator(Modifier.fillMaxWidth())
    if (error != null) {
        Notice(error, true)
        TextButton(onClick = retry) { Text("Retry") }
    } else {
        if (refreshing) Text("Syncing shared workspace…", color = Palette.Muted, style = MaterialTheme.typography.labelSmall)
        partialErrors.forEach { Text(it, color = Palette.Error, style = MaterialTheme.typography.labelSmall) }
    }
}

@Composable private fun Page(title: String, subtitle: String) {
    Text(title, style = MaterialTheme.typography.headlineSmall, color = Palette.Ink, fontWeight = FontWeight.SemiBold)
    Text(subtitle, style = MaterialTheme.typography.bodySmall, color = Palette.Muted)
    Spacer(Modifier.height(8.dp))
}

@Composable private fun StatCard(label: String, value: String, modifier: Modifier = Modifier) {
    Card(modifier, shape = RoundedCornerShape(12.dp), colors = CardDefaults.cardColors(containerColor = Palette.Surface), border = BorderStroke(1.dp, Palette.Border)) {
        Column(Modifier.padding(11.dp)) { Text(value, style = MaterialTheme.typography.titleLarge, color = Palette.DeepGreen, fontWeight = FontWeight.SemiBold); Text(label, style = MaterialTheme.typography.labelSmall, color = Palette.Muted) }
    }
}

@Composable private fun InfoCard(content: @Composable ColumnScope.() -> Unit) {
    Card(Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp), colors = CardDefaults.cardColors(containerColor = Palette.Surface), border = BorderStroke(1.dp, Palette.Border)) {
        Column(Modifier.padding(15.dp), verticalArrangement = Arrangement.spacedBy(6.dp), content = content)
    }
}

@Composable private fun EmptyCard(title: String, description: String) {
    InfoCard { Text(title, fontWeight = FontWeight.SemiBold, color = Palette.Ink); Text(description, color = Palette.Muted) }
}

@Composable private fun Notice(message: String, isError: Boolean = false) {
    Text(message, modifier = Modifier.fillMaxWidth().padding(vertical = 4.dp), color = if (isError) Palette.Error else Palette.DeepGreen, style = MaterialTheme.typography.bodySmall)
}

@Composable private fun ContentList(values: List<String>, empty: String) {
    if (values.isEmpty()) EmptyCard("Nothing to show yet", empty)
    else values.forEach { InfoCard { Text(it, color = Palette.Ink) } }
}

private fun com.google.gson.JsonElement.asString(): String = if (isJsonNull) "—" else if (isJsonPrimitive) asJsonPrimitive.asString else toString()
