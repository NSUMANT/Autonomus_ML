package com.autonomousml.engine.ui

import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.material3.Text
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.getValue
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.test.assertIsDisplayed
import androidx.compose.ui.test.assertIsEnabled
import androidx.compose.ui.test.assertIsNotEnabled
import androidx.compose.ui.test.assertIsSelected
import androidx.compose.ui.test.onNodeWithContentDescription
import androidx.compose.ui.test.onNodeWithTag
import androidx.compose.ui.test.onNodeWithText
import androidx.compose.ui.test.performClick
import androidx.compose.ui.test.junit4.createComposeRule
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import androidx.compose.ui.platform.testTag
import com.autonomousml.engine.ui.components.EditorialNavigationItem
import com.autonomousml.engine.ui.components.EditorialScreenHeader
import com.autonomousml.engine.ui.components.MinimalBottomNavigation
import com.autonomousml.engine.ui.components.TrainingHistoryControls
import com.autonomousml.engine.ui.theme.AutonomousMlTheme
import org.junit.Assert.assertTrue
import org.junit.Rule
import org.junit.Test

class EditorialLayoutTest {
    @get:Rule val compose = createComposeRule()

    @Test
    fun multilineHeaderAndFirstListEntryAreMeasuredSequentially() {
        compose.setContent {
            AutonomousMlTheme {
                LazyColumn(Modifier.fillMaxSize().width(320.dp).padding(16.dp)) {
                    item {
                        EditorialScreenHeader("Stay in\nthe loop.", "2 UNREAD · TRAINING UPDATES")
                    }
                    item { Text("Search models", modifier = Modifier.testTag("search-field")) }
                    item { Text("First model entry", modifier = Modifier.testTag("first-entry")) }
                }
            }
        }

        compose.onNodeWithText("Stay in\nthe loop.").assertIsDisplayed()
        compose.onNodeWithTag("search-field").assertIsDisplayed()
        compose.onNodeWithTag("first-entry").assertIsDisplayed()
        val titleBottom = compose.onNodeWithText("Stay in\nthe loop.").fetchSemanticsNode().boundsInRoot.bottom
        val searchTop = compose.onNodeWithTag("search-field").fetchSemanticsNode().boundsInRoot.top
        val searchBottom = compose.onNodeWithTag("search-field").fetchSemanticsNode().boundsInRoot.bottom
        val firstEntryTop = compose.onNodeWithTag("first-entry").fetchSemanticsNode().boundsInRoot.top
        assertTrue("screen subtitle and spacing must follow the full multiline title", searchTop > titleBottom)
        assertTrue("the first result must not overlap search (first=$firstEntryTop, searchBottom=$searchBottom)", firstEntryTop >= searchBottom)
    }

    @Test
    fun enlargedFontScaleDoesNotPutContentOverMultilineTitle() {
        compose.setContent {
            val density = LocalDensity.current
            CompositionLocalProvider(LocalDensity provides Density(density.density, 1.45f)) {
                AutonomousMlTheme {
                    Column(Modifier.fillMaxSize().padding(16.dp)) {
                        EditorialScreenHeader("Training\ncomplete.", "TRAINING AND RETRAINING · SHARED WORKSPACE")
                        Text("Completed candidate", modifier = Modifier.testTag("candidate"))
                    }
                }
            }
        }
        compose.onNodeWithText("Training\ncomplete.").assertIsDisplayed()
        val headingBottom = compose.onNodeWithText("Training\ncomplete.").fetchSemanticsNode().boundsInRoot.bottom
        val candidateTop = compose.onNodeWithTag("candidate").fetchSemanticsNode().boundsInRoot.top
        assertTrue("candidate starts after the scaled heading and subtitle", candidateTop > headingBottom)
    }

    @Test
    fun bottomNavigationDestinationsHaveAccessibleTouchTargetsAndSelection() {
        compose.setContent {
            AutonomousMlTheme {
                var selected by remember { mutableStateOf("MODELS") }
                MinimalBottomNavigation(
                    items = listOf(
                        EditorialNavigationItem("MODELS", "MODELS", "▣"),
                        EditorialNavigationItem("PREDICTION", "PREDICT", "◎"),
                        EditorialNavigationItem("TRAINING", "TRAINING", "◷"),
                        EditorialNavigationItem("ALERTS", "ALERTS", "○"),
                    ),
                    selectedKey = selected,
                    onSelect = { selected = it },
                )
            }
        }
        val modelsTab = compose.onNodeWithContentDescription("models tab")
        modelsTab.assertIsDisplayed().assertIsSelected()
        val minimumTouchHeight = with(compose.density) { 48.dp.toPx() }
        assertTrue("tab hit area must be at least 48dp", modelsTab.fetchSemanticsNode().boundsInRoot.height >= minimumTouchHeight)
        compose.onNodeWithContentDescription("alerts tab").performClick().assertIsSelected()
    }

    @Test
    fun clearTrainingHistoryActionIsVisibleAccessibleAndDisabledWithoutHistory() {
        val hasHistory = mutableStateOf(false)
        val cleared = mutableStateOf(false)
        compose.setContent {
            AutonomousMlTheme {
                TrainingHistoryControls(hasClearableHistory = hasHistory.value && !cleared.value, onClearAll = { cleared.value = true })
            }
        }

        val clear = compose.onNodeWithContentDescription("Clear all training history")
        clear.assertIsDisplayed().assertIsNotEnabled()
        compose.runOnIdle { hasHistory.value = true }
        clear.assertIsEnabled().performClick()
        compose.runOnIdle { assertTrue(cleared.value) }
    }
}
