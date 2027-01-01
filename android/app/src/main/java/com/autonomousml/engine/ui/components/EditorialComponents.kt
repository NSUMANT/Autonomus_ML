package com.autonomousml.engine.ui.components

import androidx.compose.animation.animateColorAsState
import androidx.compose.animation.core.animateDpAsState
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.Image
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsHoveredAsState
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Modifier
import androidx.compose.ui.Alignment
import androidx.compose.ui.draw.clip
import androidx.compose.ui.focus.onFocusChanged
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.RectangleShape
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.StrokeJoin
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.unit.IntOffset
import com.autonomousml.engine.ui.theme.Palette
import com.autonomousml.engine.ui.theme.AutonomousMlTheme
import androidx.compose.ui.tooling.preview.Preview
import com.autonomousml.engine.R

object EditorialSpace {
    val xxs = 4.dp; val xs = 8.dp; val sm = 12.dp; val md = 16.dp
    val lg = 24.dp; val xl = 32.dp
}

enum class EditorialIconKind { Home, Layers, Activity, Bell, Account, Prediction, ArrowRight, ChevronRight, CheckCircle, Clock, AlertCircle }

data class EditorialNavigationItem(
    val key: String,
    val label: String,
    val glyph: String,
    val icon: EditorialIconKind = EditorialIconKind.Home,
    val badgeCount: Int = 0,
)

@Composable
fun MinimalBottomNavigation(
    items: List<EditorialNavigationItem>,
    selectedKey: String,
    onSelect: (String) -> Unit,
    highlightKey: String? = null,
) {
    Column(Modifier.fillMaxWidth().background(Palette.Surface).navigationBarsPadding()) {
        EditorialDivider()
        if (items.isNotEmpty()) {
            val fontScale = LocalDensity.current.fontScale
            val navigationHeight = maxOf(68.dp, (40f + 16f * fontScale).dp)
            BoxWithConstraints(Modifier.fillMaxWidth().height(navigationHeight)) {
                val selectedIndex = items.indexOfFirst { it.key == selectedKey }.coerceAtLeast(0)
                val itemWidth = maxWidth / items.size
                val indicatorOffset by animateDpAsState(
                    targetValue = itemWidth * selectedIndex + (itemWidth - 26.dp) / 2,
                    animationSpec = tween(210, easing = FastOutSlowInEasing),
                    label = "navigation-active-indicator",
                )
                Row(Modifier.fillMaxSize().padding(bottom = 8.dp), verticalAlignment = Alignment.CenterVertically) {
                    items.forEach { item ->
                        val selected = selectedKey == item.key
                        val interactionSource = remember(item.key) { MutableInteractionSource() }
                        val pressed by interactionSource.collectIsPressedAsState()
                        val hovered by interactionSource.collectIsHoveredAsState()
                        var focused by remember(item.key) { mutableStateOf(false) }
                        val highlighted = pressed || hovered || focused
                        val backgroundColor by animateColorAsState(
                            targetValue = if (highlighted) Palette.Ink.copy(alpha = 0.04f) else Color.Transparent,
                            animationSpec = tween(150, easing = FastOutSlowInEasing),
                            label = "navigation-item-background",
                        )
                        val borderColor by animateColorAsState(
                            targetValue = if (item.key == highlightKey && highlighted) Palette.Border else Color.Transparent,
                            animationSpec = tween(150, easing = FastOutSlowInEasing),
                            label = "saved-model-navigation-border",
                        )
                        Column(
                            Modifier.weight(1f).fillMaxHeight()
                                .onFocusChanged { focused = it.isFocused }
                                .clip(RoundedCornerShape(2.dp))
                                .background(backgroundColor)
                                .border(1.dp, borderColor, RoundedCornerShape(2.dp))
                                .clickable(
                                    interactionSource = interactionSource,
                                    indication = null,
                                    role = Role.Tab,
                                    onClick = { onSelect(item.key) },
                                )
                                .semantics {
                                    contentDescription = if (item.badgeCount > 0) "${item.label.lowercase()} tab, ${item.badgeCount} unread" else "${item.label.lowercase()} tab"
                                    this.selected = selected
                                },
                            horizontalAlignment = Alignment.CenterHorizontally,
                            verticalArrangement = Arrangement.Center,
                        ) {
                            Box(Modifier.size(24.dp), contentAlignment = Alignment.Center) {
                                EditorialIcon(item.icon, Modifier.size(20.dp), if (selected) Palette.AccentSoft else Palette.SecondaryInk)
                                if (item.badgeCount > 0) {
                                    Box(
                                        Modifier.align(Alignment.TopEnd).offset(x = 3.dp, y = (-1).dp)
                                            .sizeIn(minWidth = 13.dp, minHeight = 13.dp)
                                            .clip(CircleShape).background(Palette.Accent)
                                            .padding(horizontal = 3.dp),
                                        contentAlignment = Alignment.Center,
                                    ) {
                                            Text(if (item.badgeCount > 9) "9+" else item.badgeCount.toString(), color = Palette.OnPrimary, style = MaterialTheme.typography.labelSmall.copy(fontSize = 8.sp, lineHeight = 10.sp), maxLines = 1)
                                    }
                                }
                            }
                            Spacer(Modifier.height(4.dp))
                            Text(item.label, style = MaterialTheme.typography.labelSmall, color = if (selected) Palette.AccentSoft else Palette.SecondaryInk, maxLines = 1, overflow = TextOverflow.Clip)
                        }
                    }
                }
                Box(
                        Modifier.align(Alignment.BottomStart).offset { IntOffset(indicatorOffset.roundToPx(), (-4).dp.roundToPx()) }
                        .width(26.dp).height(2.dp).background(Palette.Accent),
                )
            }
        }
    }
}

