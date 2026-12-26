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
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.orion.android.data.model.ProviderInfo
import com.orion.android.ui.state.OrionUiState
import com.orion.android.ui.theme.OrionColors
import com.orion.android.ui.theme.orionTextFieldColors

@Composable
fun GitHubScreen(
    state: OrionUiState,
    onOpenDrawer: () -> Unit,
    onRefresh: () -> Unit,
    onConnectOAuth: () -> Unit,
    onDisconnect: (String) -> Unit,
    onInstallApp: () -> Unit,
    onSyncInstallations: () -> Unit,
) {
    SubScreenScaffold(title = "GitHub App", onOpenDrawer = onOpenDrawer, onRefresh = onRefresh) {
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(12.dp),
        ) {
            item { StatusBanner(state) }

            // Backend GitHub App Health Card
            item {
                val h = state.githubHealth
                val error = state.githubError
                val checked = h != null
                val statusText = when {
                    state.githubLoading && !checked -> "Checking..."
                    h?.appConfigured == true -> "Configured"
                    !checked && error != null -> "Unavailable"
                    !checked -> "Not checked"
                    else -> "Needs Setup"
                }
                val statusColor = when {
                    state.githubLoading && !checked -> OrionColors.TextMuted
                    h?.appConfigured == true -> OrionColors.Success
                    !checked && error != null -> OrionColors.Critical
                    else -> OrionColors.Medium
                }
                CardBox {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Text(
                            text = "App Configuration",
                            color = OrionColors.TextPrimary,
                            fontSize = 16.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                        StatusPill(
                            text = statusText,
                            color = statusColor,
                        )
                    }
                    Spacer(modifier = Modifier.height(6.dp))
                    when {
                        state.githubLoading && !checked -> {
                            Text(
                                text = "Checking GitHub configuration...",
                                color = OrionColors.TextSecondary,
                                fontSize = 13.sp,
                                lineHeight = 19.sp,
                            )
                        }
                        !checked && error != null -> {
                            Text(
                                text = "Could not load GitHub status: $error",
                                color = OrionColors.TextSecondary,
                                fontSize = 13.sp,
                                lineHeight = 19.sp,
                            )
                            TextButton(onClick = onRefresh) {
                                Text("Retry", color = OrionColors.Lime, fontWeight = FontWeight.SemiBold)
                            }
                        }
                        !checked -> {
                            Text(
                                text = "GitHub configuration has not been checked yet. Tap refresh to check.",
                                color = OrionColors.TextSecondary,
                                fontSize = 13.sp,
                                lineHeight = 19.sp,
                            )
                        }
                        else -> {
                            Text(
                                text = buildString {
                                    append("OAuth: ${if (h?.oauthConfigured == true) "Ready" else "Missing"}")
                                    append("  ·  App: ${if (h?.appConfigured == true) "Ready" else "Missing"}")
                                    if (!h?.appSlug.isNullOrBlank()) append("\nSlug: ${h?.appSlug}")
                                    if (!h?.message.isNullOrBlank()) append("\n${h?.message}")
                                    if (!error.isNullOrBlank()) append("\nRefresh failed: $error")
                                },
                                color = OrionColors.TextSecondary,
                                fontSize = 13.sp,
                                lineHeight = 19.sp,
                            )
                        }
                    }
                }
            }

            // GitHub OAuth account connections
            item {
                CardBox {
                    Text(
                        text = "GitHub Account (OAuth)",
                        color = OrionColors.TextPrimary,
                        fontSize = 16.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Spacer(modifier = Modifier.height(8.dp))

                    if (state.githubConnections.isEmpty()) {
                        Text(
                            text = when {
                                state.githubLoading && state.githubHealth == null ->
                                    "Loading GitHub account..."
                                state.githubError != null && state.githubHealth == null ->
                                    "GitHub status unavailable: ${state.githubError}"
                                state.isAuthenticated -> "No GitHub account linked yet."
                                else -> "Sign in from Settings first."
                            },
                            color = OrionColors.TextSecondary,
                            fontSize = 13.sp,
                        )
                    } else {
                        state.githubConnections.forEach { conn ->
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(vertical = 6.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(
                                        text = "@${conn.githubUsername}",
                                        color = OrionColors.TextPrimary,
                                        fontSize = 15.sp,
                                        fontWeight = FontWeight.SemiBold,
                                    )
                                    Text(
                                        text = if (conn.active) "Connected" else "Inactive",
                                        color = if (conn.active) OrionColors.Success else OrionColors.TextMuted,
                                        fontSize = 12.sp,
                                    )
                                }
                                Button(
                                    onClick = { onDisconnect(conn.id) },
                                    shape = CircleShape,
                                    colors = ButtonDefaults.buttonColors(
                                        containerColor = OrionColors.PillBg,
                                        contentColor = OrionColors.Critical,
                                    ),
                                ) {
                                    Text("Disconnect", fontSize = 12.sp)
                                }
                            }
                        }
                    }

                    Spacer(modifier = Modifier.height(10.dp))
                    Button(
                        onClick = onConnectOAuth,
                        enabled = !state.isBusy,
                        shape = CircleShape,
                        colors = ButtonDefaults.buttonColors(
                            containerColor = OrionColors.Lime,
                            contentColor = OrionColors.LimeInk,
                        ),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            text = when {
                                state.isBusy -> "Opening GitHub..."
                                !state.isAuthenticated -> "Sign in to Connect GitHub"
                                state.githubConnections.isEmpty() -> "Connect GitHub"
                                else -> "Re-authorize GitHub"
                            },
                            fontWeight = FontWeight.SemiBold,
                        )
                    }
                }
            }

            // GitHub App Installations
            item {
                CardBox {
                    Text(
                        text = "GitHub App Installations",
                        color = OrionColors.TextPrimary,
                        fontSize = 16.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Spacer(modifier = Modifier.height(8.dp))

                    if (state.installations.isEmpty()) {
                        Text(
                            text = when {
                                state.githubLoading && state.githubHealth == null ->
                                    "Loading GitHub installations..."
                                state.githubError != null && state.githubHealth == null ->
                                    "GitHub status unavailable: ${state.githubError}"
                                else ->
                                    "No installations synced yet. Install the GitHub App on your account/org, then tap Sync."
                            },
                            color = OrionColors.TextSecondary,
                            fontSize = 13.sp,
                        )
                    } else {
                        state.installations.forEach { inst ->
                            Row(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(vertical = 6.dp),
                                verticalAlignment = Alignment.CenterVertically,
                            ) {
                                Column(modifier = Modifier.weight(1f)) {
                                    Text(
                                        text = inst.installationOwner ?: "Installation #${inst.githubInstallationId}",
                                        color = OrionColors.TextPrimary,
                                        fontSize = 15.sp,
                                        fontWeight = FontWeight.SemiBold,
                                    )
                                    Text(
                                        text = "${inst.accountType} · ID ${inst.githubInstallationId}",
                                        color = OrionColors.TextMuted,
                                        fontSize = 12.sp,
                                    )
                                }
                                StatusPill(
                                    text = if (inst.verified) "Verified" else if (inst.active) "Active" else "Pending",
                                    color = if (inst.active) OrionColors.Success else OrionColors.Medium,
                                )
                            }
                        }
                    }

                    Spacer(modifier = Modifier.height(10.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                        Button(
                            onClick = onInstallApp,
                            enabled = !state.isBusy,
                            shape = CircleShape,
                            colors = ButtonDefaults.buttonColors(
                                containerColor = Color.White,
                                contentColor = OrionColors.Black,
                            ),
                            modifier = Modifier.weight(1f),
                        ) {
                            Text("Install App", fontWeight = FontWeight.SemiBold)
                        }
                        Button(
                            onClick = onSyncInstallations,
                            enabled = !state.isBusy,
                            shape = CircleShape,
                            colors = ButtonDefaults.buttonColors(
                                containerColor = OrionColors.PillBg,
                                contentColor = OrionColors.TextPrimary,
                            ),
                            modifier = Modifier.weight(1f),
                        ) {
                            Text("Sync Owned", fontWeight = FontWeight.SemiBold)
                        }
                    }
                }
            }
        }
    }
}

