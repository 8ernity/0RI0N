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
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.widthIn
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.CheckCircle
import androidx.compose.material.icons.outlined.Close
import androidx.compose.material.icons.outlined.DragHandle
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.ExpandMore
import androidx.compose.material.icons.outlined.Folder
import androidx.compose.material.icons.outlined.Security
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedButton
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
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalUriHandler
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.orion.android.data.model.DraftPrProposal
import com.orion.android.data.model.MessageResponse
import com.orion.android.data.model.MonitoringAlertPayload
import com.orion.android.data.model.RepositoryConsentInfo
import com.orion.android.data.model.VerificationInfo
import com.orion.android.ui.components.MarkdownText
import com.orion.android.ui.components.OrionComposerBar
import com.orion.android.ui.state.OrionDestination
import com.orion.android.ui.state.OrionUiState
import com.orion.android.ui.theme.OrionColors
import kotlinx.serialization.decodeFromString
import kotlinx.serialization.json.Json

private val chatJson = Json {
    ignoreUnknownKeys = true
    isLenient = true
    coerceInputValues = true
}

private fun MessageResponse.verificationInfo(): VerificationInfo? {
    val raw = verificationJson ?: return null
    return runCatching {
        chatJson.decodeFromString(VerificationInfo.serializer(), raw.toString())
    }.getOrNull()
}