@Composable
fun EditorialIcon(
    kind: EditorialIconKind,
    modifier: Modifier = Modifier,
    color: Color = Palette.Ink,
    contentDescription: String? = null,
) {
    Canvas(
        modifier.then(if (contentDescription == null) Modifier else Modifier.semantics { this.contentDescription = contentDescription }),
    ) {
        withTransform({ scale(size.width / 24f, size.height / 24f, pivot = Offset.Zero) }) {
            val stroke = Stroke(width = 1.65.dp.toPx(), cap = StrokeCap.Round, join = StrokeJoin.Round)
            fun path(draw: Path.() -> Unit) = Path().apply(draw)
            when (kind) {
                EditorialIconKind.Home -> {
                    drawPath(path { moveTo(3.5f, 11f); lineTo(12f, 4f); lineTo(20.5f, 11f); moveTo(5.5f, 10f); lineTo(5.5f, 20f); lineTo(18.5f, 20f); lineTo(18.5f, 10f); moveTo(9.5f, 20f); lineTo(9.5f, 14f); lineTo(14.5f, 14f); lineTo(14.5f, 20f) }, color, style = stroke)
                }
                EditorialIconKind.Layers -> {
                    drawPath(path { moveTo(12f, 3.5f); lineTo(20.5f, 8f); lineTo(12f, 12.5f); lineTo(3.5f, 8f); close(); moveTo(4f, 12f); lineTo(12f, 16.2f); lineTo(20f, 12f); moveTo(4f, 16f); lineTo(12f, 20.5f); lineTo(20f, 16f) }, color, style = stroke)
                }
                EditorialIconKind.Activity -> {
                    drawPath(path { moveTo(3f, 13f); lineTo(7f, 13f); lineTo(9.5f, 7f); lineTo(13f, 18f); lineTo(16f, 10f); lineTo(18f, 13f); lineTo(21f, 13f) }, color, style = stroke)
                }
                EditorialIconKind.Bell -> {
                    drawPath(path { moveTo(5f, 17f); lineTo(6.5f, 15f); lineTo(6.5f, 10f); cubicTo(6.5f, 6.8f, 8.7f, 4.7f, 12f, 4.7f); cubicTo(15.3f, 4.7f, 17.5f, 6.8f, 17.5f, 10f); lineTo(17.5f, 15f); lineTo(19f, 17f); close(); moveTo(9.5f, 20f); cubicTo(10.8f, 21f, 13.2f, 21f, 14.5f, 20f) }, color, style = stroke)
                }
                EditorialIconKind.Account -> {
                    drawCircle(color, radius = 3.3f, center = Offset(12f, 8f), style = stroke)
                    drawPath(path { moveTo(4.5f, 20f); cubicTo(5f, 16.2f, 7.8f, 14.2f, 12f, 14.2f); cubicTo(16.2f, 14.2f, 19f, 16.2f, 19.5f, 20f) }, color, style = stroke)
                }
                EditorialIconKind.Prediction -> {
                    drawCircle(color, radius = 8.5f, center = Offset(12f, 12f), style = stroke)
                    drawCircle(color, radius = 3f, center = Offset(12f, 12f), style = stroke)
                    drawPath(path { moveTo(12f, 1.5f); lineTo(12f, 4f); moveTo(12f, 20f); lineTo(12f, 22.5f); moveTo(1.5f, 12f); lineTo(4f, 12f); moveTo(20f, 12f); lineTo(22.5f, 12f) }, color, style = stroke)
                }
                EditorialIconKind.ArrowRight -> {
                    drawPath(path { moveTo(3.5f, 12f); lineTo(20f, 12f); moveTo(14f, 6f); lineTo(20f, 12f); lineTo(14f, 18f) }, color, style = stroke)
                }
                EditorialIconKind.ChevronRight -> {
                    drawPath(path { moveTo(9f, 5f); lineTo(16f, 12f); lineTo(9f, 19f) }, color, style = stroke)
                }
                EditorialIconKind.CheckCircle -> {
                    drawCircle(color, radius = 9f, center = Offset(12f, 12f), style = stroke)
                    drawPath(path { moveTo(7.5f, 12.2f); lineTo(10.4f, 15f); lineTo(16.5f, 8.8f) }, color, style = stroke)
                }
                EditorialIconKind.Clock -> {
                    drawCircle(color, radius = 9f, center = Offset(12f, 12f), style = stroke)
                    drawPath(path { moveTo(12f, 7f); lineTo(12f, 12f); lineTo(15.4f, 14.3f) }, color, style = stroke)
                }
                EditorialIconKind.AlertCircle -> {
                    drawCircle(color, radius = 9f, center = Offset(12f, 12f), style = stroke)
                    drawPath(path { moveTo(12f, 7f); lineTo(12f, 13f); moveTo(12f, 16.5f); lineTo(12f, 16.6f) }, color, style = stroke)
                }
            }
        }
    }
}

