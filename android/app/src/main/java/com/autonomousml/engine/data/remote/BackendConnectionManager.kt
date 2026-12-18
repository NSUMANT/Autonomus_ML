package com.autonomousml.engine.data.remote

import android.content.Context
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.util.Log
import com.autonomousml.engine.BuildConfig
import com.google.gson.Gson
import com.google.gson.annotations.SerializedName
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.currentCoroutineContext
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.isActive
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import okhttp3.Request
import org.json.JSONObject
import java.io.IOException
import java.time.Instant

internal const val EXPECTED_BACKEND_SERVICE = "autonomousml-api"
internal const val EXPECTED_READINESS_API_VERSION = "1"

enum class BackendConnectionMode { Automatic, Usb, Lan, Hosted }
enum class BackendConnectionStatus { Checking, Connected, Disconnected }
enum class BackendVerificationIssue { BackendUnavailable, BackendNotReady, IdentityMismatch, IncompatibleVersion, InvalidResponse }

data class BackendConnectionState(
    val mode: BackendConnectionMode,
    val backendUrl: String,
    val status: BackendConnectionStatus = BackendConnectionStatus.Checking,
    val lastSuccessfulConnection: String? = null,
    val message: String? = null,
    val issue: BackendVerificationIssue? = null,
)

data class BackendCheckResult(
    val connected: Boolean,
    val message: String? = null,
    val issue: BackendVerificationIssue? = null,
)

data class BackendReadinessResponse(
    val status: String? = null,
    val service: String? = null,
    @SerializedName("api_version") val apiVersion: String? = null,
    val dependencies: BackendReadinessDependencies? = null,
)

data class BackendReadinessDependencies(val database: String? = null)

internal data class ReadinessValidation(
    val ready: Boolean,
    val issue: BackendVerificationIssue? = null,
    val message: String? = null,
)

internal fun validateReadinessResponse(body: String): ReadinessValidation {
    val response = runCatching { Gson().fromJson(body, BackendReadinessResponse::class.java) }.getOrNull()
        ?: return ReadinessValidation(false, BackendVerificationIssue.InvalidResponse, "Backend verification response is invalid.")
    if (response.service.isNullOrBlank() || response.status.isNullOrBlank() || response.dependencies == null) {
        return ReadinessValidation(false, BackendVerificationIssue.InvalidResponse, "Backend verification response is missing required fields.")
    }
    if (response.service != EXPECTED_BACKEND_SERVICE) {
        return ReadinessValidation(false, BackendVerificationIssue.IdentityMismatch, "The selected server is not a verified AutonomousML backend.")
    }
    // Legacy API payloads omitted api_version but already had the full identity/readiness schema.
    // Accept that exact compatible contract; reject an explicit unknown version.
    if (response.apiVersion != null && response.apiVersion != EXPECTED_READINESS_API_VERSION) {
        return ReadinessValidation(false, BackendVerificationIssue.IncompatibleVersion, "The Android app and backend API versions are incompatible.")
    }
    if (response.status != "ready" || response.dependencies.database != "available") {
        return ReadinessValidation(false, BackendVerificationIssue.BackendNotReady, "The backend is temporarily unavailable. It may still be starting or its database is unavailable.")
    }
    return ReadinessValidation(true)
}

/** Owns the single selected endpoint used by every Retrofit service and health check. */
object BackendConnectionManager {
    private const val PREFS = "backend_connection_settings"
    private const val KEY_MODE = "mode"
    private const val KEY_LAN_URL = "lan_url"
    private const val KEY_LAST_SUCCESS_URL = "last_success_url"
    private const val KEY_LAST_SUCCESS_AT = "last_success_at"
    private const val USB_URL = "http://127.0.0.1:8000/"
    private const val TAG = "BackendConnection"

