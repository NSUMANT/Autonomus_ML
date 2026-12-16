package com.autonomousml.engine.data.remote

import com.google.gson.annotations.SerializedName
import retrofit2.HttpException
import retrofit2.Retrofit
import retrofit2.converter.gson.GsonConverterFactory
import retrofit2.http.Body
import retrofit2.http.GET
import retrofit2.http.Header
import retrofit2.http.POST
import org.json.JSONObject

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

data class DatasetColumnDto(val name: String, @SerializedName("data_type") val dataType: String)

data class DatasetDto(
    val id: String,
    val name: String,
    @SerializedName("original_filename") val originalFilename: String,
    @SerializedName("file_size") val fileSize: Long,
    @SerializedName("row_count") val rowCount: Long,
    @SerializedName("column_count") val columnCount: Int,
    val columns: List<DatasetColumnDto>,
    @SerializedName("created_at") val createdAt: String,
)

data class DatasetListDto(val items: List<DatasetDto>, val count: Int)

interface ApiService {
    @POST("auth/register")
    suspend fun register(@Body request: RegisterRequest): UserDto

    @POST("auth/login")
    suspend fun login(@Body request: LoginRequest): AuthResponse

    @GET("auth/me")
    suspend fun currentUser(@Header("Authorization") authorization: String): UserDto

    @GET("datasets")
    suspend fun datasets(@Header("Authorization") authorization: String): DatasetListDto
}

class ApiException(message: String, val statusCode: Int? = null, cause: Throwable? = null) : Exception(message, cause)

interface AccountRepository {
    suspend fun register(username: String, email: String, password: String): UserDto
    suspend fun login(email: String, password: String): AuthResponse
    suspend fun currentUser(token: String): UserDto
    suspend fun datasets(token: String): DatasetListDto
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

    override suspend fun datasets(token: String): DatasetListDto = callApi {
        service.datasets("Bearer $token")
    }
}

internal suspend fun <T> callApi(block: suspend () -> T): T {
    try {
        return block()
    } catch (error: HttpException) {
        val detail = runCatching { JSONObject(error.response()?.errorBody()?.string().orEmpty()).optString("detail") }
            .getOrNull()
            .orEmpty()
        throw ApiException(detail.ifBlank { "Server request failed (${error.code()})." }, error.code(), error)
    } catch (error: java.io.IOException) {
        throw ApiException("Cannot reach the Autonomous ML API. Check the server and configured API URL.", cause = error)
    }
}

internal fun createRetrofit(): Retrofit {
    val baseUrl = com.autonomousml.engine.BuildConfig.API_BASE_URL.let { if (it.endsWith('/')) it else "$it/" }
    return Retrofit.Builder()
        .baseUrl(baseUrl)
        .addConverterFactory(GsonConverterFactory.create())
        .build()
}

private fun createApiService(): ApiService = createRetrofit().create(ApiService::class.java)
