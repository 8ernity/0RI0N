package com.orion.android.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.ChevronRight
import androidx.compose.material.icons.outlined.Code
import androidx.compose.material.icons.outlined.FactCheck
import androidx.compose.material.icons.outlined.Hub
import androidx.compose.material.icons.outlined.Keyboard
import androidx.compose.material.icons.outlined.Lock
import androidx.compose.material.icons.outlined.Memory
import androidx.compose.material.icons.outlined.Notifications
import androidx.compose.material.icons.outlined.Palette
import androidx.compose.material.icons.outlined.Person
import androidx.compose.material.icons.outlined.PhoneAndroid
import androidx.compose.material.icons.outlined.Psychology
import androidx.compose.material.icons.outlined.ReceiptLong
import androidx.compose.material.icons.outlined.Schedule
import androidx.compose.material.icons.outlined.Security
import androidx.compose.material.icons.outlined.Settings
import androidx.compose.material.icons.outlined.SmartToy
import androidx.compose.material.icons.outlined.Storage
import androidx.compose.material.icons.outlined.Terminal
import androidx.compose.material.icons.outlined.VpnKey
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.orion.android.ui.state.OrionDestination
import com.orion.android.ui.state.OrionUiState
import com.orion.android.ui.state.OrionViewModel
import com.orion.android.ui.theme.OrionColors
import com.orion.android.ui.theme.orionTextFieldColors

private enum class SettingsSection(
    val id: String,
    val title: String,
    val subtitle: String,
    val group: String,
    val icon: ImageVector,
) {
    PROFILE(
        "profile", "Account Profile", "Profile photo, display name, linked providers and workspaces",
        "Account", Icons.Outlined.Person,
    ),
    SECURITY_SESSIONS(
        "sessions", "Security & Sessions", "Active sessions, device sign-out and bulk revocation",
        "Account", Icons.Outlined.Lock,
    ),
    GENERAL(
        "general", "General", "Default mode, workspace/repo defaults, language and timestamps",
        "Preferences", Icons.Outlined.Settings,
    ),
    APPEARANCE(
        "appearance", "Appearance", "Theme presets, custom colors, contrast validation, density and motion",
        "Preferences", Icons.Outlined.Palette,
    ),
    NOTIFICATIONS(
        "notifications", "Notifications", "Delivery channels, event rules, quiet hours and repo overrides",
        "Preferences", Icons.Outlined.Notifications,
    ),
    PERSONALIZATION(
        "personalization", "Personalization", "Custom instructions, coding style, default model and shared workspace instructions",
        "Preferences", Icons.Outlined.Psychology,
    ),
    MEMORY_CONTEXT(
        "memory", "Memory & Context", "Personal, workspace and repository memory scopes, retention and exports",
        "Preferences", Icons.Outlined.Memory,
    ),
    SHORTCUTS(
        "shortcuts", "Keyboard Shortcuts", "Customize command key bindings and reset defaults",
        "Preferences", Icons.Outlined.Keyboard,
    ),
    GITHUB_REPOS(
        "github", "GitHub & Repositories", "GitHub OAuth, App installations and active repository selection",
        "Workspace & Automation", Icons.Outlined.Code,
    ),
    AUTONOMOUS_AGENTS(
        "agents", "Autonomous Agents", "Autonomy level, permissions, approval gates, limits and allowed workflows",
        "Workspace & Automation", Icons.Outlined.SmartToy,
    ),
    SECURITY_MONITORING(
        "monitoring", "Security Monitoring", "Scanner health, repo enrollment, branches, scanners and emergency disable",
        "Workspace & Automation", Icons.Outlined.Security,
    ),
    SANDBOX(
        "sandbox", "Sandbox & Execution", "Runtime isolation, resource limits, network policy and cleanup",
        "Workspace & Automation", Icons.Outlined.Terminal,
    ),
    MODELS_CREDENTIALS(
        "models", "Models & Credentials", "Provider credential status and default model routing",
        "Workspace & Automation", Icons.Outlined.VpnKey,
    ),
    DATA_MANAGEMENT(
        "data", "Data Management", "Sanitized exports, conversation archive/delete, retention and account deletion",
        "Data & Devices", Icons.Outlined.Storage,
    ),
    DEVICE_STORAGE(
        "device", "Device Storage", "Local storage policy, cache cleanup and registered devices",
        "Data & Devices", Icons.Outlined.PhoneAndroid,
    ),
    AUDIT_LOGS(
        "audit", "Audit Logs", "Filter workspace audit events and export JSON",
        "Data & Devices", Icons.Outlined.FactCheck,
    ),
    USAGE_BILLING(
        "usage", "Usage & Billing", "Activity counters, measured model cost and budget status",
        "Data & Devices", Icons.Outlined.ReceiptLong,
    ),
}

