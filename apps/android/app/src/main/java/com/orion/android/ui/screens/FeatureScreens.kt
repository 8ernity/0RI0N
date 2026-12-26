package com.orion.android.ui.screens

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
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
import androidx.compose.material.icons.outlined.Check
import androidx.compose.material.icons.outlined.DragHandle
import androidx.compose.material.icons.outlined.Refresh
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.orion.android.data.model.ApprovalRequest
import com.orion.android.data.model.MemoryItem
import com.orion.android.data.model.NotificationItem
import com.orion.android.data.model.RepositoryConsentInfo
import com.orion.android.data.model.SecurityFinding
import com.orion.android.data.model.UpdateAutomationRequest
import com.orion.android.ui.state.OrionUiState
import com.orion.android.ui.theme.OrionColors
import com.orion.android.ui.theme.orionTextFieldColors

@Composable
fun SubScreenScaffold(
    title: String,
    onOpenDrawer: () -> Unit,
    onRefresh: (() -> Unit)? = null,
    content: @Composable () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(OrionColors.Black)
            .statusBarsPadding()
            .navigationBarsPadding()
            .padding(horizontal = 16.dp),
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(vertical = 10.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Box(
                modifier = Modifier
                    .size(44.dp)
                    .clip(CircleShape)
                    .background(OrionColors.CardBg)
                    .border(1.dp, OrionColors.PillBorder, CircleShape)
                    .clickable(onClick = onOpenDrawer),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    imageVector = Icons.Outlined.DragHandle,
                    contentDescription = "Menu",
                    tint = OrionColors.TextPrimary,
                )
            }
            Spacer(modifier = Modifier.width(14.dp))
            Text(
                text = title,
                fontSize = 20.sp,
                fontWeight = FontWeight.SemiBold,
                color = OrionColors.TextPrimary,
                modifier = Modifier.weight(1f),
            )
            if (onRefresh != null) {
                Box(
                    modifier = Modifier
                        .size(44.dp)
                        .clip(CircleShape)
                        .background(OrionColors.CardBg)
                        .border(1.dp, OrionColors.PillBorder, CircleShape)
                        .clickable(onClick = onRefresh),
                    contentAlignment = Alignment.Center,
                ) {
                    Icon(
                        imageVector = Icons.Outlined.Refresh,
                        contentDescription = "Refresh",
                        tint = OrionColors.TextPrimary,
                        modifier = Modifier.size(20.dp),
                    )
                }
            }
        }
        Spacer(modifier = Modifier.height(6.dp))
        content()
    }
}

