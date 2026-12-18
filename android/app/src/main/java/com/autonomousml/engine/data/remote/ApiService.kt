package com.autonomousml.engine.data.remote

import com.google.gson.annotations.SerializedName
import retrofit2.HttpException
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import okhttp3.OkHttpClient
import okhttp3.Interceptor
import okhttp3.Response
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST
import org.json.JSONObject
import android.util.Log
import com.autonomousml.engine.BuildConfig
import java.io.IOException
import java.net.ConnectException
import java.net.UnknownHostException
import java.net.SocketTimeoutException
import java.net.SocketException
import java.io.EOFException

data class RegisterRequest(val username: String, val email: String, val password: String)
data class LoginRequest(val email: String, val password: String)

data class UserDto(
    val id: String,
    val username: String,
    val email: String,
    @SerializedName("created_at") val createdAt: String,
)

data class AuthResponse(
    @SerializedName("access_token") val accessToken: String,
    @SerializedName("token_type") val tokenType: String,
    val user: UserDto,
)

interface ApiService {
    @POST("auth/register")
    suspend fun register(@Body request: RegisterRequest): UserDto

    @POST("auth/login")
    suspend fun login(@Body request: LoginRequest): AuthResponse

    @GET("auth/me")
    suspend fun currentUser(@Header("Authorization") authorization: String): UserDto

}

class ApiException(message: String, val statusCode: Int? = null, cause: Throwable? = null) : Exception(message, cause)

interface AccountRepository {
    suspend fun register(username: String, email: String, password: String): UserDto
    suspend fun login(email: String, password: String): AuthResponse
    suspend fun currentUser(token: String): UserDto
}

class ApiRepository(private val service: ApiService = createApiService()) : AccountRepository {
    override suspend fun register(username: String, email: String, password: String): UserDto = callApi {
        service.register(RegisterRequest(username, email, password))
    }

    override suspend fun login(email: String, password: String): AuthResponse = callApi {
        service.login(LoginRequest(email, password))
    }

    override suspend fun currentUser(token: String): UserDto = callApi {
        service.currentUser("Bearer $token")
    }

}

internal suspend fun <T> callApi(block: suspend () -> T): T {
    try {
        return block()
    } catch (error: HttpException) {
        val response = error.response()
        val detail = runCatching { JSONObject(response?.errorBody()?.string().orEmpty()).optString("detail") }.getOrNull().orEmpty()
        val path = response?.raw()?.request()?.url()?.encodedPath().orEmpty()
        throw ApiException(httpFailureMessage(error.code(), path, detail), error.code(), error)
    } catch (error: IOException) {
        val baseUrl = BackendConnectionManager.currentBaseUrl()
        if (BuildConfig.DEBUG) runCatching { Log.e("BackendApi", "Request to $baseUrl failed: ${error.javaClass.simpleName}: ${error.message}") }
        throw ApiException(connectionFailureMessage(error, baseUrl), cause = error)
    }
}

internal fun httpFailureMessage(statusCode: Int, path: String, detail: String = ""): String = when (statusCode) {
    401 -> if (path.endsWith("/auth/login")) "Sign-in failed. Check your email and password."
        else "Your saved session is no longer valid. Sign in again."
    403 -> detail.ifBlank { "The backend denied access to this request." }
    in 500..599 -> detail.ifBlank { "The backend returned HTTP $statusCode. Check the server logs and retry." }
    else -> detail.ifBlank { "The backend rejected the request ($statusCode)." }
}

