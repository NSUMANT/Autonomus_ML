package com.autonomousml.engine.auth

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class WorkspaceDisplayFormattingTest {
    @Test
    fun malformedOrMissingTimestampUsesSafeFallback() {
        assertEquals("TIME UNAVAILABLE", formatLocalTimestamp(null))
        assertEquals("TIME UNAVAILABLE", formatLocalTimestamp("not-a-timestamp"))
    }

    @Test
    fun utcTimestampIsFormattedForPeopleRatherThanShownAsRawIso() {
        val formatted = formatLocalTimestamp("2026-12-17T19:05:10.441484Z")

        assertTrue(formatted.contains("·"))
        assertFalse(formatted.contains("T19:05:10"))
        assertFalse(formatted.endsWith("Z"))
    }

    @Test
    fun notificationDescriptionsHideInternalJobUuids() {
        val description = readableNotificationDescription(
            "Training run 550e8400-e29b-41d4-a716-446655440000 completed",
        )

        assertEquals("Training run this run completed", description)
    }
}