@Composable
fun EditorialInteractiveSurface(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    contentDescription: String,
    enabled: Boolean = true,
    containerColor: Color = Palette.Surface,
    borderColor: Color = Palette.Border,
    pressedBackground: Color = Palette.Ink.copy(alpha = 0.04f),
    shape: Shape = RoundedCornerShape(6.dp),
    pressScale: Boolean = false,
    content: @Composable BoxScope.() -> Unit,
) {
    val interactionSource = remember { MutableInteractionSource() }
    val pressed by interactionSource.collectIsPressedAsState()
    val hovered by interactionSource.collectIsHoveredAsState()
    val active = enabled && (pressed || hovered)
    val surfaceColor by animateColorAsState(
        targetValue = if (active) pressedBackground else containerColor,
        animationSpec = tween(150, easing = FastOutSlowInEasing),
        label = "editorial-interactive-surface",
    )
    val scale by animateFloatAsState(
        targetValue = if (enabled && pressScale && pressed) 0.98f else 1f,
        animationSpec = tween(150, easing = FastOutSlowInEasing),
        label = "editorial-surface-press",
    )
    Box(
        modifier.graphicsLayer { scaleX = scale; scaleY = scale }
            .clip(shape).background(surfaceColor, shape).border(1.dp, borderColor, shape)
            .clickable(interactionSource = interactionSource, indication = null, enabled = enabled, role = Role.Button, onClick = onClick)
            .semantics { this.contentDescription = contentDescription },
        content = content,
    )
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
fun WorkspaceCard(
    modifier: Modifier = Modifier,
    borderColor: Color = Palette.Border,
    containerColor: Color = Palette.Surface,
    content: @Composable ColumnScope.() -> Unit,
) {
    Surface(
        modifier = modifier.fillMaxWidth(),
        shape = RoundedCornerShape(8.dp),
        color = containerColor,
        contentColor = Palette.Ink,
        border = BorderStroke(1.dp, borderColor),
        tonalElevation = 0.dp,
        shadowElevation = 0.dp,
    ) {
        Column(Modifier.padding(15.dp), verticalArrangement = Arrangement.spacedBy(8.dp), content = content)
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
fun PrimaryActionButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    pressFeedback: Boolean = false,
    endIcon: Boolean = false,
) {
    if (!pressFeedback) {
        Button(onClick = onClick, enabled = enabled, modifier = modifier.heightIn(min = 50.dp).defaultMinSize(minWidth = 48.dp),
            shape = RoundedCornerShape(6.dp), colors = ButtonDefaults.buttonColors(containerColor = Palette.Primary, contentColor = Palette.OnPrimary, disabledContainerColor = Palette.Cancelled)) {
            PrimaryActionContent(text, endIcon)
        }
    } else {
        val interactionSource = remember { MutableInteractionSource() }
        val pressed by interactionSource.collectIsPressedAsState()
        val hovered by interactionSource.collectIsHoveredAsState()
        val active = enabled && (pressed || hovered)
        val containerColor by animateColorAsState(
            targetValue = if (active) Palette.Primary.copy(alpha = .9f) else Palette.Primary,
            animationSpec = tween(150, easing = FastOutSlowInEasing),
            label = "primary-action-background",
        )
        val scale by animateFloatAsState(
            targetValue = if (enabled && pressed) .98f else 1f,
            animationSpec = tween(150, easing = FastOutSlowInEasing),
            label = "primary-action-press",
        )
        val arrowOffset by animateDpAsState(
            targetValue = if (endIcon && active) 3.dp else 0.dp,
            animationSpec = tween(150, easing = FastOutSlowInEasing),
            label = "primary-action-arrow",
        )
        Button(onClick = onClick, enabled = enabled,
            modifier = modifier.heightIn(min = 50.dp).defaultMinSize(minWidth = 48.dp).graphicsLayer { scaleX = scale; scaleY = scale },
            shape = RoundedCornerShape(6.dp),
            colors = ButtonDefaults.buttonColors(containerColor = containerColor, contentColor = Palette.OnPrimary, disabledContainerColor = Palette.Cancelled),
            interactionSource = interactionSource) {
            PrimaryActionContent(text, endIcon, arrowOffset)
        }
    }
}

@Composable
private fun PrimaryActionContent(text: String, endIcon: Boolean, arrowOffset: androidx.compose.ui.unit.Dp = 0.dp) {
    if (endIcon) {
        Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Text(text.uppercase(), style = MaterialTheme.typography.labelLarge, color = Palette.OnPrimary)
            EditorialIcon(EditorialIconKind.ArrowRight, Modifier.offset { IntOffset(arrowOffset.roundToPx(), 0) }.size(17.dp), Palette.OnPrimary)
        }
    } else {
        Text(text.uppercase(), style = MaterialTheme.typography.labelLarge, color = Palette.OnPrimary)
    }
}

@Composable
fun SecondaryActionButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    pressFeedback: Boolean = false,
) {
    if (!pressFeedback) {
        OutlinedButton(onClick = onClick, enabled = enabled, modifier = modifier.heightIn(min = 48.dp), shape = RoundedCornerShape(6.dp),
            border = ButtonDefaults.outlinedButtonBorder(enabled), colors = ButtonDefaults.outlinedButtonColors(contentColor = Palette.Ink)) {
            Text(text.uppercase(), style = MaterialTheme.typography.labelMedium)
        }
    } else {
        val interactionSource = remember { MutableInteractionSource() }
        val pressed by interactionSource.collectIsPressedAsState()
        val hovered by interactionSource.collectIsHoveredAsState()
        val active = enabled && (pressed || hovered)
        val containerColor by animateColorAsState(
            targetValue = if (active) Palette.Ink.copy(alpha = .045f) else Color.Transparent,
            animationSpec = tween(150, easing = FastOutSlowInEasing),
            label = "secondary-action-background",
        )
        OutlinedButton(onClick = onClick, enabled = enabled, modifier = modifier.heightIn(min = 48.dp), shape = RoundedCornerShape(6.dp),
            border = ButtonDefaults.outlinedButtonBorder(enabled),
            colors = ButtonDefaults.outlinedButtonColors(containerColor = containerColor, contentColor = Palette.Ink),
            interactionSource = interactionSource) {
            Text(text.uppercase(), style = MaterialTheme.typography.labelMedium)
        }
    }
}

