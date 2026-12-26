package com.orion.android.ui.components

import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.AutoAwesome
import androidx.compose.material.icons.outlined.Code
import androidx.compose.material.icons.outlined.Delete
import androidx.compose.material.icons.outlined.EditNote
import androidx.compose.material.icons.outlined.Hub
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.Psychology
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material.icons.outlined.Search
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.orion.android.R
import com.orion.android.data.model.SessionResponse
import com.orion.android.ui.state.OrionDestination
import com.orion.android.ui.state.OrionUiState
import com.orion.android.ui.theme.OrionColors

@Composable
fun OrionDrawerContent(
    state: OrionUiState,
    onNavigate: (OrionDestination) -> Unit,
    onSelectSession: (SessionResponse) -> Unit,
    onDeleteSession: (SessionResponse) -> Unit,
    onNewChat: () -> Unit,
    onRetrySessions: () -> Unit,
    modifier: Modifier = Modifier,
) {
    var pendingDelete by remember { mutableStateOf<SessionResponse?>(null) }

    pendingDelete?.let { session ->
        AlertDialog(
            onDismissRequest = { pendingDelete = null },
            containerColor = OrionColors.CardBg,
            titleContentColor = OrionColors.TextPrimary,
            textContentColor = OrionColors.TextSecondary,
            title = { Text("Delete chat?") },
            text = {
                Text("Delete \"${session.title?.ifBlank { "Untitled chat" } ?: "Untitled chat"}\" from your ORION history? This cannot be undone.")
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        onDeleteSession(session)
                        pendingDelete = null
                    },
                ) {
                    Text("Delete", color = OrionColors.Critical, fontWeight = FontWeight.SemiBold)
                }
            },
            dismissButton = {
                TextButton(onClick = { pendingDelete = null }) {
                    Text("Cancel", color = OrionColors.TextSecondary)
                }
            },
        )
    }

    Column(
        modifier = modifier
            .fillMaxHeight()
            .width(305.dp)
            .background(OrionColors.DrawerBg)
            .statusBarsPadding()
            .navigationBarsPadding()
            .padding(horizontal = 20.dp, vertical = 14.dp),
    ) {
        // Header: real ORION logo mark + title + circular search button
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Image(
                    painter = painterResource(id = R.drawable.orion_logo),
                    contentDescription = "ORION",
                    contentScale = ContentScale.Fit,
                    modifier = Modifier.size(width = 30.dp, height = 36.dp),
                )
                Spacer(modifier = Modifier.width(10.dp))
                Text(
                    text = "ORION",
                    fontSize = 24.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = OrionColors.TextPrimary,
                    letterSpacing = (-0.4).sp,
                )
            }
            Box(
                modifier = Modifier
                    .size(44.dp)
                    .clip(CircleShape)
                    .background(OrionColors.PillBg)
                    .border(1.dp, OrionColors.PillBorder, CircleShape)
                    .clickable { onNavigate(OrionDestination.MEMORY) },
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    imageVector = Icons.Outlined.Search,
                    contentDescription = "Search memory",
                    tint = OrionColors.TextPrimary,
                    modifier = Modifier.size(22.dp),
                )
            }
        }

        Spacer(modifier = Modifier.height(16.dp))

        DrawerNavRow(
            icon = Icons.Outlined.Code,
            label = "GitHub App",
            selected = state.destination == OrionDestination.GITHUB,
            onClick = { onNavigate(OrionDestination.GITHUB) },
        )
        DrawerNavRow(
            icon = Icons.Outlined.Hub,
            label = "AI Models",
            selected = state.destination == OrionDestination.PROVIDERS,
            onClick = { onNavigate(OrionDestination.PROVIDERS) },
        )
        DrawerNavRow(
            icon = Icons.Outlined.Notifications,
            label = "Notifications",
            selected = state.destination == OrionDestination.NOTIFICATIONS,
            badge = state.unreadNotifications,
            onClick = { onNavigate(OrionDestination.NOTIFICATIONS) },
        )
        DrawerNavRow(
            icon = Icons.Outlined.Psychology,
            label = "Memory",
            selected = state.destination == OrionDestination.MEMORY,
            onClick = { onNavigate(OrionDestination.MEMORY) },
        )
        DrawerNavRow(
            icon = Icons.Outlined.Schedule,
            label = "Automations",
            selected = state.destination == OrionDestination.AUTOMATIONS,
            onClick = { onNavigate(OrionDestination.AUTOMATIONS) },
        )

        Spacer(modifier = Modifier.height(12.dp))
        HorizontalDivider(color = OrionColors.Divider, thickness = 1.dp)
        Spacer(modifier = Modifier.height(10.dp))

        LazyColumn(
            modifier = Modifier
                .weight(1f)
                .fillMaxWidth(),
            verticalArrangement = Arrangement.spacedBy(2.dp),
        ) {
            if (state.sessions.isEmpty()) {
                item {
                    when {
                        state.chatHistoryLoading -> Row(
                            verticalAlignment = Alignment.CenterVertically,
                            modifier = Modifier.padding(vertical = 8.dp),
                        ) {
                            CircularProgressIndicator(
                                color = OrionColors.Lime,
                                strokeWidth = 2.dp,
                                modifier = Modifier.size(16.dp),
                            )
                            Spacer(modifier = Modifier.width(8.dp))
                            Text(
                                text = "Loading chats...",
                                fontSize = 14.sp,
                                color = OrionColors.TextSecondary,
                            )
                        }
                        state.chatHistoryError != null -> Column(
                            modifier = Modifier.padding(vertical = 8.dp),
                        ) {
                            Text(
                                text = if (state.isAuthenticated) {
                                    "Couldn't load chat history"
                                } else {
                                    "Sign in to sync chats"
                                },
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Medium,
                                color = OrionColors.TextPrimary,
                            )
                            Spacer(modifier = Modifier.height(4.dp))
                            Text(
                                text = state.chatHistoryError,
                                fontSize = 12.sp,
                                color = OrionColors.TextMuted,
                            )
                            Spacer(modifier = Modifier.height(4.dp))
                            TextButton(onClick = onRetrySessions) {
                                Text("Retry", color = OrionColors.Lime, fontWeight = FontWeight.SemiBold)
                            }
                        }
                        else -> Text(
                            text = if (state.isAuthenticated) {
                                "No recent chats yet"
                            } else {
                                "Sign in to sync chats"
                            },
                            fontSize = 14.sp,
                            color = OrionColors.TextMuted,
                            modifier = Modifier.padding(vertical = 8.dp),
                        )
                    }
                }
            } else {
                items(state.sessions.take(20), key = { it.id }) { session ->
                    val isSelected = session.id == state.activeSessionId &&
                        state.destination == OrionDestination.CHAT
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(12.dp))
                            .background(if (isSelected) OrionColors.PillBg else OrionColors.DrawerBg)
                            .clickable { onSelectSession(session) }
                            .padding(start = 8.dp, end = 2.dp, top = 4.dp, bottom = 4.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = session.title?.ifBlank { "Untitled chat" } ?: "Untitled chat",
                            fontSize = 15.sp,
                            color = if (isSelected) OrionColors.TextPrimary else OrionColors.TextSecondary,
                            maxLines = 1,
                            overflow = TextOverflow.Ellipsis,
                            modifier = Modifier.weight(1f),
                        )
                        Box(
                            modifier = Modifier
                                .size(34.dp)
                                .clip(CircleShape)
                                .clickable { pendingDelete = session },
                            contentAlignment = Alignment.Center,
                        ) {
                            Icon(
                                imageVector = Icons.Outlined.Delete,
                                contentDescription = "Delete chat",
                                tint = OrionColors.TextMuted,
                                modifier = Modifier.size(18.dp),
                            )
                        }
                    }
                }
            }
        }

        Spacer(modifier = Modifier.height(10.dp))

        // Bottom bar: lime Chat pill + circular avatar button
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.SpaceBetween,
        ) {
            Row(
                modifier = Modifier
                    .clip(CircleShape)
                    .background(OrionColors.Lime)
                    .clickable(onClick = onNewChat)
                    .padding(horizontal = 22.dp, vertical = 13.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(
                    imageVector = Icons.Outlined.EditNote,
                    contentDescription = "New chat",
                    tint = OrionColors.LimeInk,
                    modifier = Modifier.size(20.dp),
                )
                Spacer(modifier = Modifier.width(8.dp))
                Text(
                    text = "Chat",
                    fontSize = 15.sp,
                    fontWeight = FontWeight.SemiBold,
                    color = OrionColors.LimeInk,
                )
            }

            Box(
                modifier = Modifier
                    .size(48.dp)
                    .clip(CircleShape)
                    .background(OrionColors.PillBg)
                    .border(1.dp, OrionColors.PillBorder, CircleShape)
                    .clickable { onNavigate(OrionDestination.SETTINGS) },
                contentAlignment = Alignment.Center,
            ) {
                if (state.isAuthenticated) {
                    OrionAvatar(
                        avatarUrl = state.avatarSource,
                        initials = state.userInitials,
                        contentDescription = "Profile picture",
                        size = 34.dp,
                    )
                } else {
                    Icon(
                        imageVector = Icons.Outlined.AutoAwesome,
                        contentDescription = "Profile",
                        tint = OrionColors.TextPrimary,
                        modifier = Modifier.size(16.dp),
                    )
                }
            }
        }
    }
}

@Composable
private fun DrawerNavRow(
    icon: ImageVector,
    label: String,
    selected: Boolean,
    badge: Int = 0,
    onClick: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(12.dp))
            .background(if (selected) OrionColors.PillBg else OrionColors.DrawerBg)
            .clickable(onClick = onClick)
            .padding(horizontal = 4.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            imageVector = icon,
            contentDescription = label,
            tint = if (selected) OrionColors.Lime else OrionColors.TextPrimary,
            modifier = Modifier.size(21.dp),
        )
        Spacer(modifier = Modifier.width(15.dp))
        Text(
            text = label,
            fontSize = 15.sp,
            fontWeight = FontWeight.Medium,
            color = OrionColors.TextPrimary,
            modifier = Modifier.weight(1f),
        )
        if (badge > 0) {
            Box(
                modifier = Modifier
                    .clip(CircleShape)
                    .background(OrionColors.Critical)
                    .padding(horizontal = 8.dp, vertical = 2.dp),
                contentAlignment = Alignment.Center,
            ) {
                Text(
                    text = if (badge > 99) "99+" else badge.toString(),
                    color = OrionColors.Black,
                    fontSize = 11.sp,
                    fontWeight = FontWeight.Bold,
                )
            }
        }
    }
}