@Composable
fun ReposScreen(
    state: OrionUiState,
    onOpenDrawer: () -> Unit,
    onRefresh: () -> Unit,
    onSelectRepo: (RepositoryConsentInfo) -> Unit,
    onOpenGitHub: () -> Unit,
) {
    SubScreenScaffold(title = "Repos", onOpenDrawer = onOpenDrawer, onRefresh = onRefresh) {
        if (state.repos.isEmpty()) {
            Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
                EmptyStateCard(
                    title = "No repositories loaded",
                    body = if (state.isAuthenticated) {
                        "Connect your GitHub App and sync installations to manage repositories."
                    } else {
                        "Sign in from Settings to view and select your repositories."
                    },
                )
                Button(
                    onClick = onOpenGitHub,
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = OrionColors.Lime,
                        contentColor = OrionColors.LimeInk,
                    ),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("Open GitHub App Setup", fontWeight = FontWeight.SemiBold)
                }
            }
        } else {
            LazyColumn(
                contentPadding = PaddingValues(vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(state.repos, key = { it.id }) { repo ->
                    val selected = repo.id == state.selectedRepoId
                    Row(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clip(RoundedCornerShape(18.dp))
                            .background(OrionColors.CardBg)
                            .border(
                                width = 1.dp,
                                color = if (selected) OrionColors.Lime else OrionColors.PillBorder,
                                shape = RoundedCornerShape(18.dp),
                            )
                            .clickable { onSelectRepo(repo) }
                            .padding(16.dp),
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = repo.fullName,
                                color = OrionColors.TextPrimary,
                                fontSize = 15.sp,
                                fontWeight = FontWeight.SemiBold,
                            )
                            Spacer(modifier = Modifier.height(4.dp))
                            Text(
                                text = "Branch: ${repo.defaultBranch} · ${if (repo.enableMonitoring) "Monitoring on" else "Monitoring off"}",
                                color = OrionColors.TextSecondary,
                                fontSize = 13.sp,
                            )
                        }
                        if (selected) {
                            Icon(
                                imageVector = Icons.Outlined.Check,
                                contentDescription = "Selected",
                                tint = OrionColors.Lime,
                            )
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun SecurityScreen(
    state: OrionUiState,
    onOpenDrawer: () -> Unit,
    onRefresh: () -> Unit,
    onTriggerScan: () -> Unit,
) {
    SubScreenScaffold(title = "Security", onOpenDrawer = onOpenDrawer, onRefresh = onRefresh) {
        Column(modifier = Modifier.fillMaxSize()) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                StatChip("Critical", state.securityOverview.criticalCount, OrionColors.Critical, Modifier.weight(1f))
                StatChip("High", state.securityOverview.highCount, OrionColors.High, Modifier.weight(1f))
                StatChip("Medium", state.securityOverview.mediumCount, OrionColors.Medium, Modifier.weight(1f))
                StatChip("Open", state.securityOverview.openFindings, OrionColors.Lime, Modifier.weight(1f))
            }

            Spacer(modifier = Modifier.height(12.dp))

            Button(
                onClick = onTriggerScan,
                enabled = !state.isBusy,
                shape = CircleShape,
                colors = ButtonDefaults.buttonColors(
                    containerColor = OrionColors.Lime,
                    contentColor = OrionColors.LimeInk,
                ),
                modifier = Modifier
                    .fillMaxWidth()
                    .height(46.dp),
            ) {
                Text(
                    text = when {
                        state.isBusy -> "Queueing scan..."
                        state.selectedRepoId == null -> "Select a repo first"
                        else -> "Run scan now"
                    },
                    fontWeight = FontWeight.SemiBold,
                )
            }

            Spacer(modifier = Modifier.height(12.dp))

            if (state.findings.isEmpty()) {
                EmptyStateCard(
                    title = "No open findings",
                    body = state.monitoringHealth?.message?.ifBlank {
                        "Select a repository and tap Run scan now to check SAST, SCA, secrets, and workflows."
                    } ?: "Select a repository and tap Run scan now to check SAST, SCA, secrets, and workflows.",
                )
            } else {
                LazyColumn(
                    contentPadding = PaddingValues(vertical = 8.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    items(state.findings, key = { it.id }) { finding ->
                        FindingCard(finding)
                    }
                }
            }
        }
    }
}

@Composable
private fun StatChip(label: String, count: Int, accent: Color, modifier: Modifier = Modifier) {
    Column(
        modifier = modifier
            .clip(RoundedCornerShape(16.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, OrionColors.PillBorder, RoundedCornerShape(16.dp))
            .padding(vertical = 12.dp, horizontal = 8.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Text(text = count.toString(), color = accent, fontSize = 19.sp, fontWeight = FontWeight.Bold)
        Spacer(modifier = Modifier.height(2.dp))
        Text(text = label, color = OrionColors.TextMuted, fontSize = 11.sp)
    }
}

@Composable
private fun FindingCard(finding: SecurityFinding) {
    val badgeColor = when (finding.severity.lowercase()) {
        "critical" -> OrionColors.Critical
        "high" -> OrionColors.High
        "medium" -> OrionColors.Medium
        else -> OrionColors.Low
    }
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(18.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, OrionColors.PillBorder, RoundedCornerShape(18.dp))
            .padding(14.dp),
    ) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                text = finding.severity.uppercase(),
                color = badgeColor,
                fontSize = 11.sp,
                fontWeight = FontWeight.Bold,
            )
            Spacer(modifier = Modifier.width(8.dp))
            Text(
                text = finding.scanner,
                color = OrionColors.TextMuted,
                fontSize = 11.sp,
            )
        }
        Spacer(modifier = Modifier.height(6.dp))
        Text(
            text = finding.title,
            color = OrionColors.TextPrimary,
            fontSize = 15.sp,
            fontWeight = FontWeight.SemiBold,
        )
        if (finding.filePath.isNotBlank()) {
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = if (finding.lineStart != null) "${finding.filePath}:${finding.lineStart}" else finding.filePath,
                color = OrionColors.TextSecondary,
                fontSize = 12.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@Composable
fun ApprovalsScreen(
    state: OrionUiState,
    onOpenDrawer: () -> Unit,
    onRefresh: () -> Unit,
    onDecide: (String, String) -> Unit,
) {
    SubScreenScaffold(title = "Approvals", onOpenDrawer = onOpenDrawer, onRefresh = onRefresh) {
        if (state.approvals.isEmpty()) {
            EmptyStateCard(
                title = "No pending approvals",
                body = "Draft PR approvals and gated repair actions will appear here.",
            )
        } else {
            LazyColumn(
                contentPadding = PaddingValues(vertical = 8.dp),
                verticalArrangement = Arrangement.spacedBy(10.dp),
            ) {
                items(state.approvals, key = { it.id }) { req ->
                    ApprovalCard(req = req, onDecide = onDecide)
                }
            }
        }
    }
}

@Composable
private fun ApprovalCard(req: ApprovalRequest, onDecide: (String, String) -> Unit) {
    val isPending = req.status.lowercase() == "pending"
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(18.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, OrionColors.PillBorder, RoundedCornerShape(18.dp))
            .padding(16.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = req.proposedTool.ifBlank { "Approval Request" },
                color = OrionColors.TextPrimary,
                fontSize = 15.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.weight(1f),
            )
            StatusPill(
                text = req.status.ifBlank { "pending" },
                color = if (isPending) OrionColors.Medium else OrionColors.Success,
            )
        }
        Spacer(modifier = Modifier.height(6.dp))
        val meta = buildList {
            if (req.riskClass.isNotBlank()) add("Risk: ${req.riskClass}")
            if (req.requiredRole.isNotBlank()) add("Role: ${req.requiredRole}")
            req.expiresAt?.takeIf { it.isNotBlank() }?.let { add("Expires: $it") }
        }.joinToString(" · ")
        if (meta.isNotBlank()) {
            Text(text = meta, color = OrionColors.TextMuted, fontSize = 12.sp)
            Spacer(modifier = Modifier.height(4.dp))
        }
        if (req.reason.isNotBlank()) {
            Text(text = req.reason, color = OrionColors.TextSecondary, fontSize = 13.sp)
        }
        val argsText = req.arguments?.toString().orEmpty()
        if (argsText.isNotBlank() && argsText != "{}" && argsText != "null") {
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = argsText,
                color = OrionColors.TextSecondary,
                fontSize = 12.sp,
                maxLines = 4,
                overflow = TextOverflow.Ellipsis,
            )
        }
        if (isPending) {
            Spacer(modifier = Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Button(
                    onClick = { onDecide(req.id, "approved") },
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = OrionColors.Lime,
                        contentColor = OrionColors.LimeInk,
                    ),
                    modifier = Modifier.weight(1f),
                ) {
                    Text("Approve", fontWeight = FontWeight.SemiBold)
                }
                Button(
                    onClick = { onDecide(req.id, "rejected") },
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = OrionColors.PillBg,
                        contentColor = OrionColors.Critical,
                    ),
                    modifier = Modifier.weight(1f),
                ) {
                    Text("Reject", fontWeight = FontWeight.SemiBold)
                }
            }
        }
    }
}

