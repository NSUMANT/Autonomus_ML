package com.autonomousml.engine.auth

import com.autonomousml.engine.data.remote.MonitoringJobDto
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class WorkspaceDisplayFormattingTest {
    @Test
    fun homeRunFiltersMatchTheExistingTrainingStatusGroups() {
        val jobs = listOf(
            MonitoringJobDto("queued", datasetId = "data", problemType = "classification", status = "queued", createdAt = "now"),
            MonitoringJobDto("running", datasetId = "data", problemType = "classification", status = "running", createdAt = "now"),
            MonitoringJobDto("completed", datasetId = "data", problemType = "classification", status = "completed", createdAt = "now"),
            MonitoringJobDto("partial", datasetId = "data", problemType = "classification", status = "partially_completed", createdAt = "now"),
            MonitoringJobDto("failed", datasetId = "data", problemType = "classification", status = "failed", createdAt = "now"),
            MonitoringJobDto("cancelled", datasetId = "data", problemType = "classification", status = "cancelled", createdAt = "now"),
        )

        assertEquals(listOf("queued", "running"), filterRuns(jobs, RunFilter.Active).map { it.id })
        assertEquals(listOf("completed", "partial"), filterRuns(jobs, RunFilter.Completed).map { it.id })
        assertEquals(listOf("failed"), filterRuns(jobs, RunFilter.Failed).map { it.id })
        assertEquals(jobs, filterRuns(jobs, RunFilter.All))
    }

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