@Composable
fun ChatScreen(
    state: OrionUiState,
    onOpenDrawer: () -> Unit,
    onNavigate: (OrionDestination) -> Unit,
    onComposerChange: (String) -> Unit,
    onSend: () -> Unit,
    onQuickPrompt: (String) -> Unit,
    onDismissBanner: () -> Unit,
    onSelectRepo: (RepositoryConsentInfo) -> Unit,
    onSelectModel: (String) -> Unit,
    onDecideDraftPr: (messageId: String, decision: String) -> Unit,
    onFixAlert: (messageId: String) -> Unit,
) {
    var showRepoDialog by remember { mutableStateOf(false) }
    var showModelDialog by remember { mutableStateOf(false) }
    val selectedRepoLabel = state.selectedRepoName
        ?.substringAfterLast("/")
        ?.ifBlank { state.selectedRepoName }
        ?: if (state.isAuthenticated) "Select repo" else "Connect"
    val fallbackModelLabel = state.providers
        .firstOrNull { it.hasApiKey && it.models.isNotEmpty() }
        ?.let { "${it.name}:${it.models.first()}" }
        ?: "Auto"
    val selectedModelLabel = state.selectedModel.ifBlank { fallbackModelLabel }
    val compactModelLabel = selectedModelLabel.substringAfterLast(":")

    if (showRepoDialog) {
        RepoSelectorDialog(
            state = state,
            onDismiss = { showRepoDialog = false },
            onSelectRepo = { repoItem ->
                showRepoDialog = false
                onSelectRepo(repoItem)
            },
            onManageRepos = {
                showRepoDialog = false
                onNavigate(OrionDestination.REPOS)
            },
        )
    }

    if (showModelDialog) {
        ModelSelectorDialog(
            state = state,
            onDismiss = { showModelDialog = false },
            onSelectModel = { fullModel ->
                showModelDialog = false
                onSelectModel(fullModel)
            },
            onManageModels = {
                showModelDialog = false
                onNavigate(OrionDestination.PROVIDERS)
            },
        )
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(OrionColors.Black)
            .statusBarsPadding()
            .navigationBarsPadding()
            .imePadding()
            .padding(horizontal = 16.dp),
    ) {
        // Top bar
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(top = 8.dp, bottom = 8.dp),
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
                    modifier = Modifier.size(22.dp),
                )
            }

            Spacer(modifier = Modifier.width(10.dp))

            Row(
                modifier = Modifier
                    .widthIn(max = 140.dp)
                    .clip(CircleShape)
                    .background(OrionColors.UpgradePillBg)
                    .clickable {
                        if (state.isAuthenticated) {
                            showRepoDialog = true
                        } else {
                            onNavigate(OrionDestination.SETTINGS)
                        }
                    }
                    .padding(horizontal = 12.dp, vertical = 10.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Icon(
                    imageVector = Icons.Outlined.Folder,
                    contentDescription = null,
                    tint = OrionColors.UpgradeAccent,
                    modifier = Modifier.size(16.dp),
                )
                Spacer(modifier = Modifier.width(6.dp))
                Text(
                    text = selectedRepoLabel,
                    color = OrionColors.UpgradeAccent,
                    fontSize = 14.sp,
                    fontWeight = FontWeight.SemiBold,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.weight(1f, fill = false),
                )
                Spacer(modifier = Modifier.width(4.dp))
                Icon(
                    imageVector = Icons.Outlined.ExpandMore,
                    contentDescription = "Change repository",
                    tint = OrionColors.UpgradeAccent,
                    modifier = Modifier.size(16.dp),
                )
            }

            Spacer(modifier = Modifier.weight(1f))

            // Model selector in the top-right corner (replaces the old refresh/new-chat button).
            Row(
                modifier = Modifier
                    .widthIn(max = 150.dp)
                    .clip(CircleShape)
                    .background(OrionColors.CardBg)
                    .border(1.dp, OrionColors.PillBorder, CircleShape)
                    .clickable {
                        if (state.isAuthenticated) {
                            showModelDialog = true
                        } else {
                            onNavigate(OrionDestination.SETTINGS)
                        }
                    }
                    .padding(horizontal = 10.dp, vertical = 9.dp),
                verticalAlignment = Alignment.CenterVertically,
            ) {
                Text(
                    text = compactModelLabel,
                    color = OrionColors.TextPrimary,
                    fontSize = 12.sp,
                    fontWeight = FontWeight.Medium,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.widthIn(max = 104.dp),
                )
                Spacer(modifier = Modifier.width(4.dp))
                Icon(
                    imageVector = Icons.Outlined.ExpandMore,
                    contentDescription = "Change AI model",
                    tint = OrionColors.TextSecondary,
                    modifier = Modifier.size(16.dp),
                )
            }
        }

        StatusBanner(state)

        // Main area: either empty state or chat messages
        if (state.messages.isEmpty()) {
            Spacer(modifier = Modifier.weight(1f))

            QuickActionRow(
                icon = Icons.Outlined.Security,
                text = "Scan repo for vulnerabilities",
                onClick = { onQuickPrompt("Scan this repository for vulnerabilities and summarize the highest severity issues.") },
            )
            Spacer(modifier = Modifier.height(14.dp))
            QuickActionRow(
                icon = Icons.Outlined.Edit,
                text = "Review or fix a bug",
                onClick = { onQuickPrompt("Check recent failures and help me prepare a safe fix with tests.") },
            )

            if (!state.bannerDismissed) {
                Spacer(modifier = Modifier.height(22.dp))
                ProactiveBannerCard(
                    isAuthenticated = state.isAuthenticated,
                    openFindings = state.securityOverview.openFindings,
                    onDismiss = onDismissBanner,
                    onCtaClick = {
                        if (state.isAuthenticated) {
                            onNavigate(OrionDestination.SECURITY)
                        } else {
                            onNavigate(OrionDestination.SETTINGS)
                        }
                    },
                )
            }

            Spacer(modifier = Modifier.height(18.dp))
        } else {
            LazyColumn(
                modifier = Modifier
                    .weight(1f)
                    .fillMaxWidth(),
                contentPadding = PaddingValues(vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                items(state.messages, key = { it.id }) { msg ->
                    MessageBubble(
                        message = msg,
                        draftPrBusy = state.draftPrBusyMessageId == msg.id,
                        fixBusy = state.fixingAlertMessageId == msg.id,
                        onDecideDraftPr = { decision -> onDecideDraftPr(msg.id, decision) },
                        onFixAlert = { onFixAlert(msg.id) },
                    )
                }
                if (state.isSending) {
                    item {
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            CircularProgressIndicator(
                                color = OrionColors.Lime,
                                strokeWidth = 2.dp,
                                modifier = Modifier.size(16.dp),
                            )
                            Spacer(modifier = Modifier.width(8.dp))
                            Text(
                                text = "ORION is working...",
                                color = OrionColors.TextSecondary,
                                fontSize = 13.sp,
                            )
                        }
                    }
                }
            }
        }

        // Bottom floating pill composer
        OrionComposerBar(
            text = state.composerText,
            onTextChange = onComposerChange,
            onSend = onSend,
            onAttachClick = { onNavigate(if (state.isAuthenticated) OrionDestination.REPOS else OrionDestination.SETTINGS) },
            isSending = state.isSending,
            modifier = Modifier.padding(bottom = 14.dp),
        )
    }
}