internal fun connectionFailureMessage(error: IOException, baseUrl: String): String {
    val causes = generateSequence<Throwable>(error) { it.cause }.toList()
    return when {
        error.message.orEmpty().contains("readiness verification is still in progress", ignoreCase = true) ->
            "Backend verification is still in progress. Sign-in was not sent; the app will retry connection verification automatically."
        error.message.orEmpty().contains("Invalid configured backend URL", ignoreCase = true) ->
            "The configured backend address is invalid. Correct it in Account → Developer connection settings."
        error.message.orEmpty().contains("database is not ready", ignoreCase = true) ->
            "The AutonomousML API is reachable, but its database is not ready yet. Retry after the backend reports ready."
        error.message.orEmpty().contains("CLEARTEXT", ignoreCase = true) ->
            "Android blocked cleartext HTTP. Use the debug build for local HTTP; production builds require HTTPS."
        causes.any { it is UnknownHostException } ->
            "The backend hostname could not be resolved for $baseUrl. Check API_BASE_URL and network connectivity."
        causes.any { it is SocketTimeoutException } ->
            "The backend request timed out at $baseUrl. Check that the backend is ready and the device connection is available. Run scripts/setup_android_debug.sh to verify host-side forwarding, then retry."
        causes.any { it is ConnectException } ->
            "The backend refused the connection at $baseUrl. FastAPI or the device-to-host connection may be unavailable. Run scripts/setup_android_debug.sh to verify both, then retry."
        else -> "Could not reach the backend at $baseUrl. Check the configured URL and network, then retry."
    }
}

internal fun shouldRetryRead(method: String, retryCount: Int, responseCode: Int? = null): Boolean =
    method in setOf("GET", "HEAD") && retryCount < 2 &&
        (responseCode == null || responseCode in setOf(502, 503, 504))

internal fun readRetryDelayMillis(retryCount: Int): Long = 250L shl retryCount.coerceIn(0, 2)

internal fun isTransientReadFailure(error: IOException): Boolean =
    error.message.orEmpty() != "Canceled" && generateSequence<Throwable>(error) { it.cause }
        .any { it is SocketException || it is SocketTimeoutException || it is UnknownHostException || it is EOFException }

private class ReadRequestRetryInterceptor : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val request = chain.request()
        var retryCount = 0
        while (true) {
            try {
                val response = chain.proceed(request)
                if (!shouldRetryRead(request.method(), retryCount, response.code())) return response
                response.close()
            } catch (error: IOException) {
                if (!shouldRetryRead(request.method(), retryCount) || !isTransientReadFailure(error)) throw error
                if (error is java.io.InterruptedIOException && Thread.currentThread().isInterrupted) throw error
            }
            try {
                Thread.sleep(readRetryDelayMillis(retryCount))
            } catch (interrupted: InterruptedException) {
                Thread.currentThread().interrupt()
                throw IOException("Read request retry was interrupted", interrupted)
            }
            retryCount += 1
        }
    }
}

internal object BackendHttpClient {
    val client: OkHttpClient by lazy {
        OkHttpClient.Builder()
        .retryOnConnectionFailure(false)
        .addInterceptor(DynamicBackendEndpointInterceptor())
        .addInterceptor(ReadRequestRetryInterceptor())
        .addInterceptor { chain ->
        val request = chain.request()
        val startedAt = System.nanoTime()
        if (BuildConfig.DEBUG) runCatching { Log.d("BackendApi", "Request ${request.method()} ${request.url().encodedPath()}") }
        try {
            val response = chain.proceed(request)
            if (BuildConfig.DEBUG) {
                val elapsedMs = (System.nanoTime() - startedAt) / 1_000_000
                runCatching { Log.d("BackendApi", "Response ${response.code()} ${request.url().encodedPath()} (${elapsedMs}ms)") }
            }
            response
        } catch (error: IOException) {
            if (BuildConfig.DEBUG) runCatching {
                Log.e("BackendApi", "Request failed ${request.method()} ${request.url().encodedPath()}: ${error.javaClass.simpleName}")
            }
            throw error
        }
        }.build()
    }
}

internal fun createRetrofit(): Retrofit {
    val baseUrl = BackendUrl.resolve(BuildConfig.API_BASE_URL)
    if (BuildConfig.DEBUG) runCatching { Log.d("BackendApi", "Retrofit initialized; selected backend URL: ${BackendConnectionManager.currentBaseUrl()}") }
    return Retrofit.Builder()
        .baseUrl(baseUrl)
        .client(BackendHttpClient.client)
        .addConverterFactory(GsonConverterFactory.create())
        .build()
}

private fun createApiService(): ApiService = createRetrofit().create(ApiService::class.java)