@Composable
fun SettingsScreen(
    state: OrionUiState,
    vm: OrionViewModel,
    onOpenDrawer: () -> Unit,
    onNavigate: (OrionDestination) -> Unit,
    onRefreshSettings: () -> Unit,
    onSaveBaseUrl: (String) -> Unit,
    onSaveSupabaseConfig: (String, String) -> Unit,
    onClearSupabaseConfig: () -> Unit,
    onOpenLogin: () -> Unit,
    onSignInWithToken: (String, String) -> Unit,
    onDevSignIn: (String) -> Unit,
    onSignOut: () -> Unit,
    onToggleDailyAlerts: (Boolean) -> Unit,
    onMarkAllRead: () -> Unit,
    onCheckHealth: () -> Unit,
) {
    var activeSectionId by remember { mutableStateOf<String?>(null) }
    val activeSection = SettingsSection.entries.firstOrNull { it.id == activeSectionId }

    // Account Profile uses its own image-1-style page (circular back arrow, centered
    // avatar/name, rounded info card and log-out row) instead of the generic sub-screen chrome.
    if (activeSection == SettingsSection.PROFILE) {
        BackHandler { activeSectionId = null }
        ProfileSettingsScreen(
            state = state,
            vm = vm,
            onBack = { activeSectionId = null },
        )
        return
    }

    if (activeSection != null) {
        BackHandler { activeSectionId = null }
        SubScreenScaffold(
            title = activeSection.title,
            onOpenDrawer = onOpenDrawer,
            onRefresh = onRefreshSettings,
        ) {
            Column(
                modifier = Modifier
                    .fillMaxSize()
                    .verticalScroll(rememberScrollState()),
                verticalArrangement = Arrangement.spacedBy(12.dp),
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .clickable { activeSectionId = null }
                        .padding(vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "← Back to Settings",
                        color = OrionColors.Lime,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
                Text(
                    text = activeSection.subtitle,
                    color = OrionColors.TextMuted,
                    fontSize = 12.sp,
                    lineHeight = 17.sp,
                )
                when (activeSection) {
                    SettingsSection.PROFILE -> ProfileSettingsScreen(state, vm, onBack = { activeSectionId = null })
                    SettingsSection.SECURITY_SESSIONS -> SecuritySessionsSection(state, vm)
                    SettingsSection.GENERAL -> GeneralSettingsSection(state, vm)
                    SettingsSection.APPEARANCE -> AppearanceSettingsSection(state, vm)
                    SettingsSection.NOTIFICATIONS -> NotificationsSettingsSection(state, vm, onNavigate)
                    SettingsSection.PERSONALIZATION -> PersonalizationSettingsSection(state, vm)
                    SettingsSection.MEMORY_CONTEXT -> MemoryContextSection(state, vm)
                    SettingsSection.SHORTCUTS -> ShortcutsSettingsSection(state, vm)
                    SettingsSection.GITHUB_REPOS -> GitHubRepositoriesSection(state, vm, onNavigate)
                    SettingsSection.AUTONOMOUS_AGENTS -> AutonomousAgentsSection(state, vm)
                    SettingsSection.SECURITY_MONITORING -> SecurityMonitoringSection(state, vm, onNavigate)
                    SettingsSection.SANDBOX -> SandboxExecutionSection(state, vm)
                    SettingsSection.MODELS_CREDENTIALS -> ModelsCredentialsSection(state, onNavigate)
                    SettingsSection.DATA_MANAGEMENT -> DataManagementSection(state, vm)
                    SettingsSection.DEVICE_STORAGE -> DeviceStorageSection(state, vm)
                    SettingsSection.AUDIT_LOGS -> AuditLogsSection(state, vm)
                    SettingsSection.USAGE_BILLING -> UsageBillingSection(state, vm)
                }
                Spacer(modifier = Modifier.height(24.dp))
            }
        }
        return
    }

    var urlInput by remember(state.baseUrl) { mutableStateOf(state.baseUrl.trimEnd('/')) }
    var supabaseUrlInput by remember(state.supabaseUrl) { mutableStateOf(state.supabaseUrl) }
    var supabaseKeyInput by remember(state.supabaseAnonKey) { mutableStateOf(state.supabaseAnonKey) }
    var emailInput by remember(state.userEmail) { mutableStateOf(state.userEmail) }
    var tokenInput by remember { mutableStateOf("") }
    var showDevLogin by remember { mutableStateOf(false) }
    var showSupabaseForm by remember(state.supabaseManual, state.supabaseUrl) {
        mutableStateOf(state.supabaseManual || state.supabaseUrl.isBlank())
    }

    val fieldColors = orionTextFieldColors()
    val configuredProviders = state.providers.count { it.hasApiKey }

    SubScreenScaffold(title = "Settings", onOpenDrawer = onOpenDrawer, onRefresh = onRefreshSettings) {
        Column(
            modifier = Modifier
                .fillMaxSize()
                .verticalScroll(rememberScrollState()),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            StatusBanner(state)
            SettingsFeedback(state)

            // Full 17-section settings registry
            SettingsSection.entries.map { it.group }.distinct().forEach { group ->
                CardBox {
                    Text(
                        text = group,
                        color = OrionColors.TextPrimary,
                        fontSize = 16.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    Spacer(modifier = Modifier.height(4.dp))
                    SettingsSection.entries.filter { it.group == group }.forEachIndexed { index, section ->
                        if (index > 0) {
                            HorizontalDivider(color = OrionColors.Divider, thickness = 1.dp)
                        }
                        SettingsLinkRow(
                            icon = section.icon,
                            title = section.title,
                            subtitle = section.subtitle,
                            onClick = { activeSectionId = section.id },
                        )
                    }
                }
            }

            // Integrations Hub
            CardBox {
                Text(
                    text = "Integrations & Controls",
                    color = OrionColors.TextPrimary,
                    fontSize = 16.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(modifier = Modifier.height(8.dp))

                SettingsLinkRow(
                    icon = Icons.Outlined.Code,
                    title = "GitHub App",
                    subtitle = when {
                        state.githubConnections.isNotEmpty() -> "@${state.githubConnections.first().githubUsername} · ${state.installations.size} install(s)"
                        state.githubHealth?.appConfigured == true -> "Ready to link"
                        else -> "Connect OAuth & install app"
                    },
                    onClick = { onNavigate(OrionDestination.GITHUB) },
                )
                HorizontalDivider(color = OrionColors.Divider, thickness = 1.dp)
                SettingsLinkRow(
                    icon = Icons.Outlined.Hub,
                    title = "AI Inference Providers",
                    subtitle = if (configuredProviders > 0) "$configuredProviders provider(s) configured" else "OpenAI, Anthropic, Gemini, Ollama...",
                    onClick = { onNavigate(OrionDestination.PROVIDERS) },
                )
                HorizontalDivider(color = OrionColors.Divider, thickness = 1.dp)
                SettingsLinkRow(
                    icon = Icons.Outlined.Psychology,
                    title = "Geniffy Shared Memory",
                    subtitle = state.memoryStatus?.activeProjectSpace ?: "View shared project space",
                    onClick = { onNavigate(OrionDestination.MEMORY) },
                )
                HorizontalDivider(color = OrionColors.Divider, thickness = 1.dp)
                SettingsLinkRow(
                    icon = Icons.Outlined.Schedule,
                    title = "Repo Automations",
                    subtitle = "${state.repos.count { it.enableMonitoring }} repo(s) monitoring active",
                    onClick = { onNavigate(OrionDestination.AUTOMATIONS) },
                )
                HorizontalDivider(color = OrionColors.Divider, thickness = 1.dp)
                SettingsLinkRow(
                    icon = Icons.Outlined.Security,
                    title = "Security Center",
                    subtitle = "${state.securityOverview.openFindings} open finding(s)",
                    onClick = { onNavigate(OrionDestination.SECURITY) },
                )
                HorizontalDivider(color = OrionColors.Divider, thickness = 1.dp)
                SettingsLinkRow(
                    icon = Icons.Outlined.Notifications,
                    title = "Notifications",
                    subtitle = if (state.unreadNotifications > 0) "${state.unreadNotifications} unread alert(s)" else "All caught up",
                    onClick = { onNavigate(OrionDestination.NOTIFICATIONS) },
                )
            }

            // Account / Authentication card
            CardBox {
                Text(
                    text = if (state.isAuthenticated) "Account Connected" else "Sign In",
                    color = OrionColors.TextPrimary,
                    fontSize = 16.sp,
                    fontWeight = FontWeight.SemiBold,
                )
                Spacer(modifier = Modifier.height(8.dp))

                if (state.isAuthenticated) {
                    val profile = state.profile
                    val displayName = profile?.displayName?.ifBlank { null } ?: state.userName.ifBlank { "ORION user" }
                    Text(
                        text = displayName,
                        color = OrionColors.TextPrimary,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.Medium,
                    )
                    val email = profile?.email?.ifBlank { null } ?: state.userEmail
                    if (email.isNotBlank()) {
                        Text(
                            text = email,
                            color = OrionColors.TextSecondary,
                            fontSize = 13.sp,
                        )
                    }
                    if (profile != null) {
                        Spacer(modifier = Modifier.height(6.dp))
                        val providers = buildList {
                            if (profile.signInProvider.isNotBlank()) add("via ${profile.signInProvider}")
                            if (profile.linkedProviders.isNotEmpty()) {
                                add("linked: ${profile.linkedProviders.joinToString(", ")}")
                            }
                        }.joinToString(" · ")
                        if (providers.isNotBlank()) {
                            Text(
                                text = providers,
                                color = OrionColors.TextMuted,
                                fontSize = 12.sp,
                            )
                        }
                        profile.githubUsername?.takeIf { it.isNotBlank() }?.let { username ->
                            Text(
                                text = "GitHub: @$username",
                                color = OrionColors.TextSecondary,
                                fontSize = 12.sp,
                            )
                        }
                        if (profile.workspaces.isNotEmpty()) {
                            Spacer(modifier = Modifier.height(4.dp))
                            Text(
                                text = "Workspaces: " + profile.workspaces.joinToString(", ") { "${it.workspaceName} (${it.role})" },
                                color = OrionColors.TextSecondary,
                                fontSize = 12.sp,
                                lineHeight = 17.sp,
                            )
                        }
                    }
                    Spacer(modifier = Modifier.height(12.dp))
                    Button(
                        onClick = onSignOut,
                        shape = CircleShape,
                        colors = ButtonDefaults.buttonColors(
                            containerColor = OrionColors.PillBg,
                            contentColor = OrionColors.Critical,
                        ),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text("Sign out", fontWeight = FontWeight.SemiBold)
                    }
                } else {
                    Text(
                        text = "Sign in with Google or email to sync chats, repositories, memory, approvals, and notifications.",
                        color = OrionColors.TextSecondary,
                        fontSize = 13.sp,
                        lineHeight = 18.sp,
                    )
                    Spacer(modifier = Modifier.height(12.dp))
                    Button(
                        onClick = onOpenLogin,
                        enabled = !state.isBusy,
                        shape = CircleShape,
                        colors = ButtonDefaults.buttonColors(
                            containerColor = OrionColors.Lime,
                            contentColor = OrionColors.LimeInk,
                            disabledContainerColor = OrionColors.PillBg,
                            disabledContentColor = OrionColors.TextSecondary,
                        ),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text(
                            text = if (state.isBusy) "Connecting..." else "Sign in with Google or email",
                            fontWeight = FontWeight.SemiBold,
                        )
                    }

                    Spacer(modifier = Modifier.height(8.dp))
                    Text(
                        text = if (showDevLogin) "Hide advanced sign-in" else "Advanced: bearer token / local dev sign-in",
                        color = OrionColors.TextMuted,
                        fontSize = 12.sp,
                        modifier = Modifier
                            .clickable { showDevLogin = !showDevLogin }
                            .padding(vertical = 4.dp),
                    )

                    if (showDevLogin) {
                        Spacer(modifier = Modifier.height(6.dp))
                        OutlinedTextField(
                            value = emailInput,
                            onValueChange = { emailInput = it },
                            label = { Text("Display name / Email") },
                            singleLine = true,
                            shape = RoundedCornerShape(14.dp),
                            colors = fieldColors,
                            modifier = Modifier.fillMaxWidth(),
                        )
                        Spacer(modifier = Modifier.height(8.dp))
                        OutlinedTextField(
                            value = tokenInput,
                            onValueChange = { tokenInput = it },
                            label = { Text("Bearer Token (leave blank for dev login)") },
                            singleLine = true,
                            visualTransformation = PasswordVisualTransformation(),
                            shape = RoundedCornerShape(14.dp),
                            colors = fieldColors,
                            modifier = Modifier.fillMaxWidth(),
                        )
                        Spacer(modifier = Modifier.height(10.dp))
                        Button(
                            onClick = {
                                if (tokenInput.isNotBlank()) {
                                    onSignInWithToken(tokenInput, emailInput)
                                } else {
                                    onDevSignIn(emailInput)
                                }
                            },
                            enabled = !state.isBusy,
                            shape = CircleShape,
                            colors = ButtonDefaults.buttonColors(
                                containerColor = OrionColors.PillBg,
                                contentColor = OrionColors.TextPrimary,
                            ),
                            modifier = Modifier.fillMaxWidth(),
                        ) {
                            Text(
                                text = if (state.isBusy) "Connecting..." else if (tokenInput.isNotBlank()) "Sign in with token" else "Dev sign-in (local backend only)",
                                fontWeight = FontWeight.SemiBold,
                            )
                        }
                    }
                }
            }

            // Supabase auth config card
            CardBox {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "Supabase Auth Config",
                        color = OrionColors.TextPrimary,
                        fontSize = 16.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    StatusPill(
                        text = when {
                            state.supabaseManual -> "Manual"
                            state.supabaseUrl.isNotBlank() -> "From backend"
                            else -> "Not set"
                        },
                        color = when {
                            state.supabaseManual -> OrionColors.UpgradeAccent
                            state.supabaseUrl.isNotBlank() -> OrionColors.Success
                            else -> OrionColors.High
                        },
                    )
                }
                Spacer(modifier = Modifier.height(6.dp))
                Text(
                    text = "Google and email sign-in use your Supabase project. If the backend config endpoint is rate-limited or offline, save the project URL and publishable anon key here.",
                    color = OrionColors.TextSecondary,
                    fontSize = 12.sp,
                    lineHeight = 17.sp,
                )
                Spacer(modifier = Modifier.height(8.dp))
                Text(
                    text = if (showSupabaseForm) "Hide Supabase fields" else "Edit Supabase URL & anon key",
                    color = OrionColors.UpgradeAccent,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                    modifier = Modifier
                        .clickable { showSupabaseForm = !showSupabaseForm }
                        .padding(vertical = 4.dp),
                )
                if (showSupabaseForm) {
                    Spacer(modifier = Modifier.height(8.dp))
                    OutlinedTextField(
                        value = supabaseUrlInput,
                        onValueChange = { supabaseUrlInput = it },
                        label = { Text("Supabase Project URL") },
                        placeholder = { Text("https://<project>.supabase.co") },
                        singleLine = true,
                        shape = RoundedCornerShape(14.dp),
                        colors = fieldColors,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Spacer(modifier = Modifier.height(8.dp))
                    OutlinedTextField(
                        value = supabaseKeyInput,
                        onValueChange = { supabaseKeyInput = it },
                        label = { Text("Supabase anon (publishable) key") },
                        singleLine = true,
                        visualTransformation = PasswordVisualTransformation(),
                        shape = RoundedCornerShape(14.dp),
                        colors = fieldColors,
                        modifier = Modifier.fillMaxWidth(),
                    )
                    Spacer(modifier = Modifier.height(10.dp))
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Button(
                            onClick = { onSaveSupabaseConfig(supabaseUrlInput, supabaseKeyInput) },
                            shape = CircleShape,
                            colors = ButtonDefaults.buttonColors(
                                containerColor = OrionColors.Lime,
                                contentColor = OrionColors.LimeInk,
                            ),
                            modifier = Modifier.weight(1f),
                        ) {
                            Text("Save Supabase", fontWeight = FontWeight.SemiBold)
                        }
                        if (state.supabaseManual) {
                            OutlinedButton(
                                onClick = { onClearSupabaseConfig() },
                                shape = CircleShape,
                                border = androidx.compose.foundation.BorderStroke(1.dp, OrionColors.PillBorder),
                                colors = ButtonDefaults.outlinedButtonColors(contentColor = OrionColors.TextSecondary),
                            ) {
                                Text("Reset")
                            }
                        }
                    }
                }
            }

            // Hosted backend connection card
            CardBox {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(
                        text = "Hosted Backend",
                        color = OrionColors.TextPrimary,
                        fontSize = 16.sp,
                        fontWeight = FontWeight.SemiBold,
                    )
                    StatusPill(
                        text = when (state.backendOnline) {
                            true -> "Online"
                            false -> "Unreachable"
                            null -> "Checking..."
                        },
                        color = when (state.backendOnline) {
                            true -> OrionColors.Success
                            false -> OrionColors.Critical
                            null -> OrionColors.TextMuted
                        },
                    )
                }

                Spacer(modifier = Modifier.height(10.dp))

                OutlinedTextField(
                    value = urlInput,
                    onValueChange = { urlInput = it },
                    label = { Text("API Base URL") },
                    singleLine = true,
                    shape = RoundedCornerShape(14.dp),
                    colors = fieldColors,
                    modifier = Modifier.fillMaxWidth(),
                )

                Spacer(modifier = Modifier.height(10.dp))

                Button(
                    onClick = { onSaveBaseUrl(urlInput) },
                    shape = CircleShape,
                    colors = ButtonDefaults.buttonColors(
                        containerColor = Color.White,
                        contentColor = OrionColors.Black,
                    ),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Text("Save & Test Connection", fontWeight = FontWeight.SemiBold)
                }
            }

            // Notifications card
            CardBox {
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = "Daily Alerts",
                            color = OrionColors.TextPrimary,
                            fontSize = 16.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                        Spacer(modifier = Modifier.height(2.dp))
                        Text(
                            text = "Poll backend in background · ${state.unreadNotifications} unread",
                            color = OrionColors.TextSecondary,
                            fontSize = 13.sp,
                        )
                    }
                    Switch(
                        checked = state.dailyAlertsEnabled,
                        onCheckedChange = onToggleDailyAlerts,
                        colors = SwitchDefaults.colors(
                            checkedThumbColor = OrionColors.LimeInk,
                            checkedTrackColor = OrionColors.Lime,
                        ),
                    )
                }

                Spacer(modifier = Modifier.height(8.dp))
                SettingsLinkRow(
                    icon = Icons.Outlined.Notifications,
                    title = "Open notifications",
                    subtitle = if (state.unreadNotifications > 0) "${state.unreadNotifications} unread" else "View all alerts",
                    onClick = { onNavigate(OrionDestination.NOTIFICATIONS) },
                )

                if (state.unreadNotifications > 0) {
                    Spacer(modifier = Modifier.height(4.dp))
                    Button(
                        onClick = onMarkAllRead,
                        shape = CircleShape,
                        colors = ButtonDefaults.buttonColors(
                            containerColor = OrionColors.PillBg,
                            contentColor = OrionColors.TextPrimary,
                        ),
                        modifier = Modifier.fillMaxWidth(),
                    ) {
                        Text("Mark all notifications read", fontWeight = FontWeight.SemiBold)
                    }
                }
            }

            Spacer(modifier = Modifier.height(24.dp))
        }
    }
}

@Composable
private fun SettingsLinkRow(
    icon: ImageVector,
    title: String,
    subtitle: String,
    onClick: () -> Unit,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clickable(onClick = onClick)
            .padding(vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Icon(
            imageVector = icon,
            contentDescription = title,
            tint = OrionColors.Lime,
            modifier = Modifier.size(22.dp),
        )
        Spacer(modifier = Modifier.width(14.dp))
        Column(modifier = Modifier.weight(1f)) {
            Text(
                text = title,
                color = OrionColors.TextPrimary,
                fontSize = 15.sp,
                fontWeight = FontWeight.Medium,
            )
            Text(
                text = subtitle,
                color = OrionColors.TextMuted,
                fontSize = 12.sp,
                lineHeight = 16.sp,
            )
        }
        Icon(
            imageVector = Icons.Outlined.ChevronRight,
            contentDescription = null,
            tint = OrionColors.TextMuted,
            modifier = Modifier.size(20.dp),
        )
    }
}