@Composable
private fun RepoSelectorDialog(
    state: OrionUiState,
    onDismiss: () -> Unit,
    onSelectRepo: (RepositoryConsentInfo) -> Unit,
    onManageRepos: () -> Unit,
) {
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = OrionColors.CardBg,
        titleContentColor = OrionColors.TextPrimary,
        textContentColor = OrionColors.TextSecondary,
        title = { Text("Select repository") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    text = "Changing the repository starts a new chat. The current conversation stays bound to its original repository.",
                    color = OrionColors.TextMuted,
                    fontSize = 12.sp,
                    lineHeight = 17.sp,
                )
                if (state.repos.isEmpty()) {
                    Text(
                        text = "No repositories connected yet. Connect a repository to give ORION context for chat.",
                        color = OrionColors.TextSecondary,
                        fontSize = 14.sp,
                    )
                } else {
                    LazyColumn(
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(max = 320.dp),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        items(state.repos) { repoItem ->
                            val selected = repoItem.id == state.selectedRepoId
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clip(RoundedCornerShape(10.dp))
                                    .background(if (selected) OrionColors.PillBg else Color.Transparent)
                                    .clickable { onSelectRepo(repoItem) }
                                    .padding(horizontal = 10.dp, vertical = 10.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Icon(
                                    imageVector = if (selected) Icons.Outlined.CheckCircle else Icons.Outlined.Folder,
                                    contentDescription = null,
                                    tint = if (selected) OrionColors.Lime else OrionColors.TextSecondary,
                                    modifier = Modifier.size(18.dp),
                                )
                                Spacer(modifier = Modifier.width(10.dp))
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(
                                        text = repoItem.fullName.ifBlank { "Unnamed repository" },
                                        color = OrionColors.TextPrimary,
                                        fontSize = 14.sp,
                                        fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                    )
                                    if (!repoItem.enabled) {
                                        Text(
                                            text = "Automation off",
                                            color = OrionColors.TextMuted,
                                            fontSize = 11.sp,
                                        )
                                    }
                                }
                            }
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = onManageRepos) {
                Text("Manage repositories", color = OrionColors.Lime)
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("Close", color = OrionColors.TextSecondary)
            }
        },
    )
}