@Composable
fun MemoryScreen(
    state: OrionUiState,
    onOpenDrawer: () -> Unit,
    onRefresh: () -> Unit,
    onScopeChange: (String) -> Unit,
    onQueryChange: (String) -> Unit,
) {
    val fieldColors = orionTextFieldColors()
    SubScreenScaffold(title = "Memory", onOpenDrawer = onOpenDrawer, onRefresh = onRefresh) {
        Column(modifier = Modifier.fillMaxSize()) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf("repository", "workspace", "user").forEach { scope ->
                    val selected = state.memoryScope == scope
                    Box(
                        modifier = Modifier
                            .clip(CircleShape)
                            .background(if (selected) OrionColors.Lime else OrionColors.CardBg)
                            .border(1.dp, if (selected) OrionColors.Lime else OrionColors.PillBorder, CircleShape)
                            .clickable { onScopeChange(scope) }
                            .padding(horizontal = 14.dp, vertical = 8.dp),
                    ) {
                        Text(
                            text = scope.replaceFirstChar { it.uppercase() },
                            color = if (selected) OrionColors.LimeInk else OrionColors.TextSecondary,
                            fontSize = 13.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.height(10.dp))

            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                OutlinedTextField(
                    value = state.memoryQuery,
                    onValueChange = onQueryChange,
                    placeholder = { Text("Search Geniffy shared memory...") },
                    singleLine = true,
                    shape = RoundedCornerShape(16.dp),
                    colors = fieldColors,
                    modifier = Modifier.weight(1f),
                )
                Button(
                    onClick = onRefresh,
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = OrionColors.Lime,
                        contentColor = OrionColors.LimeInk,
                    ),
                ) {
                    Text("Search", fontWeight = FontWeight.SemiBold, fontSize = 13.sp)
                }
            }

            Spacer(modifier = Modifier.height(10.dp))

            Text(
                text = "Space: ${state.memoryStatus?.activeProjectSpace ?: "Not connected"} · ${state.memoryItems.size} item(s)",
                color = OrionColors.TextMuted,
                fontSize = 12.sp,
            )
            if (!state.memoryError.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = state.memoryError,
                    color = OrionColors.High,
                    fontSize = 12.sp,
                    lineHeight = 17.sp,
                )
            }

            if (state.memoryBriefing.isNotBlank()) {
                Spacer(modifier = Modifier.height(10.dp))
                CardBox {
                    Text(
                        text = "Briefing",
                        color = OrionColors.TextPrimary,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Spacer(modifier = Modifier.height(6.dp))
                    Text(
                        text = state.memoryBriefing,
                        color = OrionColors.TextSecondary,
                        fontSize = 13.sp,
                        lineHeight = 18.sp,
                        maxLines = 12,
                        overflow = TextOverflow.Ellipsis,
                    )
                }
            }

            Spacer(modifier = Modifier.height(10.dp))

            when {
                state.memoryLoading && state.memoryItems.isEmpty() -> {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 24.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        CircularProgressIndicator(color = OrionColors.Lime, strokeWidth = 2.dp)
                    }
                }
                state.memoryItems.isEmpty() -> {
                    EmptyStateCard(
                        title = "No memories found",
                        body = when {
                            state.memoryScope == "repository" && state.selectedRepoId == null ->
                                "Select a repository first to inspect repository-scoped memory."
                            state.memoryStatus?.connected == false ->
                                "Geniffy shared memory is not connected. Check backend memory configuration."
                            else ->
                                "Shared decisions, exchange markers, and handoffs from ORION, OpenCode, Codex, Kiro, and Antigravity appear here."
                        },
                    )
                }
                else -> {
                    LazyColumn(
                        contentPadding = PaddingValues(vertical = 8.dp),
                        verticalArrangement = Arrangement.spacedBy(10.dp),
                    ) {
                        items(state.memoryItems, key = { it.id }) { item ->
                            MemoryCard(item)
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun MemoryCard(item: MemoryItem) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(18.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, OrionColors.PillBorder, RoundedCornerShape(18.dp))
            .padding(14.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = item.kind.ifBlank { item.scope }.uppercase(),
                color = OrionColors.Lime,
                fontSize = 11.sp,
                fontWeight = FontWeight.Bold,
            )
            if (item.status.isNotBlank()) {
                Text(
                    text = item.status,
                    color = OrionColors.TextMuted,
                    fontSize = 11.sp,
                )
            }
        }
        Spacer(modifier = Modifier.height(6.dp))
        Text(
            text = item.text.ifBlank { "(empty memory)" },
            color = OrionColors.TextPrimary,
            fontSize = 13.sp,
            lineHeight = 19.sp,
            maxLines = 6,
            overflow = TextOverflow.Ellipsis,
        )
        val footer = buildList {
            if (!item.sourceTitle.isNullOrBlank()) add(item.sourceTitle)
            if (!item.about.isNullOrBlank()) add("about: ${item.about}")
            if (!item.learnedAt.isNullOrBlank()) add(item.learnedAt)
        }.joinToString(" · ")
        if (footer.isNotBlank()) {
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = footer,
                color = OrionColors.TextMuted,
                fontSize = 11.sp,
                maxLines = 2,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@Composable
fun NotificationsScreen(
    state: OrionUiState,
    onOpenDrawer: () -> Unit,
    onRefresh: () -> Unit,
    onMarkRead: (String) -> Unit,
    onMarkAllRead: () -> Unit,
) {
    SubScreenScaffold(title = "Notifications", onOpenDrawer = onOpenDrawer, onRefresh = onRefresh) {
        Column(modifier = Modifier.fillMaxSize()) {
            StatusBanner(state)
            if (state.notifications.isEmpty()) {
                if (state.notificationsLoading) {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(vertical = 24.dp),
                        contentAlignment = Alignment.Center,
                    ) {
                        CircularProgressIndicator(color = OrionColors.Lime, strokeWidth = 2.dp)
                    }
                } else {
                    EmptyStateCard(
                        title = "No notifications yet",
                        body = if (state.isAuthenticated) {
                            "Security findings, monitoring alerts, and Draft PR updates will appear here."
                        } else {
                            "Sign in to receive security alerts, monitoring findings, and Draft PR updates."
                        },
                    )
                }
            } else {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(vertical = 4.dp),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "${state.unreadNotifications} unread",
                        color = OrionColors.TextSecondary,
                        fontSize = 13.sp,
                    )
                    if (state.unreadNotifications > 0) {
                        Button(
                            onClick = onMarkAllRead,
                            shape = CircleShape,
                            colors = ButtonDefaults.buttonColors(
                                containerColor = OrionColors.PillBg,
                                contentColor = OrionColors.TextPrimary,
                            ),
                        ) {
                            Text("Mark all read", fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                        }
                    }
                }
                LazyColumn(
                    contentPadding = PaddingValues(vertical = 8.dp),
                    verticalArrangement = Arrangement.spacedBy(10.dp),
                ) {
                    items(state.notifications, key = { it.id }) { item ->
                        NotificationCard(item = item, onClick = { onMarkRead(item.id) })
                    }
                }
            }
        }
    }
}

@Composable
private fun NotificationCard(item: NotificationItem, onClick: () -> Unit) {
    val accent = when (item.severity.lowercase()) {
        "critical" -> OrionColors.Critical
        "high" -> OrionColors.High
        "medium" -> OrionColors.Medium
        "low" -> OrionColors.Low
        else -> OrionColors.UpgradeAccent
    }
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(18.dp))
            .background(if (item.isRead) OrionColors.CardBg else OrionColors.CardBgElevated)
            .border(
                1.dp,
                if (item.isRead) OrionColors.PillBorder else accent.copy(alpha = 0.55f),
                RoundedCornerShape(18.dp),
            )
            .clickable(onClick = onClick)
            .padding(14.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = item.severity.ifBlank { "info" }.uppercase(),
                color = accent,
                fontSize = 11.sp,
                fontWeight = FontWeight.Bold,
            )
            Text(
                text = if (item.isRead) "Read" else "Unread",
                color = if (item.isRead) OrionColors.TextMuted else accent,
                fontSize = 11.sp,
                fontWeight = FontWeight.SemiBold,
            )
        }
        Spacer(modifier = Modifier.height(6.dp))
        Text(
            text = item.title.ifBlank { item.eventType.ifBlank { "ORION notification" } },
            color = OrionColors.TextPrimary,
            fontSize = 15.sp,
            fontWeight = FontWeight.SemiBold,
        )
        if (item.message.isNotBlank()) {
            Spacer(modifier = Modifier.height(4.dp))
            Text(
                text = item.message,
                color = OrionColors.TextSecondary,
                fontSize = 13.sp,
                lineHeight = 18.sp,
            )
        }
        val footer = listOfNotNull(item.createdAt, item.eventType.takeIf { it.isNotBlank() }).joinToString(" · ")
        if (footer.isNotBlank()) {
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = footer,
                color = OrionColors.TextMuted,
                fontSize = 11.sp,
                maxLines = 1,
                overflow = TextOverflow.Ellipsis,
            )
        }
    }
}

