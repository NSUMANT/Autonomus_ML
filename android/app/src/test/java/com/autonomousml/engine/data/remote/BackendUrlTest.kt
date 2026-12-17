package com.autonomousml.engine.data.remote

import java.io.IOException
import java.net.ConnectException
import java.net.UnknownHostException
import java.net.SocketTimeoutException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class BackendUrlTest {
    @Test fun addsRetrofitTrailingSlash() {
        assertEquals("http://127.0.0.1:8000/", BackendUrl.resolve("http://127.0.0.1:8000"))
        assertEquals("https://api.example.com/v1/", BackendUrl.resolve("https://api.example.com/v1/"))
    }

    @Test fun rejectsInvalidOrCredentialBearingUrls() {
        assertThrows(IllegalArgumentException::class.java) { BackendUrl.resolve("not-a-url") }
        assertThrows(IllegalArgumentException::class.java) { BackendUrl.resolve("ftp://api.example.com") }
        assertThrows(IllegalArgumentException::class.java) { BackendUrl.resolve("https://user:secret@api.example.com") }
        assertThrows(IllegalArgumentException::class.java) { BackendUrl.resolve("https://api.example.com?token=x") }
    }

    @Test fun explainsCommonConnectionFailures() {
        assertTrue(connectionFailureMessage(UnknownHostException("host"), "http://invalid.host:8000/").contains("hostname could not be resolved"))
        assertTrue(connectionFailureMessage(ConnectException("refused"), "http://127.0.0.1:8000/").contains("refused the connection"))
        assertTrue(connectionFailureMessage(SocketTimeoutException("timeout"), "http://127.0.0.1:8000/").contains("timed out"))
        assertTrue(connectionFailureMessage(IOException("CLEARTEXT communication blocked"), "http://device:8000/").contains("blocked cleartext HTTP"))
        assertTrue(connectionFailureMessage(SocketTimeoutException("timeout"), "http://127.0.0.1:8000/").contains("scripts/setup_android_debug.sh"))
    }

    @Test fun distinguishesSignInSessionAndServerHttpErrors() {
        assertTrue(httpFailureMessage(401, "/auth/login").contains("Check your email and password"))
        assertTrue(httpFailureMessage(401, "/auth/me").contains("saved session"))
        assertEquals("database unavailable", httpFailureMessage(500, "/models", "database unavailable"))
    }

    @Test fun retriesOnlyBoundedTransientReadRequests() {
        assertTrue(shouldRetryRead("GET", retryCount = 0))
        assertTrue(shouldRetryRead("HEAD", retryCount = 1, responseCode = 503))
        assertTrue(shouldRetryRead("GET", retryCount = 1, responseCode = 504))
        assertTrue(!shouldRetryRead("GET", retryCount = 2))
        assertTrue(!shouldRetryRead("POST", retryCount = 0))
        assertTrue(!shouldRetryRead("GET", retryCount = 0, responseCode = 401))
        assertTrue(!shouldRetryRead("GET", retryCount = 0, responseCode = 500))
        assertEquals(250L, readRetryDelayMillis(0))
        assertEquals(500L, readRetryDelayMillis(1))
        assertTrue(isTransientReadFailure(ConnectException("refused")))
        assertTrue(isTransientReadFailure(SocketTimeoutException("timeout")))
        assertTrue(!isTransientReadFailure(IOException("CLEARTEXT communication not permitted")))
        assertTrue(!isTransientReadFailure(IOException("Canceled")))
    }
}