@Composable
private fun ModelSelectorDialog(
    state: OrionUiState,
    onDismiss: () -> Unit,
    onSelectModel: (String) -> Unit,
    onManageModels: () -> Unit,
) {
    val configuredDefault = state.providers
        .firstOrNull { it.hasApiKey && it.models.isNotEmpty() }
        ?.let { "${it.name}:${it.models.first()}" }
        .orEmpty()
    val effectiveSelected = state.selectedModel.ifBlank { configuredDefault }
    AlertDialog(
        onDismissRequest = onDismiss,
        containerColor = OrionColors.CardBg,
        titleContentColor = OrionColors.TextPrimary,
        textContentColor = OrionColors.TextSecondary,
        title = { Text("Select AI model") },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(10.dp)) {
                Text(
                    text = if (state.activeSessionId.isNullOrBlank()) {
                        "Choose the model ORION uses for this chat."
                    } else {
                        "Choose the model ORION uses for this chat. Changing it updates the active conversation."
                    },
                    color = OrionColors.TextMuted,
                    fontSize = 12.sp,
                    lineHeight = 17.sp,
                )
                if (state.providers.isEmpty()) {
                    Text(
                        text = "No AI providers loaded yet. Open AI Models to configure a provider.",
                        color = OrionColors.TextSecondary,
                        fontSize = 14.sp,
                    )
                } else {
                    LazyColumn(
                        modifier = Modifier
                            .fillMaxWidth()
                            .heightIn(max = 360.dp),
                        verticalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        state.providers.forEach { provider ->
                            item(key = "provider-${provider.name}") {
                                Row(
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .padding(horizontal = 4.dp, vertical = 6.dp),
                                    horizontalArrangement = Arrangement.SpaceBetween,
                                    verticalAlignment = Alignment.CenterVertically,
                                ) {
                                    Text(
                                        text = provider.displayName.ifBlank { provider.name },
                                        color = OrionColors.TextSecondary,
                                        fontSize = 11.sp,
                                        fontWeight = FontWeight.SemiBold,
                                        maxLines = 1,
                                        overflow = TextOverflow.Ellipsis,
                                        modifier = Modifier.weight(1f),
                                    )
                                    Text(
                                        text = if (provider.hasApiKey) "Configured" else "No key",
                                        color = if (provider.hasApiKey) OrionColors.Lime else OrionColors.TextMuted,
                                        fontSize = 10.sp,
                                    )
                                }
                            }
                            if (provider.models.isEmpty()) {
                                item(key = "provider-empty-${provider.name}") {
                                    Text(
                                        text = "No models discovered",
                                        color = OrionColors.TextMuted,
                                        fontSize = 12.sp,
                                        modifier = Modifier.padding(horizontal = 8.dp, vertical = 4.dp),
                                    )
                                }
                            } else {
                                items(provider.models, key = { "${provider.name}:$it" }) { modelName ->
                                    val fullModel = "${provider.name}:$modelName"
                                    val selected = fullModel == effectiveSelected
                                    Row(
                                        modifier = Modifier
                                            .fillMaxWidth()
                                            .clip(RoundedCornerShape(10.dp))
                                            .background(if (selected) OrionColors.PillBg else Color.Transparent)
                                            .clickable { onSelectModel(fullModel) }
                                            .padding(horizontal = 10.dp, vertical = 9.dp),
                                        verticalAlignment = Alignment.CenterVertically,
                                    ) {
                                        Text(
                                            text = modelName,
                                            color = if (selected) OrionColors.TextPrimary else OrionColors.TextSecondary,
                                            fontSize = 13.sp,
                                            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal,
                                            maxLines = 1,
                                            overflow = TextOverflow.Ellipsis,
                                            modifier = Modifier.weight(1f),
                                        )
                                        if (selected) {
                                            Spacer(modifier = Modifier.width(8.dp))
                                            Icon(
                                                imageVector = Icons.Outlined.CheckCircle,
                                                contentDescription = "Selected model",
                                                tint = OrionColors.Lime,
                                                modifier = Modifier.size(16.dp),
                                            )
                                        }
                                    }
                                }
                            }
                        }
                    }
                }
            }
        },
        confirmButton = {
            TextButton(onClick = onManageModels) {
                Text("Manage models", color = OrionColors.Lime)
            }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) {
                Text("Close", color = OrionColors.TextSecondary)
            }
        },
    )
}

@Composable
private fun QuickActionRow(
    icon: ImageVector,
    text: String,
    onClick: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .clickable(onClick = onClick)
            .padding(horizontal = 8.dp, vertical = 10.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            imageVector = icon,
            contentDescription = null,
            tint = OrionColors.TextPrimary,
            modifier = Modifier.size(22.dp),
        )
        Spacer(modifier = Modifier.width(16.dp))
        Text(
            text = text,
            color = OrionColors.TextPrimary,
            fontSize = 16.sp,
            fontWeight = FontWeight.Normal,
        )
    }
}