@Composable
fun ProvidersScreen(
    state: OrionUiState,
    onOpenDrawer: () -> Unit,
    onRefresh: () -> Unit,
    onConfigure: (provider: String, apiKey: String, baseUrl: String, accountId: String) -> Unit,
    onTest: (provider: String, apiKey: String, baseUrl: String, model: String?) -> Unit,
    onDiscover: (provider: String) -> Unit,
    onRemove: (provider: String) -> Unit,
) {
    var expandedProvider by remember { mutableStateOf<String?>(null) }

    SubScreenScaffold(title = "AI Models", onOpenDrawer = onOpenDrawer, onRefresh = onRefresh) {
        LazyColumn(
            modifier = Modifier.fillMaxSize(),
            contentPadding = PaddingValues(vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(10.dp),
        ) {
            item { StatusBanner(state) }

            if (state.providers.isEmpty()) {
                item {
                    EmptyStateCard(
                        title = "No providers loaded",
                        body = if (state.isAuthenticated) {
                            "Tap refresh to fetch the AI inference catalog from your hosted ORION backend."
                        } else {
                            "Sign in from Settings first to configure OpenAI, Anthropic, Gemini, OpenRouter, Ollama, and more."
                        },
                    )
                }
            } else {
                items(state.providers, key = { it.name }) { provider ->
                    ProviderCard(
                        provider = provider,
                        expanded = expandedProvider == provider.name,
                        isTesting = state.testingProvider == provider.name,
                        onToggleExpand = {
                            expandedProvider = if (expandedProvider == provider.name) null else provider.name
                        },
                        onConfigure = onConfigure,
                        onTest = onTest,
                        onDiscover = onDiscover,
                        onRemove = onRemove,
                    )
                }
            }
        }
    }
}

@Composable
private fun ProviderCard(
    provider: ProviderInfo,
    expanded: Boolean,
    isTesting: Boolean,
    onToggleExpand: () -> Unit,
    onConfigure: (String, String, String, String) -> Unit,
    onTest: (String, String, String, String?) -> Unit,
    onDiscover: (String) -> Unit,
    onRemove: (String) -> Unit,
) {
    var apiKey by remember(provider.name) { mutableStateOf("") }
    var baseUrl by remember(provider.name, provider.configuredBaseUrl) {
        mutableStateOf(provider.configuredBaseUrl ?: provider.defaultBaseUrl.orEmpty())
    }
    var accountId by remember(provider.name, provider.configuredAccountId) {
        mutableStateOf(provider.configuredAccountId.orEmpty())
    }

    val fieldColors = orionTextFieldColors()

    CardBox(
        borderColor = if (provider.hasApiKey) OrionColors.Lime.copy(alpha = 0.5f) else OrionColors.PillBorder,
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .clickable(onClick = onToggleExpand),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(modifier = Modifier.weight(1f)) {
                Text(
                    text = provider.displayName.ifBlank { provider.name },
                    color = OrionColors.TextPrimary,
                    fontSize = 15.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(modifier = Modifier.height(2.dp))
                Text(
                    text = "Default: ${provider.defaultModel.ifBlank { "—" }} · ${provider.models.size} models",
                    color = OrionColors.TextMuted,
                    fontSize = 12.sp,
                    maxLines = 1,
                    overflow = TextOverflow.Ellipsis,
                )
            }
            StatusPill(
                text = when {
                    provider.lastTestOk == true -> "Verified"
                    provider.hasApiKey -> "Configured"
                    else -> "Setup"
                },
                color = when {
                    provider.lastTestOk == true -> OrionColors.Success
                    provider.hasApiKey -> OrionColors.Lime
                    else -> OrionColors.TextMuted
                },
            )
        }

        if (!provider.lastTestMessage.isNullOrBlank()) {
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = provider.lastTestMessage,
                color = if (provider.lastTestOk == true) OrionColors.Success else OrionColors.High,
                fontSize = 12.sp,
            )
        }

        if (expanded) {
            Spacer(modifier = Modifier.height(12.dp))
            if (provider.setupHint.isNotBlank()) {
                Text(
                    text = provider.setupHint,
                    color = OrionColors.TextSecondary,
                    fontSize = 12.sp,
                )
                Spacer(modifier = Modifier.height(8.dp))
            }

            OutlinedTextField(
                value = apiKey,
                onValueChange = { apiKey = it },
                label = {
                    Text(
                        if (provider.hasApiKey) "New API Key (leave blank to keep)" else "API Key",
                    )
                },
                visualTransformation = PasswordVisualTransformation(),
                singleLine = true,
                shape = RoundedCornerShape(14.dp),
                colors = fieldColors,
                modifier = Modifier.fillMaxWidth(),
            )

            if (provider.allowCustomBaseUrl || !provider.defaultBaseUrl.isNullOrBlank()) {
                Spacer(modifier = Modifier.height(8.dp))
                OutlinedTextField(
                    value = baseUrl,
                    onValueChange = { baseUrl = it },
                    label = { Text("Base URL") },
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    colors = fieldColors,
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            if (provider.requiredFields.contains("account_id")) {
                Spacer(modifier = Modifier.height(8.dp))
                OutlinedTextField(
                    value = accountId,
                    onValueChange = { accountId = it },
                    label = { Text("Account ID") },
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    colors = fieldColors,
                    modifier = Modifier.fillMaxWidth(),
                )
            }

            Spacer(modifier = Modifier.height(10.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = { onConfigure(provider.name, apiKey, baseUrl, accountId) },
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = OrionColors.Lime,
                        contentColor = OrionColors.LimeInk,
                    ),
                    modifier = Modifier.weight(1f),
                ) {
                    Text("Save", fontWeight = FontWeight.SemiBold)
                }
                Button(
                    onClick = { onTest(provider.name, apiKey, baseUrl, provider.defaultModel.ifBlank { null }) },
                    enabled = !isTesting,
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = Color.White,
                        contentColor = OrionColors.Black,
                    ),
                    modifier = Modifier.weight(1f),
                ) {
                    Text(if (isTesting) "Testing..." else "Test", fontWeight = FontWeight.SemiBold)
                }
            }

            Spacer(modifier = Modifier.height(8.dp))
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Button(
                    onClick = { onDiscover(provider.name) },
                    enabled = provider.hasApiKey && !isTesting,
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = OrionColors.PillBg,
                        contentColor = OrionColors.TextPrimary,
                    ),
                    modifier = Modifier.weight(1f),
                ) {
                    Text("Discover Models", fontSize = 12.sp)
                }
                if (provider.hasApiKey) {
                    Button(
                        onClick = { onRemove(provider.name) },
                        shape = CircleShape,
                        colors = ButtonDefaults.buttonColors(
                            containerColor = OrionColors.PillBg,
                            contentColor = OrionColors.Critical,
                        ),
                    ) {
                        Text("Remove", fontSize = 12.sp)
                    }
                }
            }
        }
    }
}

@Composable
fun CardBox(
    borderColor: Color = OrionColors.PillBorder,
    content: @Composable () -> Unit,
) {
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(20.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, borderColor, RoundedCornerShape(20.dp))
            .padding(16.dp),
    ) {
        content()
    }
}

@Composable
fun StatusPill(text: String, color: Color) {
    Box(
        modifier = Modifier
            .clip(CircleShape)
            .background(color.copy(alpha = 0.16f))
            .padding(horizontal = 10.dp, vertical = 4.dp),
    ) {
        Text(
            text = text,
            color = color,
            fontSize = 11.sp,
            fontWeight = FontWeight.SemiBold,
        )
    }
}

@Composable
fun StatusBanner(state: OrionUiState) {
    if (!state.statusMessage.isNullOrBlank()) {
        Text(
            text = state.statusMessage,
            color = OrionColors.Success,
            fontSize = 13.sp,
            modifier = Modifier.padding(vertical = 2.dp),
        )
    }
    if (!state.errorMessage.isNullOrBlank()) {
        Text(
            text = state.errorMessage,
            color = OrionColors.Critical,
            fontSize = 13.sp,
            modifier = Modifier.padding(vertical = 2.dp),
        )
    }
}