    private val stateFlow = MutableStateFlow(defaultState())
    val state: StateFlow<BackendConnectionState> = stateFlow.asStateFlow()

    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.IO)
    private val checkMutex = Mutex()
    @Volatile private var foregroundRecoveryJob: Job? = null
    @Volatile private var selectedUrl: String = BuildConfig.API_BASE_URL
    @Volatile private var verifiedUrl: String? = null
    @Volatile private var verifiedGeneration = -1L
    @Volatile private var configGeneration = 0L
    @Volatile private var initialized = false
    private var networkCallbackRegistered = false
    private var appContext: Context? = null

    private fun defaultState(): BackendConnectionState = BackendConnectionState(
        mode = if (BuildConfig.DEBUG) BackendConnectionMode.Usb else BackendConnectionMode.Hosted,
        backendUrl = BuildConfig.API_BASE_URL,
    )

    @Synchronized
    fun initialize(context: Context) {
        if (initialized) return
        val appContext = context.applicationContext
        this.appContext = appContext
        if (BuildConfig.DEBUG) {
            val prefs = appContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE)
            val savedUrl = prefs.getString(KEY_LAN_URL, null)
            val savedMode = prefs.getString(KEY_MODE, null)
            val compileUrl = runCatching { BackendUrl.resolve(BuildConfig.API_BASE_URL) }.getOrDefault(BuildConfig.API_BASE_URL)
            val inferredMode = if (isLoopback(compileUrl)) BackendConnectionMode.Usb else BackendConnectionMode.Lan
            val mode = when (savedMode) {
                "automatic" -> BackendConnectionMode.Automatic
                "usb" -> BackendConnectionMode.Usb
                "lan" -> BackendConnectionMode.Lan
                else -> inferredMode
            }
            selectedUrl = when (mode) {
                BackendConnectionMode.Automatic -> USB_URL
                BackendConnectionMode.Usb -> if (savedMode == null && inferredMode == BackendConnectionMode.Lan) compileUrl else USB_URL
                BackendConnectionMode.Lan -> savedUrl ?: compileUrl
                BackendConnectionMode.Hosted -> compileUrl
            }
            val lastSuccess = if (prefs.getString(KEY_LAST_SUCCESS_URL, null) == selectedUrl) prefs.getString(KEY_LAST_SUCCESS_AT, null) else null
            stateFlow.value = BackendConnectionState(mode, selectedUrl, lastSuccessfulConnection = lastSuccess)
        } else {
            selectedUrl = BuildConfig.API_BASE_URL
            stateFlow.value = BackendConnectionState(BackendConnectionMode.Hosted, selectedUrl)
        }
        initialized = true
        if (!networkCallbackRegistered) {
            runCatching {
                val connectivity = appContext.getSystemService(ConnectivityManager::class.java)
                connectivity.registerDefaultNetworkCallback(object : ConnectivityManager.NetworkCallback() {
                    override fun onAvailable(network: Network) {
                        scope.launch { checkConnection() }
                    }

                    override fun onLost(network: Network) {
                        if (connectivity.activeNetwork == null) {
                            markDisconnected("The device has no active network. Reconnect Wi-Fi or USB forwarding, then retry.")
                        }
                    }

                    override fun onCapabilitiesChanged(network: Network, capabilities: NetworkCapabilities) {
                        if (capabilities.hasCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)) {
                            scope.launch { checkConnection() }
                        }
                    }
                })
                networkCallbackRegistered = true
            }.onFailure { error ->
                if (BuildConfig.DEBUG) Log.w(TAG, "Could not register network callback: ${error.javaClass.simpleName}")
            }
        }
    }

    fun currentBaseUrl(): String = selectedUrl

    /** Returns a single endpoint snapshot only when this exact endpoint and configuration generation passed readiness. */
    @Synchronized
    fun verifiedBaseUrl(): String? = selectedUrl.takeIf { verifiedUrl == selectedUrl && verifiedGeneration == configGeneration }

    suspend fun ensureVerified(): BackendCheckResult = checkMutex.withLock {
        if (verifiedBaseUrl() != null) BackendCheckResult(true) else verifySelectedEndpoint()
    }

    /** Retries readiness while the app is foregrounded; required because ADB reverse changes do not emit Android network events. */
    @Synchronized
    fun startForegroundRecovery() {
        if (foregroundRecoveryJob?.isActive == true) return
        foregroundRecoveryJob = scope.launch {
            var retryDelayMs = 1_000L
            while (currentCoroutineContext().isActive) {
                if (endpointIsVerified()) {
                    delay(30_000L)
                    if (!checkConnection().connected) retryDelayMs = 1_000L
                } else {
                    if (checkConnection().connected) {
                        retryDelayMs = 1_000L
                    } else {
                        delay(retryDelayMs)
                        retryDelayMs = (retryDelayMs * 2).coerceAtMost(30_000L)
                    }
                }
            }
        }
    }

    @Synchronized
    fun stopForegroundRecovery() {
        foregroundRecoveryJob?.cancel()
        foregroundRecoveryJob = null
    }

    fun endpointIsVerified(): Boolean = verifiedBaseUrl() != null

    fun selectUsb() {
        require(BuildConfig.DEBUG) { "Connection mode can only be changed in a debug build." }
        changeEndpoint(BackendConnectionMode.Usb, USB_URL)
        scope.launch { checkConnection() }
    }

    fun selectAutomatic() {
        require(BuildConfig.DEBUG) { "Connection mode can only be changed in a debug build." }
        changeEndpoint(BackendConnectionMode.Automatic, USB_URL)
        scope.launch { checkConnection() }
    }

    fun selectLan(url: String): String? {
        require(BuildConfig.DEBUG) { "Connection mode can only be changed in a debug build." }
        val validated = try {
            BackendUrl.resolve(url).also { value ->
                val parsed = java.net.URI(value)
                require(parsed.rawPath.isNullOrEmpty() || parsed.rawPath == "/") { "Enter the backend origin with port 8000 and a trailing slash; API paths are added automatically." }
            }
        } catch (error: IllegalArgumentException) {
            stateFlow.update { it.copy(status = BackendConnectionStatus.Disconnected, message = error.message ?: "Invalid backend URL.") }
            return error.message ?: "Invalid backend URL."
        }
        changeEndpoint(BackendConnectionMode.Lan, validated)
        scope.launch { checkConnection() }
        return null
    }

    @Synchronized
    private fun changeEndpoint(mode: BackendConnectionMode, url: String) {
        selectedUrl = url
        verifiedUrl = null
        configGeneration += 1
        verifiedGeneration = -1L
        stateFlow.value = BackendConnectionState(mode, url, BackendConnectionStatus.Checking)
        if (BuildConfig.DEBUG) Log.d(TAG, "Selected ${mode.name} backend URL: $url")
        if (BuildConfig.DEBUG) {
            appContext?.getSharedPreferences(PREFS, Context.MODE_PRIVATE)?.edit()
                ?.putString(KEY_MODE, when (mode) {
                    BackendConnectionMode.Automatic -> "automatic"
                    BackendConnectionMode.Usb -> "usb"
                    BackendConnectionMode.Lan -> "lan"
                    BackendConnectionMode.Hosted -> "hosted"
                })
                ?.apply {
                    if (mode == BackendConnectionMode.Lan) putString(KEY_LAN_URL, url)
                }?.apply()
        }
    }

    /** The health endpoint is read-only, identity checked, and retried at most twice. */
    suspend fun checkConnection(): BackendCheckResult = checkMutex.withLock { verifySelectedEndpoint() }

    private suspend fun verifySelectedEndpoint(): BackendCheckResult =
        withContext(Dispatchers.IO) {
            val endpoint = selectedUrl
            val generation = configGeneration
            val wasVerified = verifiedUrl == endpoint && verifiedGeneration == generation
            if (!wasVerified) {
                stateFlow.update { it.copy(status = BackendConnectionStatus.Checking, message = null, issue = null) }
            }
            var lastMessage = "The backend did not pass its readiness check."
            var lastIssue = BackendVerificationIssue.BackendUnavailable
            for (attempt in 0..2) {
                try {
                    val url = "${BackendUrl.resolve(endpoint).trimEnd('/')}/health/ready"
                    val request = Request.Builder().url(url).get().build()
                    BackendHttpClient.client.newCall(request).execute().use { response ->
                        val body = response.body()?.string().orEmpty()
                        if (!response.isSuccessful) {
                            val code = runCatching { JSONObject(body).optJSONObject("detail")?.optString("code") }.getOrNull()
                            if (response.code() == 503 || code == "database_unavailable") {
                                throw ReadinessFailure(BackendVerificationIssue.BackendNotReady, "The backend is temporarily unavailable. Its database may be unavailable or the service may still be starting.")
                            }
                            if (response.code() == 401 || response.code() == 403) {
                                throw ReadinessFailure(BackendVerificationIssue.InvalidResponse, "The backend readiness endpoint unexpectedly requires authentication.")
                            }
                            throw ReadinessFailure(BackendVerificationIssue.InvalidResponse, "Backend verification returned HTTP ${response.code()}.")
                        }
                        val validation = validateReadinessResponse(body)
                        if (!validation.ready) {
                            throw ReadinessFailure(validation.issue ?: BackendVerificationIssue.InvalidResponse, validation.message ?: "Backend verification response is invalid.")
                        }
                    }
                    val accepted = synchronized(this) {
                        if (generation == configGeneration && endpoint == selectedUrl) {
                            verifiedGeneration = generation
                            verifiedUrl = endpoint
                            true
                        } else false
                    }
                    if (accepted) {
                        val connectedAt = Instant.now().toString()
                        stateFlow.update { it.copy(status = BackendConnectionStatus.Connected, lastSuccessfulConnection = connectedAt, message = null, issue = null) }
                        if (BuildConfig.DEBUG) {
                            appContext?.getSharedPreferences(PREFS, Context.MODE_PRIVATE)?.edit()
                                ?.putString(KEY_LAST_SUCCESS_URL, endpoint)?.putString(KEY_LAST_SUCCESS_AT, connectedAt)?.apply()
                            Log.d(TAG, "AutonomousML backend ready at $endpoint")
                        }
                        return@withContext BackendCheckResult(true)
                    }
                    return@withContext BackendCheckResult(false, "The selected backend changed during verification. Retry the connection check.")
                } catch (error: ReadinessFailure) {
                    lastIssue = error.issue
                    lastMessage = error.message ?: "Backend verification failed."
                    if (BuildConfig.DEBUG) Log.w(TAG, "Readiness response rejected: ${error.issue}: $lastMessage")
                    break
                } catch (error: CancellationException) {
                    throw error
                } catch (error: Exception) {
                    lastMessage = when (error) {
                        is IllegalArgumentException -> error.message ?: "The configured backend URL is invalid."
                        is IOException -> connectionFailureMessage(error, endpoint)
                        else -> error.message ?: "Backend readiness check failed."
                    }
                    if (BuildConfig.DEBUG) Log.w(TAG, "Health check at $endpoint failed: ${error.javaClass.simpleName}")
                    if (attempt < 2) delay(300L shl attempt)
                }
            }
            if (generation == configGeneration && endpoint == selectedUrl) markDisconnected(lastMessage, lastIssue)
            if (generation == configGeneration && endpoint == USB_URL && stateFlow.value.mode == BackendConnectionMode.Automatic) {
                val trustedLan = appContext?.getSharedPreferences(PREFS, Context.MODE_PRIVATE)?.getString(KEY_LAN_URL, null)
                if (!trustedLan.isNullOrBlank() && runCatching { BackendUrl.resolve(trustedLan) }.isSuccess) {
                    changeEndpoint(BackendConnectionMode.Automatic, trustedLan)
                    return@withContext verifySelectedEndpoint()
                }
            }
            BackendCheckResult(false, lastMessage, lastIssue)
        }

    private class ReadinessFailure(val issue: BackendVerificationIssue, override val message: String) : IOException(message)

    internal fun markReachable() {
        if (verifiedBaseUrl() != null) {
            stateFlow.update { it.copy(status = BackendConnectionStatus.Connected, message = null, issue = null) }
        }
    }

    @Synchronized
    internal fun markDisconnected(message: String, issue: BackendVerificationIssue = BackendVerificationIssue.BackendUnavailable) {
        verifiedUrl = null
        verifiedGeneration = -1L
        stateFlow.update { it.copy(status = BackendConnectionStatus.Disconnected, message = message, issue = issue) }
    }

    @Synchronized
    internal fun markDisconnected(endpoint: String, message: String) {
        if (endpoint == selectedUrl) markDisconnected(message)
    }

    private fun isLoopback(url: String): Boolean {
        val host = runCatching { java.net.URI(url).host?.lowercase() }.getOrNull()
        return host == "127.0.0.1" || host == "localhost" || host == "::1"
    }
}