@Composable
private fun ProactiveBannerCard(
    isAuthenticated: Boolean,
    openFindings: Int,
    onDismiss: () -> Unit,
    onCtaClick: () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(24.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, OrionColors.PillBorder, RoundedCornerShape(24.dp))
            .padding(18.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            verticalAlignment = Alignment.Top,
        ) {
            Box(
                modifier = Modifier
                    .size(44.dp)
                    .clip(RoundedCornerShape(14.dp))
                    .background(OrionColors.UpgradePillBg),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    imageVector = Icons.Outlined.Security,
                    contentDescription = null,
                    tint = OrionColors.Lime,
                    modifier = Modifier.size(24.dp),
                )
            }
            Spacer(modifier = Modifier.width(14.dp))
            Text(
                text = if (!isAuthenticated) {
                    "Connect your hosted ORION backend"
                } else if (openFindings > 0) {
                    "$openFindings open findings need review"
                } else {
                    "Daily repo monitoring is ready"
                },
                color = OrionColors.TextPrimary,
                fontSize = 16.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier
                    .weight(1f)
                    .padding(top = 6.dp),
            )
            Icon(
                imageVector = Icons.Outlined.Close,
                contentDescription = "Dismiss",
                tint = OrionColors.TextSecondary,
                modifier = Modifier
                    .size(22.dp)
                    .clickable(onClick = onDismiss),
            )
        }

        Spacer(modifier = Modifier.height(10.dp))

        Text(
            text = if (!isAuthenticated) {
                "Sign in to sync chats, run security scans, approve Draft PRs, and get daily mobile alerts."
            } else {
                "Monitor repositories in the background, review security alerts, and trigger fixes directly from your phone."
            },
            color = OrionColors.TextSecondary,
            fontSize = 14.sp,
            lineHeight = 20.sp,
        )

        Spacer(modifier = Modifier.height(16.dp))

        Button(
            onClick = onCtaClick,
            shape = CircleShape,
            colors = ButtonDefaults.buttonColors(
                containerColor = Color.White,
                contentColor = OrionColors.Black,
            ),
            modifier = Modifier
                .fillMaxWidth()
                .height(48.dp),
        ) {
            Text(
                text = if (!isAuthenticated) "Connect backend" else "Open Security Center",
                fontSize = 15.sp,
                fontWeight = FontWeight.SemiBold,
            )
        }
    }
}

@Composable
private fun MessageBubble(
    message: MessageResponse,
    draftPrBusy: Boolean,
    fixBusy: Boolean,
    onDecideDraftPr: (String) -> Unit,
    onFixAlert: () -> Unit,
) {
    val isUser = message.role.lowercase() == "user"
    val info = if (isUser) null else message.verificationInfo()
    val uriHandler = LocalUriHandler.current

    Column(
        modifier = Modifier.fillMaxWidth(),
        horizontalAlignment = if (isUser) Alignment.End else Alignment.Start,
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = if (isUser) Arrangement.End else Arrangement.Start,
        ) {
            val bubbleShape = RoundedCornerShape(18.dp)
            Box(
                modifier = Modifier
                    .then(
                        if (isUser) Modifier.widthIn(max = 310.dp) else Modifier.fillMaxWidth(),
                    )
                    .clip(bubbleShape)
                    .background(if (isUser) OrionColors.PillBg else OrionColors.CardBg.copy(alpha = 0.7f))
                    .border(
                        width = if (isUser) 1.dp else 1.dp,
                        color = if (isUser) OrionColors.PillBorder else OrionColors.PillBorder.copy(alpha = 0.5f),
                        shape = bubbleShape,
                    )
                    .padding(horizontal = if (isUser) 14.dp else 14.dp, vertical = 11.dp),
            ) {
                if (isUser) {
                    Text(
                        text = message.content,
                        color = OrionColors.TextPrimary,
                        fontSize = 15.sp,
                        lineHeight = 22.sp,
                    )
                } else {
                    MarkdownText(content = message.content)
                }
            }
        }

        if (info != null) {
            val hasBadge = info.geniffyMemory != null &&
                (info.geniffyMemory.degraded || info.geniffyMemory.briefingPresent || info.geniffyMemory.memoryCount > 0)
            if (hasBadge) {
                Spacer(modifier = Modifier.height(8.dp))
                GeniffyMemoryCard(info)
            }
            if (!info.testsStatus.isNullOrBlank() || info.durationMs != null) {
                Spacer(modifier = Modifier.height(6.dp))
                val duration = info.durationMs?.let { " · ${"%.1f".format(it / 1000.0)}s" }.orEmpty()
                Text(
                    text = listOfNotNull(info.testsStatus?.takeIf { it.isNotBlank() }?.let { "Tests: $it" }).joinToString("") + duration,
                    color = OrionColors.TextMuted,
                    fontSize = 11.sp,
                    modifier = Modifier.padding(horizontal = 4.dp),
                )
            }
            info.monitoringAlert?.let { alert ->
                Spacer(modifier = Modifier.height(8.dp))
                MonitoringAlertCard(
                    alert = alert,
                    busy = fixBusy,
                    onFix = onFixAlert,
                )
            }
            info.draftPrProposal?.let { proposal ->
                Spacer(modifier = Modifier.height(8.dp))
                DraftPrCard(
                    proposal = proposal,
                    busy = draftPrBusy,
                    onDecide = onDecideDraftPr,
                    onOpenUrl = { url -> runCatching { uriHandler.openUri(url) } },
                )
            }
        }
    }
}

