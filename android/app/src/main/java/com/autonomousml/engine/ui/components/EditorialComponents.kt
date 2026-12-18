package com.autonomousml.engine.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.Image
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.Alignment
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.unit.dp
import com.autonomousml.engine.ui.theme.Palette
import com.autonomousml.engine.ui.theme.AutonomousMlTheme
import androidx.compose.ui.tooling.preview.Preview
import com.autonomousml.engine.R

object EditorialSpace {
    val xxs = 4.dp; val xs = 8.dp; val sm = 12.dp; val md = 16.dp
    val lg = 24.dp; val xl = 32.dp
}

data class EditorialNavigationItem(val key: String, val label: String, val glyph: String)

@Composable
fun MinimalBottomNavigation(
    items: List<EditorialNavigationItem>,
    selectedKey: String,
    onSelect: (String) -> Unit,
) {
    Column(Modifier.fillMaxWidth().background(Palette.Surface).navigationBarsPadding()) {
        EditorialDivider()
        Row(Modifier.fillMaxWidth().heightIn(min = 64.dp), verticalAlignment = Alignment.CenterVertically) {
            items.forEach { item ->
                val selected = selectedKey == item.key
                Column(
                    Modifier.weight(1f).heightIn(min = 64.dp)
                        .clickable(onClick = { onSelect(item.key) })
                        .semantics {
                            contentDescription = "${item.label.lowercase()} tab"
                            this.selected = selected
                        },
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.Center,
                ) {
                    Text(item.glyph, style = MaterialTheme.typography.titleMedium, color = if (selected) Palette.Ink else Palette.SecondaryInk)
                    Text(item.label, style = MaterialTheme.typography.labelMedium, color = if (selected) Palette.Ink else Palette.SecondaryInk)
                    Spacer(Modifier.height(3.dp))
                    Box(Modifier.width(28.dp).height(2.dp).background(if (selected) Palette.Ink else Palette.Surface))
                }
            }
        }
    }
}

@Composable
fun EditorialScreenHeader(title: String, subtitle: String? = null, trailing: (@Composable () -> Unit)? = null) {
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween, verticalAlignment = Alignment.Top) {
            Column(Modifier.weight(1f)) {
                Text(title, style = MaterialTheme.typography.displaySmall)
                if (subtitle != null) Text(subtitle, style = MaterialTheme.typography.labelMedium, modifier = Modifier.padding(top = EditorialSpace.xxs))
            }
            trailing?.invoke()
        }
        Spacer(Modifier.height(EditorialSpace.lg))
    }
}

@Composable
fun TrainingHistoryControls(hasClearableHistory: Boolean, onClearAll: () -> Unit) {
    Column(Modifier.fillMaxWidth()) {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.SpaceBetween) {
            TechnicalLabel("TRAINING HISTORY", color = Palette.Ink)
            TextButton(
                enabled = hasClearableHistory,
                onClick = onClearAll,
                modifier = Modifier.heightIn(min = 48.dp).semantics {
                    contentDescription = "Clear all training history"
                },
            ) { Text("CLEAR ALL", style = MaterialTheme.typography.labelSmall) }
        }
        EditorialDivider()
    }
}

@Composable
fun TechnicalLabel(text: String, modifier: Modifier = Modifier, color: androidx.compose.ui.graphics.Color = Palette.SecondaryInk) {
    Text(text.uppercase(), modifier = modifier, style = MaterialTheme.typography.labelSmall, color = color)
}

@Composable
fun EditorialDivider(modifier: Modifier = Modifier) {
    HorizontalDivider(modifier, thickness = 1.dp, color = Palette.Border)
}

@Composable
fun PrimaryActionButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true) {
    Button(onClick = onClick, enabled = enabled, modifier = modifier.heightIn(min = 50.dp).defaultMinSize(minWidth = 48.dp),
        shape = RectangleShape, colors = ButtonDefaults.buttonColors(containerColor = Palette.Primary, contentColor = Palette.OnPrimary, disabledContainerColor = Palette.Cancelled)) {
        Text(text.uppercase(), style = MaterialTheme.typography.labelLarge, color = Palette.OnPrimary)
    }
}

@Composable
fun SecondaryActionButton(text: String, onClick: () -> Unit, modifier: Modifier = Modifier, enabled: Boolean = true) {
    OutlinedButton(onClick = onClick, enabled = enabled, modifier = modifier.heightIn(min = 48.dp), shape = RectangleShape,
        border = ButtonDefaults.outlinedButtonBorder(enabled), colors = ButtonDefaults.outlinedButtonColors(contentColor = Palette.Ink)) {
        Text(text.uppercase(), style = MaterialTheme.typography.labelMedium)
    }
}

@Composable
fun EditorialEmptyState(title: String, body: String) {
    Column(Modifier.fillMaxWidth().padding(vertical = EditorialSpace.xl), verticalArrangement = Arrangement.spacedBy(EditorialSpace.xs)) {
        Text(title, style = MaterialTheme.typography.headlineSmall)
        Text(body, style = MaterialTheme.typography.bodyMedium, color = Palette.SecondaryInk)
    }
}

@Composable
fun SemanticStatus(text: String, status: String) {
    val color = when (status.lowercase()) {
        "completed", "success", "partially_completed" -> Palette.Success
        "failed", "error" -> Palette.Error
        "pending", "queued", "running", "cancelling" -> if (status.lowercase() == "running") Palette.Ink else Palette.Warning
        "cancelled", "canceled" -> Palette.Cancelled
        else -> Palette.SecondaryInk
    }
    Row(Modifier.semantics { contentDescription = "$text, ${status.replace('_', ' ')}" }, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        Text("•", color = color, style = MaterialTheme.typography.titleMedium)
        Text(text.uppercase(), color = color, style = MaterialTheme.typography.labelSmall)
    }
}

@Composable
fun AutonomousMlLogo(modifier: Modifier = Modifier) {
    Image(
        painter = painterResource(R.drawable.brand_orbit_black),
        contentDescription = "AutonomousML geometric orbital sphere",
        modifier = modifier.semantics { contentDescription = "AutonomousML geometric orbital sphere logo" },
        contentScale = ContentScale.Fit,
    )
}

@Preview(showBackground = true, backgroundColor = 0xFFF5F5F3)
@Composable
private fun EditorialHomePreview() {
    AutonomousMlTheme {
        Column(Modifier.fillMaxWidth().background(Palette.Background).padding(24.dp), verticalArrangement = Arrangement.spacedBy(16.dp)) {
            TechnicalLabel("AUTONOMOUSML · SCIENTIFIC WORKSPACE", color = Palette.Ink)
            Text("Your models\nare ready.", style = MaterialTheme.typography.displayMedium)
            AutonomousMlLogo(Modifier.fillMaxWidth().height(164.dp))
            EditorialDivider()
            Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                Column { Text("08", style = MaterialTheme.typography.displaySmall); TechnicalLabel("SAVED MODELS") }
                Column { Text("01", style = MaterialTheme.typography.displaySmall); TechnicalLabel("ACTIVE TRAINING") }
            }
            PrimaryActionButton("Explore models", onClick = {}, modifier = Modifier.fillMaxWidth())
        }
    }
}

@Composable
fun TechnicalFieldLabel(text: String) = TechnicalLabel(text, Modifier.padding(bottom = 4.dp), Palette.Ink)