internal class DynamicBackendEndpointInterceptor : okhttp3.Interceptor {
    override fun intercept(chain: okhttp3.Interceptor.Chain): okhttp3.Response {
        val original = chain.request()
        val isHealthCheck = original.url().encodedPath().endsWith("/health/ready")
        val targetText = if (isHealthCheck) BackendConnectionManager.currentBaseUrl() else BackendConnectionManager.verifiedBaseUrl()
            ?: throw IOException("Backend readiness verification is still in progress; credentials were not sent.")
        val resolved = try {
            rebaseBackendRequestUrl(original.url(), targetText)
        } catch (error: IllegalArgumentException) {
            throw IOException("Invalid configured backend URL: $targetText", error)
        }
        return try {
            chain.proceed(original.newBuilder().url(resolved).build()).also {
                if (it.isSuccessful || it.code() == 401 || it.code() == 403) BackendConnectionManager.markReachable()
            }
        } catch (error: IOException) {
            BackendConnectionManager.markDisconnected(targetText, connectionFailureMessage(error, targetText))
            throw error
        }
    }
}

internal fun rebaseBackendRequestUrl(requestUrl: okhttp3.HttpUrl, configuredBaseUrl: String): okhttp3.HttpUrl {
    val target = java.net.URI(BackendUrl.resolve(configuredBaseUrl))
    val port = target.port.takeIf { it > 0 } ?: if (target.scheme.equals("https", true)) 443 else 80
    return requestUrl.newBuilder()
        .scheme(target.scheme)
        .host(target.host)
        .port(port)
        .build()
}