@Composable
private fun GeniffyMemoryCard(info: VerificationInfo) {
    val memory = info.geniffyMemory ?: return
    val accent = if (memory.degraded) OrionColors.High else OrionColors.Success
    Column(
        modifier = Modifier
            .widthIn(max = 340.dp)
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, accent.copy(alpha = 0.4f), RoundedCornerShape(14.dp))
            .padding(horizontal = 12.dp, vertical = 9.dp),
    ) {
        Text(
            text = if (memory.degraded) "Shared memory unavailable (degraded)" else "Geniffy shared memory used",
            color = accent,
            fontSize = 12.sp,
            fontWeight = FontWeight.SemiBold,
        )
        val details = buildList {
            if (memory.memoryCount > 0) add("${memory.memoryCount} fact(s)")
            if (memory.briefingPresent) add("briefing")
            if (memory.failedAttemptsCount > 0) add("${memory.failedAttemptsCount} failed attempt(s)")
            if (memory.verifiedFixesCount > 0) add("${memory.verifiedFixesCount} verified fix(es)")
            if (memory.handoffsCount > 0) add("${memory.handoffsCount} handoff(s)")
        }.joinToString(" · ")
        if (details.isNotBlank()) {
            Spacer(modifier = Modifier.height(3.dp))
            Text(text = details, color = OrionColors.TextSecondary, fontSize = 11.sp)
        }
    }
}

@Composable
private fun DraftPrCard(
    proposal: DraftPrProposal,
    busy: Boolean,
    onDecide: (String) -> Unit,
    onOpenUrl: (String) -> Unit,
) {
    val status = proposal.status.lowercase()
    val isPending = status == "pending_approval"
    val isOpened = status == "opened"
    val accent = when {
        isOpened -> OrionColors.Success
        isPending -> OrionColors.Medium
        else -> OrionColors.TextMuted
    }
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, accent.copy(alpha = 0.45f), RoundedCornerShape(16.dp))
            .padding(14.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = proposal.title.ifBlank { "Draft PR proposal" },
                color = OrionColors.TextPrimary,
                fontSize = 14.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.weight(1f),
            )
            Spacer(modifier = Modifier.width(8.dp))
            StatusPill(
                text = when {
                    isOpened -> "Draft PR #${proposal.prNumber ?: ""}"
                    isPending -> "Awaiting Approval"
                    status == "rejected" -> "Rejected"
                    else -> status.ifBlank { "Proposal" }
                },
                color = accent,
            )
        }
        Spacer(modifier = Modifier.height(6.dp))
        val branchLine = buildString {
            if (proposal.repoFullName.isNotBlank()) append(proposal.repoFullName)
            if (proposal.headBranch.isNotBlank()) {
                if (isNotEmpty()) append(" · ")
                append("${proposal.headBranch} → ${proposal.baseBranch.ifBlank { "main" }}")
            }
        }
        if (branchLine.isNotBlank()) {
            Text(
                text = branchLine,
                color = OrionColors.TextSecondary,
                fontSize = 12.sp,
                fontFamily = FontFamily.Monospace,
            )
        }
        if (proposal.files.isNotEmpty()) {
            Spacer(modifier = Modifier.height(6.dp))
            proposal.files.take(8).forEach { file ->
                Text(
                    text = "${file.status.ifBlank { "modified" }}  ${file.path}",
                    color = OrionColors.TextSecondary,
                    fontSize = 11.sp,
                    fontFamily = FontFamily.Monospace,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            if (proposal.files.size > 8) {
                Text(
                    text = "+${proposal.files.size - 8} more file(s)",
                    color = OrionColors.TextMuted,
                    fontSize = 11.sp,
                )
            }
        }
        if (!proposal.testsStatus.isNullOrBlank()) {
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = "Tests: ${proposal.testsStatus}",
                color = if (proposal.testsStatus.lowercase().contains("fail")) OrionColors.High else OrionColors.Success,
                fontSize = 12.sp,
            )
        }
        if (!proposal.diffPreview.isNullOrBlank() && isPending) {
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = proposal.diffPreview.take(700),
                color = OrionColors.TextMuted,
                fontSize = 11.sp,
                fontFamily = FontFamily.Monospace,
                lineHeight = 15.sp,
                maxLines = 10,
                overflow = TextOverflow.Ellipsis,
            )
        }
        if (isPending) {
            Spacer(modifier = Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = { onDecide("approve") },
                    enabled = !busy,
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = OrionColors.Lime,
                        contentColor = OrionColors.LimeInk,
                    ),
                    modifier = Modifier.weight(1f),
                ) {
                    if (busy) {
                        CircularProgressIndicator(
                            color = OrionColors.LimeInk,
                            strokeWidth = 2.dp,
                            modifier = Modifier.size(14.dp),
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                    }
                    Text("Approve & Open PR", fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                }
                OutlinedButton(
                    onClick = { onDecide("reject") },
                    enabled = !busy,
                    shape = CircleShape,
                    border = androidx.compose.foundation.BorderStroke(1.dp, OrionColors.PillBorder),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = OrionColors.TextSecondary),
                ) {
                    Text("Reject", fontSize = 12.sp, fontWeight = FontWeight.SemiBold)
                }
            }
        }
        if (isOpened && !proposal.prUrl.isNullOrBlank()) {
            Spacer(modifier = Modifier.height(8.dp))
            Text(
                text = "Open Draft PR #${proposal.prNumber ?: ""} on GitHub →",
                color = OrionColors.Success,
                fontSize = 13.sp,
                fontWeight = FontWeight.Medium,
                modifier = Modifier
                    .clickable { onOpenUrl(proposal.prUrl) }
                    .padding(vertical = 4.dp),
            )
        }
    }
}