@Composable
fun FeedbackTextButton(
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    enabled: Boolean = true,
    contentColor: Color = Palette.Ink,
    pressedBackground: Color = Palette.Ink.copy(alpha = .05f),
    pressScale: Boolean = false,
    content: @Composable RowScope.() -> Unit,
) {
    val interactionSource = remember { MutableInteractionSource() }
    val pressed by interactionSource.collectIsPressedAsState()
    val hovered by interactionSource.collectIsHoveredAsState()
    val highlighted = enabled && (pressed || hovered)
    val containerColor by animateColorAsState(
        targetValue = if (highlighted) pressedBackground else Color.Transparent,
        animationSpec = tween(150, easing = FastOutSlowInEasing),
        label = "text-action-background",
    )
    val scale by animateFloatAsState(
        targetValue = if (enabled && pressScale && pressed) .98f else 1f,
        animationSpec = tween(150, easing = FastOutSlowInEasing),
        label = "text-action-press",
    )
    TextButton(onClick = onClick, enabled = enabled,
        modifier = modifier.graphicsLayer { scaleX = scale; scaleY = scale },
        colors = ButtonDefaults.textButtonColors(
            containerColor = containerColor,
            contentColor = contentColor,
            disabledContainerColor = Color.Transparent,
            disabledContentColor = Palette.SecondaryInk,
        ),
        interactionSource = interactionSource,
        content = content)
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
    Surface(
        shape = RoundedCornerShape(100.dp),
        color = color.copy(alpha = .11f),
        border = BorderStroke(1.dp, color.copy(alpha = .24f)),
        modifier = Modifier.semantics { contentDescription = "$text, ${status.replace('_', ' ')}" },
    ) {
        Row(Modifier.padding(horizontal = 9.dp, vertical = 5.dp), verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(6.dp)) {
            Box(Modifier.size(5.dp).background(color, CircleShape))
            Text(text.uppercase(), color = color, style = MaterialTheme.typography.labelSmall)
        }
    }
}

@Composable
fun AutonomousMlLogo(modifier: Modifier = Modifier) {
    Image(
        painter = painterResource(R.drawable.brand_orbit_white),
        contentDescription = "AutonomousML geometric orbital sphere",
        modifier = modifier.semantics { contentDescription = "AutonomousML geometric orbital sphere logo" },
        contentScale = ContentScale.Fit,
    )
}

@Preview(showBackground = true, backgroundColor = 0xFF09090F)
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