@Composable
fun AutomationsScreen(
    state: OrionUiState,
    onOpenDrawer: () -> Unit,
    onRefresh: () -> Unit,
    onUpdate: (RepositoryConsentInfo, UpdateAutomationRequest) -> Unit,
) {
    SubScreenScaffold(title = "Automations", onOpenDrawer = onOpenDrawer, onRefresh = onRefresh) {
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item { StatusBanner(state) }

            if (state.repos.isEmpty()) {
                item {
                    EmptyStateCard(
                        title = "No repositories enrolled",
                        body = "Connect your GitHub App and sync installations to toggle daily monitoring, diagnosis, repair, and Draft PR automation.",
                    )
                }
            } else {
                items(state.repos, key = { it.id }) { repo ->
                    CardBox {
                        Text(
                            text = repo.fullName,
                            color = OrionColors.TextPrimary,
                            fontSize = 16.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Spacer(modifier = Modifier.height(8.dp))
                        AutomationToggleRow("Monitoring", repo.enableMonitoring) {
                            onUpdate(repo, UpdateAutomationRequest(enableMonitoring = it))
                        }
                        AutomationToggleRow("Diagnosis", repo.enableDiagnosis) {
                            onUpdate(repo, UpdateAutomationRequest(enableDiagnosis = it))
                        }
                        AutomationToggleRow("Auto-repair", repo.enableRepair) {
                            onUpdate(repo, UpdateAutomationRequest(enableRepair = it))
                        }
                        AutomationToggleRow("Draft PR", repo.enableDraftPr) {
                            onUpdate(repo, UpdateAutomationRequest(enableDraftPr = it))
                        }
                        AutomationToggleRow("Require Approval", repo.requireApproval) {
                            onUpdate(repo, UpdateAutomationRequest(requireApproval = it))
                        }
                    }
                }
            }
        }
    }
}

@Composable
private fun AutomationToggleRow(label: String, checked: Boolean, onChange: (Boolean) -> Unit) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(vertical = 2.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.SpaceBetween,
    ) {
        Text(text = label, color = OrionColors.TextSecondary, fontSize = 14.sp)
        Switch(
            checked = checked,
            onCheckedChange = onChange,
            colors = SwitchDefaults.colors(
                checkedThumbColor = OrionColors.LimeInk,
                checkedTrackColor = OrionColors.Lime,
            ),
        )
    }
}

@Composable
fun EmptyStateCard(title: String, body: String) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(20.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, OrionColors.PillBorder, RoundedCornerShape(20.dp))
            .padding(20.dp),
    ) {
        Text(
            text = title,
            color = OrionColors.TextPrimary,
            fontSize = 16.sp,
            fontWeight = FontWeight.SemiBold,
        )
        Spacer(modifier = Modifier.height(8.dp))
        Text(
            text = body,
            color = OrionColors.TextSecondary,
            fontSize = 14.sp,
            lineHeight = 20.sp,
        )
    }
}