@Composable
private fun MonitoringAlertCard(
    alert: MonitoringAlertPayload,
    busy: Boolean,
    onFix: () -> Unit,
) {
    val isDetected = alert.status.lowercase() == "detected"
    val hasCritical = alert.criticalCount > 0
    val accent = if (isDetected) {
        if (hasCritical) OrionColors.Critical else OrionColors.High
    } else {
        OrionColors.Success
    }
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(16.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, accent.copy(alpha = 0.45f), RoundedCornerShape(16.dp))
            .padding(14.dp),
    ) {
        Row(
            modifier = Modifier.fillMaxWidth(),
            horizontalArrangement = Arrangement.SpaceBetween,
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Text(
                text = "${alert.repoFullName.ifBlank { "Repository" }} — ${alert.findingsCount} vulnerability finding(s)",
                color = OrionColors.TextPrimary,
                fontSize = 14.sp,
                fontWeight = FontWeight.SemiBold,
                modifier = Modifier.weight(1f),
            )
            Spacer(modifier = Modifier.width(8.dp))
            StatusPill(
                text = when {
                    isDetected -> "Action Recommended"
                    alert.status.equals("resolved", ignoreCase = true) -> "Resolved"
                    else -> "Fix Prepared"
                },
                color = accent,
            )
        }
        val counts = buildList {
            if (alert.criticalCount > 0) add("Critical ${alert.criticalCount}")
            if (alert.highCount > 0) add("High ${alert.highCount}")
            if (alert.mediumCount > 0) add("Medium ${alert.mediumCount}")
            if (alert.lowCount > 0) add("Low ${alert.lowCount}")
            if (alert.branch.isNotBlank()) add("branch ${alert.branch}")
        }.joinToString(" · ")
        if (counts.isNotBlank()) {
            Spacer(modifier = Modifier.height(5.dp))
            Text(text = counts, color = OrionColors.TextSecondary, fontSize = 12.sp)
        }
        if (isDetected) {
            Spacer(modifier = Modifier.height(10.dp))
            Button(
                onClick = onFix,
                enabled = !busy,
                shape = CircleShape,
                colors = ButtonDefaults.buttonColors(
                    containerColor = OrionColors.Critical,
                    contentColor = OrionColors.Black,
                ),
                modifier = Modifier.fillMaxWidth(),
            ) {
                if (busy) {
                    CircularProgressIndicator(
                        color = OrionColors.Black,
                        strokeWidth = 2.dp,
                        modifier = Modifier.size(14.dp),
                    )
                    Spacer(modifier = Modifier.width(8.dp))
                }
                Text(
                    text = if (busy) "Analyzing & Preparing Fix..." else "Fix with ORION",
                    fontSize = 13.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }
    }
}
