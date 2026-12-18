package com.autonomousml.engine.data.remote

import androidx.test.platform.app.InstrumentationRegistry
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Test

class LegacyConnectionPreferenceMigrationTest {
    @Test
    fun oldLanPreferencesAreRemovedAndDebugSessionStorageIsUntouched() {
        val context = InstrumentationRegistry.getInstrumentation().targetContext
        val connectionPreferences = context.getSharedPreferences("backend_connection_settings", 0)
        val sessionPreferences = context.getSharedPreferences("secure_session", 0)
        val priorSessionToken = sessionPreferences.getString("token", null)
        connectionPreferences.edit()
            .putString("mode", "lan")
            .putString("lan_url", "http://192.168.1.44:8000/")
            .commit()

        BackendConnectionManager.initialize(context)

        assertFalse(connectionPreferences.contains("mode"))
        assertFalse(connectionPreferences.contains("lan_url"))
        assertEquals(BackendUrl.DEBUG_USB_ENDPOINT, BackendConnectionManager.state.value.backendUrl)
        assertEquals(BackendConnectionMode.Usb, BackendConnectionManager.state.value.mode)
        assertEquals(priorSessionToken, sessionPreferences.getString("token", null))
    }
}
