package com.autonomousml.engine.data.remote

import java.net.URI

/** Single validated source for the API URL shared by account and monitoring services. */
internal object BackendUrl {
    const val DEBUG_USB_ENDPOINT = "http://127.0.0.1:8000/"

    fun resolve(configuredUrl: String): String {
        val value = configuredUrl.trim()
        val uri = try {
            URI(value)
        } catch (error: Exception) {
            throw IllegalArgumentException("Invalid API_BASE_URL. Use a complete URL such as http://127.0.0.1:8000/.", error)
        }
        val scheme = uri.scheme?.lowercase()
        require(uri.isAbsolute && !uri.host.isNullOrBlank() && (scheme == "http" || scheme == "https")) {
            "Invalid API_BASE_URL. Use a complete http:// or https:// URL with a hostname and trailing slash."
        }
        require(uri.rawUserInfo == null && uri.rawQuery == null && uri.rawFragment == null) {
            "Invalid API_BASE_URL. Credentials, query strings, and fragments are not supported."
        }
        return if (uri.rawPath.orEmpty().endsWith('/')) value else "$value/"
    }
}
