package com.orion.android.ui.screens

import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.AlertDialog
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
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.orion.android.data.model.DeviceRegistrationItem
import com.orion.android.data.model.ExportJobSummary
import com.orion.android.data.model.MemoryScopeConfig
import com.orion.android.data.model.SettingsDefaults
import com.orion.android.data.model.boolOr
import com.orion.android.data.model.displayJson
import com.orion.android.data.model.doubleOr
import com.orion.android.data.model.intOr
import com.orion.android.data.model.jsonStringList
import com.orion.android.data.model.nullableStr
import com.orion.android.data.model.objOrEmpty
import com.orion.android.data.model.strListOr
import com.orion.android.data.model.strOr
import com.orion.android.ui.state.OrionDestination
import com.orion.android.ui.state.OrionUiState
import com.orion.android.ui.state.OrionViewModel
import com.orion.android.ui.theme.OrionColors
import com.orion.android.ui.theme.orionTextFieldColors
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.util.Locale

@Composable
private fun NumericSettingField(
    title: String,
    description: String?,
    serverValue: String,
    enabled: Boolean,
    onSave: (String) -> String?,
    keyboardType: KeyboardType = KeyboardType.Number,
    placeholder: String? = null,
) {
    var text by remember(serverValue) { mutableStateOf(serverValue) }
    var error by remember { mutableStateOf<String?>(null) }
    Column(
        modifier = Modifier.fillMaxWidth(),
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        SettingField(
            title = title,
            value = text,
            onValueChange = {
                text = it
                error = null
            },
            description = description,
            placeholder = placeholder,
            enabled = enabled,
            keyboardType = keyboardType,
        )
        if (error != null) {
            Text(text = error!!, color = OrionColors.Critical, fontSize = 12.sp)
        }
        SettingSecondaryButton(
            text = "Save",
            onClick = { error = onSave(text) },
            enabled = enabled,
        )
    }
}

// =========================================================================
// Memory & Context
// =========================================================================

@Composable
fun MemoryContextSection(state: OrionUiState, vm: OrionViewModel) {
    val settings = state.memorySettings
    val status = state.memoryStatus
    val busy = state.settingsBusy?.startsWith("memory_") == true

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!state.isAuthenticated) {
            SettingBanner("Sign in to configure and export ORION memory scopes.")
        }
        SettingsSectionCard(
            title = "Memory Backend",
            description = "Shared Geniffy memory backend status and configured scopes.",
        ) {
            SettingValueRow(
                label = "Backend",
                value = when {
                    settings == null -> "Not loaded"
                    settings.backendEnabled -> "Enabled"
                    else -> "Disabled"
                },
            )
            SettingValueRow(
                label = "Configuration",
                value = when {
                    settings == null -> "Unknown"
                    settings.configured -> "Configured"
                    else -> "Not configured"
                },
            )
            if (!settings?.environment.isNullOrBlank()) {
                SettingValueRow(label = "Environment", value = settings?.environment.orEmpty())
            }
            SettingValueRow(
                label = "Active Project Space",
                value = status?.activeProjectSpace?.takeIf { it.isNotBlank() } ?: "Not assigned",
            )
            SettingValueRow(
                label = "Repository Scope",
                value = settings?.repoId?.takeIf { it.isNotBlank() } ?: state.selectedRepoName ?: "No repository selected",
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SettingSecondaryButton(
                    text = "Refresh Memory",
                    onClick = {
                        vm.refreshMemorySettings()
                        vm.refreshMemory()
                    },
                    enabled = state.isAuthenticated && !busy,
                    modifier = Modifier.weight(1f),
                )
                SettingSecondaryButton(
                    text = "Open Memory",
                    onClick = { vm.navigate(OrionDestination.MEMORY) },
                    enabled = state.isAuthenticated,
                    modifier = Modifier.weight(1f),
                )
            }
        }
        val scopes = listOf(
            Triple("user", "Personal Memory", "Saved facts and preferences across your ORION sessions."),
            Triple("workspace", "Workspace Memory", "Shared context for workspace members. Requires workspace admin to update."),
            Triple("repository", "Repository Memory", "Project-specific context for the selected repository. Requires maintainer/admin to update."),
        )
        scopes.forEach { (scopeKey, title, description) ->
            MemoryScopeCard(
                scope = scopeKey,
                title = title,
                description = description,
                config = settings?.scopes?.get(scopeKey),
                state = state,
                vm = vm,
            )
        }
    }
}

@Composable
private fun MemoryScopeCard(
    scope: String,
    title: String,
    description: String,
    config: MemoryScopeConfig?,
    state: OrionUiState,
    vm: OrionViewModel,
) {
    val active = config ?: MemoryScopeConfig(scope = scope)
    val busyKey = "memory_settings:$scope"
    val exportKey = "memory_export:$scope"
    val busy = state.settingsBusy == busyKey
    val enabled = state.isAuthenticated && !busy
    val workspaceId = if (scope == "user") null else state.activeWorkspaceId
    val repoId = if (scope == "repository") state.selectedRepoId else null

    SettingsSectionCard(title = title, description = description) {
        SettingToggleRow(
            title = "Enable $scope memory",
            description = if (config == null) "No saved configuration yet. Saving a toggle creates it." else "Stored with space ${active.spaceId.ifBlank { "unassigned" }}.",
            checked = active.enabled,
            enabled = enabled,
            onCheckedChange = { checked ->
                vm.updateMemorySettings(scope, workspaceId, repoId, enabled = checked)
            },
        )
        SettingToggleRow(
            title = "Auto-retrieve",
            description = "Inject relevant memory into agent context automatically.",
            checked = active.autoRetrieve,
            enabled = enabled && active.enabled,
            onCheckedChange = { checked ->
                vm.updateMemorySettings(scope, workspaceId, repoId, autoRetrieve = checked)
            },
        )
        SettingToggleRow(
            title = "Auto-save",
            description = "Propose or store new memory from conversations.",
            checked = active.autoSave,
            enabled = enabled && active.enabled,
            onCheckedChange = { checked ->
                vm.updateMemorySettings(scope, workspaceId, repoId, autoSave = checked)
            },
        )
        SettingSelect(
            title = "Approval Policy",
            selectedValue = active.approvalPolicy,
            options = SettingsDefaults.approvalPolicies,
            onSelect = { value ->
                vm.updateMemorySettings(scope, workspaceId, repoId, approvalPolicy = value)
            },
            description = "Controls which memory writes are accepted without manual review.",
            enabled = enabled,
        )
        NumericSettingField(
            title = "Retention Days",
            description = "7–3650 days. Leave blank to use the backend default.",
            serverValue = active.retentionDays?.toString().orEmpty(),
            enabled = enabled,
            placeholder = "Default",
            onSave = { raw ->
                if (raw.isBlank()) {
                    vm.updateMemorySettings(scope, workspaceId, repoId, retentionDays = 90)
                    null
                } else {
                    val days = raw.trim().toIntOrNull()
                    if (days == null || days < 7 || days > 3650) {
                        "Retention must be a whole number between 7 and 3650."
                    } else {
                        vm.updateMemorySettings(scope, workspaceId, repoId, retentionDays = days)
                        null
                    }
                }
            },
        )
        if (!active.deletionError.isNullOrBlank()) {
            Text(
                text = "Deletion pending: ${active.deletionError}",
                color = OrionColors.Critical,
                fontSize = 12.sp,
            )
        }
        SettingSecondaryButton(
            text = if (state.settingsBusy == exportKey) "Exporting..." else "Export $scope Memory",
            onClick = { vm.exportMemoryScope(scope) },
            enabled = state.isAuthenticated && !busy && state.settingsBusy != exportKey,
            modifier = Modifier.fillMaxWidth(),
        )
    }
}

// =========================================================================
// GitHub & Repositories
// =========================================================================

@Composable
fun GitHubRepositoriesSection(
    state: OrionUiState,
    vm: OrionViewModel,
    onNavigate: (OrionDestination) -> Unit,
) {
    val health = state.githubHealth
    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!state.isAuthenticated) {
            SettingBanner("Sign in to connect GitHub and manage repositories.")
        }
        SettingsSectionCard(
            title = "GitHub Connection",
            description = "OAuth connections, GitHub App installation health, and repository access.",
        ) {
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                StatusPill(
                    text = if (health?.appConfigured == true) "App configured" else "App not configured",
                    color = if (health?.appConfigured == true) OrionColors.Success else OrionColors.Medium,
                )
                StatusPill(
                    text = if (health?.oauthConfigured == true) "OAuth ready" else "OAuth incomplete",
                    color = if (health?.oauthConfigured == true) OrionColors.Success else OrionColors.High,
                )
            }
            if (state.githubConnections.isEmpty()) {
                Text(
                    text = "No GitHub OAuth account connected yet.",
                    color = OrionColors.TextSecondary,
                    fontSize = 13.sp,
                )
            } else {
                state.githubConnections.forEach { connection ->
                    SettingValueRow(
                        label = "@${connection.githubUsername}",
                        value = "Scope: ${connection.scope.ifBlank { "default" }} · ${if (connection.active) "Active" else "Inactive"}",
                        description = "Connected ${formatTimestampLabel(connection.connectedAt)}",
                    )
                }
            }
            if (state.installations.isNotEmpty()) {
                Text(
                    text = "GitHub App Installations (${state.installations.size})",
                    color = OrionColors.TextPrimary,
                    fontSize = 13.sp,
                    fontWeight = FontWeight.Medium,
                )
                state.installations.forEach { installation ->
                    SettingValueRow(
                        label = installation.installationOwner?.takeIf { it.isNotBlank() } ?: "Installation ${installation.githubInstallationId}",
                        value = "${installation.accountType} · ${if (installation.active) "Active" else "Inactive"} · ${if (installation.verified) "Verified" else "Unverified"}",
                    )
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SettingPrimaryButton(
                    text = "Open GitHub App",
                    onClick = { onNavigate(OrionDestination.GITHUB) },
                    enabled = state.isAuthenticated,
                    modifier = Modifier.weight(1f),
                )
                SettingSecondaryButton(
                    text = "All Repositories",
                    onClick = { onNavigate(OrionDestination.REPOS) },
                    enabled = state.isAuthenticated,
                    modifier = Modifier.weight(1f),
                )
            }
        }
        SettingsSectionCard(
            title = "Repositories (${state.repos.size})",
            description = "Select the active repository used by monitoring, memory, automations, and chat.",
        ) {
            if (state.repos.isEmpty()) {
                Text(
                    text = "No repositories loaded. Install the ORION GitHub App or connect an installation with access to repositories.",
                    color = OrionColors.TextSecondary,
                    fontSize = 13.sp,
                    lineHeight = 18.sp,
                )
            } else {
                state.repos.forEach { repository ->
                    val selected = repository.id == state.selectedRepoId
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .clickable {
                                vm.selectRepo(repository)
                            }
                            .padding(vertical = 8.dp),
                        verticalArrangement = Arrangement.spacedBy(3.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = repository.fullName.ifBlank { repository.id },
                                color = if (selected) OrionColors.Lime else OrionColors.TextPrimary,
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Medium,
                            )
                            if (selected) {
                                StatusPill("Active", OrionColors.Lime)
                            } else if (repository.isPrivate) {
                                StatusPill("Private", OrionColors.TextSecondary)
                            }
                        }
                        val flags = buildList {
                            if (repository.enableMonitoring) add("Monitoring")
                            if (repository.enableDiagnosis) add("Diagnosis")
                            if (repository.enableRepair) add("Repair")
                            if (repository.enableDraftPr) add("Draft PR")
                            if (repository.requireApproval) add("Approval required")
                        }
                        Text(
                            text = "${repository.defaultBranch.ifBlank { "main" }} · ${flags.joinToString(" · ").ifBlank { "Automation disabled" }}",
                            color = OrionColors.TextMuted,
                            fontSize = 12.sp,
                            lineHeight = 16.sp,
                        )
                    }
                }
            }
            SettingSecondaryButton(
                text = "Open Repo Automations",
                onClick = { onNavigate(OrionDestination.AUTOMATIONS) },
                enabled = state.isAuthenticated,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

// =========================================================================
// Autonomous Agents
// =========================================================================

@Composable
fun AutonomousAgentsSection(state: OrionUiState, vm: OrionViewModel) {
    val prefs = state.workspacePreferences?.preferences ?: SettingsDefaults.workspacePreferences()
    val agent = prefs.objOrEmpty("agent").let { if (it.isEmpty()) SettingsDefaults.workspaceAgent() else it }
    val enabled = state.isAuthenticated && state.settingsBusy != "workspace_preferences"
    val serverWorkflows = agent.strListOr("allowed_workflows", SettingsDefaults.workspaceAgent().strListOr("allowed_workflows"))
    var selectedWorkflows by remember(serverWorkflows) { mutableStateOf(serverWorkflows.toSet()) }

    fun patch(field: String, value: JsonElement, message: String) {
        vm.updateWorkspacePreferences(nestedPatch("agent", field, value), message)
    }

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!state.isAuthenticated) {
            SettingBanner("Sign in to configure workspace agent behavior.")
        } else if (state.workspacePreferences == null) {
            SettingBanner("Workspace preferences not loaded yet. Refresh settings or ensure your account belongs to a workspace.")
        }
        SettingsSectionCard(
            title = "Workspace Agent Policy",
            description = "Shared autonomy, permissions, limits, and workflow permissions for ${state.profile?.workspaces?.firstOrNull { it.workspaceId == state.activeWorkspaceId }?.workspaceName ?: "the active workspace"}. Requires workspace admin/owner role.",
        ) {
            SettingSelect(
                title = "Default Autonomy Level",
                selectedValue = agent.strOr("default_autonomy_level", "approval_controlled"),
                options = SettingsDefaults.autonomyLevels,
                onSelect = { patch("default_autonomy_level", JsonPrimitive(it), "Saved autonomy level.") },
                enabled = enabled,
            )
            SettingToggleRow(
                title = "Allow Read-Only Analysis",
                description = "Let agents inspect repositories, logs, and findings without modifying files.",
                checked = agent.boolOr("allow_read_only_analysis", true),
                enabled = enabled,
                onCheckedChange = { patch("allow_read_only_analysis", JsonPrimitive(it), "Saved read-only permission.") },
            )
            SettingToggleRow(
                title = "Allow File Modification",
                description = "Let agents propose or apply repository edits inside sandboxes.",
                checked = agent.boolOr("allow_file_modification", true),
                enabled = enabled,
                onCheckedChange = { patch("allow_file_modification", JsonPrimitive(it), "Saved file modification permission.") },
            )
            SettingToggleRow(
                title = "Allow Terminal Execution",
                description = "Let agents run bounded shell commands inside sandbox environments.",
                checked = agent.boolOr("allow_terminal_execution", true),
                enabled = enabled,
                onCheckedChange = { patch("allow_terminal_execution", JsonPrimitive(it), "Saved terminal permission.") },
            )
        }
        SettingsSectionCard(
            title = "Approval & Automation Controls",
            description = "Safety gates for GitHub writes, chat fixes, and autonomous investigation.",
        ) {
            SettingToggleRow(
                title = "Require Human Approval for GitHub Writes",
                description = "Draft PRs, comments, and pushes require approval queues where supported.",
                checked = agent.boolOr("require_github_approval", true),
                enabled = enabled,
                onCheckedChange = { patch("require_github_approval", JsonPrimitive(it), "Saved approval requirement.") },
            )
            SettingToggleRow(
                title = "Allow Chat Security Fixes",
                description = "Permit chat sessions to launch security remediation tasks.",
                checked = agent.boolOr("allow_chat_security_fixes", true),
                enabled = enabled,
                onCheckedChange = { patch("allow_chat_security_fixes", JsonPrimitive(it), "Saved chat security fix policy.") },
            )
            SettingToggleRow(
                title = "Allow Chat Draft PRs",
                description = "Permit chat sessions to create Draft PR proposals for approval.",
                checked = agent.boolOr("allow_chat_draft_prs", true),
                enabled = enabled,
                onCheckedChange = { patch("allow_chat_draft_prs", JsonPrimitive(it), "Saved chat Draft PR policy.") },
            )
            SettingToggleRow(
                title = "Allow Workflow & Lockfile Fixes",
                description = "Allow agents to modify CI workflows and dependency lockfiles.",
                checked = agent.boolOr("allow_workflow_and_lockfile_fixes", false),
                enabled = enabled,
                onCheckedChange = { patch("allow_workflow_and_lockfile_fixes", JsonPrimitive(it), "Saved workflow fix policy.") },
            )
            SettingToggleRow(
                title = "Auto-Investigate CI Failures",
                description = "Automatically start diagnosis when monitored CI pipelines fail.",
                checked = agent.boolOr("auto_investigate_ci", false),
                enabled = enabled,
                onCheckedChange = { patch("auto_investigate_ci", JsonPrimitive(it), "Saved CI investigation policy.") },
            )
            SettingToggleRow(
                title = "Auto-Generate Patches",
                description = "Automatically generate repair patches after diagnosis.",
                checked = agent.boolOr("auto_generate_patches", false),
                enabled = enabled,
                onCheckedChange = { patch("auto_generate_patches", JsonPrimitive(it), "Saved patch generation policy.") },
            )
        }
        SettingsSectionCard(
            title = "Execution Limits",
            description = "Caps applied to agent tasks in this workspace.",
        ) {
            NumericSettingField(
                title = "Max Concurrent Tasks",
                description = "1–10 simultaneous agent tasks.",
                serverValue = agent.intOr("max_concurrent_tasks", 2).toString(),
                enabled = enabled,
                onSave = { raw ->
                    val value = raw.trim().toIntOrNull()
                    if (value == null || value < 1 || value > 10) {
                        "Enter a whole number between 1 and 10."
                    } else {
                        patch("max_concurrent_tasks", JsonPrimitive(value), "Saved concurrent task limit.")
                        null
                    }
                },
            )
            NumericSettingField(
                title = "Max Runtime Minutes",
                description = "Per-task runtime cap in minutes (1–240).",
                serverValue = agent.intOr("max_runtime_minutes", 45).toString(),
                enabled = enabled,
                onSave = { raw ->
                    val value = raw.trim().toIntOrNull()
                    if (value == null || value < 1 || value > 240) {
                        "Enter a whole number between 1 and 240."
                    } else {
                        patch("max_runtime_minutes", JsonPrimitive(value), "Saved runtime limit.")
                        null
                    }
                },
            )
            NumericSettingField(
                title = "AI Cost Budget (USD)",
                description = "Workspace budget cap between $0 and $10,000.",
                serverValue = String.format(Locale.US, "%.2f", agent.doubleOr("ai_cost_budget_usd", 10.0)),
                enabled = enabled,
                keyboardType = KeyboardType.Decimal,
                onSave = { raw ->
                    val value = raw.trim().toDoubleOrNull()
                    if (value == null || value < 0.0 || value > 10000.0) {
                        "Enter a budget between 0 and 10000."
                    } else {
                        patch("ai_cost_budget_usd", JsonPrimitive(value), "Saved AI cost budget.")
                        null
                    }
                },
            )
            NumericSettingField(
                title = "Retry Limit",
                description = "Maximum retries for failed operations (0–10).",
                serverValue = agent.intOr("retry_limits", 3).toString(),
                enabled = enabled,
                onSave = { raw ->
                    val value = raw.trim().toIntOrNull()
                    if (value == null || value < 0 || value > 10) {
                        "Enter a whole number between 0 and 10."
                    } else {
                        patch("retry_limits", JsonPrimitive(value), "Saved retry limit.")
                        null
                    }
                },
            )
        }
        SettingsSectionCard(
            title = "Allowed Workflows",
            description = "Workflow types agents may execute in this workspace.",
        ) {
            SettingMultiSelectChips(
                title = "Workflows",
                options = SettingsDefaults.workflowOptions,
                selected = selectedWorkflows,
                onToggle = { value ->
                    val next = if (value in selectedWorkflows) selectedWorkflows - value else selectedWorkflows + value
                    selectedWorkflows = next
                    patch("allowed_workflows", jsonStringList(next.toList()), "Saved allowed workflows.")
                },
            )
            if (selectedWorkflows.isEmpty()) {
                SettingBanner("Select at least one workflow; an empty selection may be rejected by the backend.")
            }
        }
    }
}

// =========================================================================
// Security Monitoring
// =========================================================================

@Composable
fun SecurityMonitoringSection(
    state: OrionUiState,
    vm: OrionViewModel,
    onNavigate: (OrionDestination) -> Unit,
) {
    val health = state.monitoringHealth
    val repoId = state.selectedRepoId
    val overview = state.monitoringOverview
    val config = overview?.monitoringConfig as? JsonObject
    val serverFrequency = config.strOr("scan_frequency", "hourly")
    val serverBranches = config.strListOr("monitored_branches")
    val serverScanners = config.strListOr("active_scanners")
    val serverAutoRepair = config.boolOr("auto_repair", false)

    var branchesText by remember(serverBranches) {
        mutableStateOf(serverBranches.joinToString(", "))
    }
    var selectedScanners by remember(serverScanners) {
        mutableStateOf(serverScanners.ifEmpty { SettingsDefaults.scannerOptions.map { it.first } }.toSet())
    }
    var autoRepair by remember(serverAutoRepair) { mutableStateOf(serverAutoRepair) }
    var frequency by remember(serverFrequency) { mutableStateOf(serverFrequency) }
    var confirmDisable by remember { mutableStateOf(false) }

    fun parsedBranches(): List<String> = branchesText.split(",").map { it.trim() }.filter { it.isNotBlank() }.distinct()

    if (confirmDisable) {
        AlertDialog(
            onDismissRequest = { confirmDisable = false },
            title = { Text("Emergency disable repository?") },
            text = {
                Text(
                    "This cancels active automation tasks, revokes pending approvals, and stops monitoring for ${state.selectedRepoName ?: "the selected repository"}. It requires workspace admin permissions.",
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    confirmDisable = false
                    repoId?.let { vm.disableRepository(it) }
                }) { Text("Disable Repository", color = OrionColors.Critical) }
            },
            dismissButton = {
                TextButton(onClick = { confirmDisable = false }) { Text("Cancel") }
            },
        )
    }

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!state.isAuthenticated) {
            SettingBanner("Sign in to configure continuous security monitoring.")
        }
        SettingsSectionCard(
            title = "Monitoring Health",
            description = "Backend scanner broker, worker, and scheduler readiness.",
        ) {
            if (health == null) {
                Text("Monitoring health not loaded yet. Refresh settings.", color = OrionColors.TextSecondary, fontSize = 13.sp)
            } else {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    StatusPill(
                        text = if (health.operational) "Operational" else "Degraded",
                        color = if (health.operational) OrionColors.Success else OrionColors.High,
                    )
                    StatusPill(
                        text = if (health.brokerReady) "Broker ready" else "Broker down",
                        color = if (health.brokerReady) OrionColors.Success else OrionColors.Critical,
                    )
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    StatusPill(
                        text = if (health.workerReady) "Worker ready" else "Worker down",
                        color = if (health.workerReady) OrionColors.Success else OrionColors.Critical,
                    )
                    StatusPill(
                        text = if (health.schedulerReady) "Scheduler ready" else "Scheduler down",
                        color = if (health.schedulerReady) OrionColors.Success else OrionColors.Critical,
                    )
                }
                if (health.message.isNotBlank()) {
                    Text(health.message, color = OrionColors.TextSecondary, fontSize = 12.sp, lineHeight = 17.sp)
                }
                if (!health.repairRunnerMessage.isNullOrBlank()) {
                    Text(
                        text = "Repair runner: ${health.repairRunnerMessage}",
                        color = OrionColors.TextSecondary,
                        fontSize = 12.sp,
                        lineHeight = 17.sp,
                    )
                }
                if (health.githubWritesEnabled != null) {
                    SettingValueRow(
                        label = "GitHub Writes",
                        value = if (health.githubWritesEnabled) "Enabled" else "Disabled by server policy",
                    )
                }
            }
            SettingSecondaryButton(
                text = "Open Security Center",
                onClick = { onNavigate(OrionDestination.SECURITY) },
                enabled = state.isAuthenticated,
                modifier = Modifier.fillMaxWidth(),
            )
        }
        SettingsSectionCard(
            title = "Repository Enrollment",
            description = "Target repository: ${state.selectedRepoName ?: "none selected"}",
        ) {
            if (repoId.isNullOrBlank()) {
                SettingBanner("Select a repository in GitHub & Repositories before configuring monitoring.")
            } else {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    StatusPill(
                        text = if (overview?.monitoringEnabled == true) "Monitored" else "Not enrolled",
                        color = if (overview?.monitoringEnabled == true) OrionColors.Success else OrionColors.Medium,
                    )
                    if (overview != null && overview.totalOpenFindings > 0) {
                        StatusPill("${overview.totalOpenFindings} open findings", OrionColors.High)
                    }
                }
            }
            SettingSelect(
                title = "Scan Frequency",
                selectedValue = frequency,
                options = SettingsDefaults.scanFrequencies,
                onSelect = { frequency = it },
                enabled = state.isAuthenticated && state.settingsBusy != "monitoring",
            )
            SettingField(
                title = "Monitored Branches",
                value = branchesText,
                onValueChange = { branchesText = it },
                description = "Comma-separated branch names (1–20), e.g. main, release/*.",
                placeholder = "main",
                enabled = state.isAuthenticated && state.settingsBusy != "monitoring",
            )
            SettingMultiSelectChips(
                title = "Active Scanners",
                options = SettingsDefaults.scannerOptions,
                selected = selectedScanners,
                onToggle = { value ->
                    selectedScanners = if (value in selectedScanners) selectedScanners - value else selectedScanners + value
                },
                description = "At least one scanner must be enabled.",
            )
            SettingToggleRow(
                title = "Auto-Repair",
                description = "Automatically generate repair proposals for findings. Requires repo automation repair to be enabled.",
                checked = autoRepair,
                enabled = state.isAuthenticated && state.settingsBusy != "monitoring",
                onCheckedChange = { autoRepair = it },
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SettingPrimaryButton(
                    text = if (state.settingsBusy == "monitoring") "Saving..." else "Save & Enable",
                    onClick = {
                        vm.enrollMonitoring(
                            enabled = true,
                            autoRepair = autoRepair,
                            scanFrequency = frequency,
                            monitoredBranches = parsedBranches(),
                            activeScanners = selectedScanners.toList(),
                        )
                    },
                    enabled = state.isAuthenticated && !repoId.isNullOrBlank() && state.settingsBusy != "monitoring",
                    modifier = Modifier.weight(1f),
                )
                SettingSecondaryButton(
                    text = "Disable Monitoring",
                    onClick = {
                        vm.enrollMonitoring(
                            enabled = false,
                            autoRepair = autoRepair,
                            scanFrequency = frequency,
                            monitoredBranches = parsedBranches().ifEmpty { listOf("main") },
                            activeScanners = selectedScanners.toList().ifEmpty { listOf("sast") },
                        )
                    },
                    enabled = state.isAuthenticated && !repoId.isNullOrBlank() && state.settingsBusy != "monitoring",
                    destructive = true,
                )
            }
        }
        SettingsSectionCard(
            title = "Emergency Controls",
            description = "Admin-only kill switch for repository automation, monitoring, tasks, and approvals.",
        ) {
            SettingSecondaryButton(
                text = "Emergency Disable Repository",
                onClick = { confirmDisable = true },
                enabled = state.isAuthenticated && !repoId.isNullOrBlank() && state.settingsBusy != "repo_disable",
                destructive = true,
                modifier = Modifier.fillMaxWidth(),
            )
            SettingSecondaryButton(
                text = "Open Repo Automations",
                onClick = { onNavigate(OrionDestination.AUTOMATIONS) },
                enabled = state.isAuthenticated,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

// =========================================================================
// Sandbox & Execution
// =========================================================================

@Composable
fun SandboxExecutionSection(state: OrionUiState, vm: OrionViewModel) {
    val prefs = state.workspacePreferences?.preferences ?: SettingsDefaults.workspacePreferences()
    val sandbox = prefs.objOrEmpty("sandbox").let { if (it.isEmpty()) SettingsDefaults.workspaceSandbox() else it }
    val enabled = state.isAuthenticated && state.settingsBusy != "workspace_preferences"

    fun patch(field: String, value: JsonElement, message: String) {
        vm.updateWorkspacePreferences(nestedPatch("sandbox", field, value), message)
    }

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!state.isAuthenticated) {
            SettingBanner("Sign in to configure workspace sandbox execution limits.")
        } else if (state.workspacePreferences == null) {
            SettingBanner("Workspace preferences not loaded yet.")
        }
        SettingsSectionCard(
            title = "Sandbox Runtime",
            description = "Isolation defaults for agent execution in the active workspace. Requires workspace admin role.",
        ) {
            SettingSelect(
                title = "Default Runtime",
                selectedValue = sandbox.strOr("default_runtime", "docker"),
                options = listOf("docker" to "Docker container", "local_isolated" to "Local isolated runner"),
                onSelect = { patch("default_runtime", JsonPrimitive(it), "Saved sandbox runtime.") },
                enabled = enabled,
            )
            SettingToggleRow(
                title = "Restrict Network Access",
                description = "Block outbound network access inside sandboxes by default.",
                checked = sandbox.boolOr("network_restricted", true),
                enabled = enabled,
                onCheckedChange = { patch("network_restricted", JsonPrimitive(it), "Saved network restriction.") },
            )
            SettingToggleRow(
                title = "Auto-Cleanup Sandboxes",
                description = "Remove ephemeral sandboxes after tasks finish.",
                checked = sandbox.boolOr("auto_cleanup_sandboxes", true),
                enabled = enabled,
                onCheckedChange = { patch("auto_cleanup_sandboxes", JsonPrimitive(it), "Saved sandbox cleanup policy.") },
            )
            SettingToggleRow(
                title = "Auto-Cleanup Snapshots",
                description = "Remove cached workspace snapshots when tasks complete.",
                checked = sandbox.boolOr("auto_cleanup_snapshots", true),
                enabled = enabled,
                onCheckedChange = { patch("auto_cleanup_snapshots", JsonPrimitive(it), "Saved snapshot cleanup policy.") },
            )
        }
        SettingsSectionCard(
            title = "Resource Limits",
            description = "Caps enforced per sandbox and task.",
        ) {
            NumericSettingField(
                title = "Max CPU Cores",
                description = "1–16 cores.",
                serverValue = sandbox.intOr("max_cpu_cores", 2).toString(),
                enabled = enabled,
                onSave = { raw ->
                    val value = raw.trim().toIntOrNull()
                    if (value == null || value < 1 || value > 16) {
                        "Enter a whole number between 1 and 16."
                    } else {
                        patch("max_cpu_cores", JsonPrimitive(value), "Saved CPU limit.")
                        null
                    }
                },
            )
            NumericSettingField(
                title = "Max Memory (MB)",
                description = "128–65536 MB.",
                serverValue = sandbox.intOr("max_memory_mb", 1024).toString(),
                enabled = enabled,
                onSave = { raw ->
                    val value = raw.trim().toIntOrNull()
                    if (value == null || value < 128 || value > 65536) {
                        "Enter a whole number between 128 and 65536."
                    } else {
                        patch("max_memory_mb", JsonPrimitive(value), "Saved memory limit.")
                        null
                    }
                },
            )
            NumericSettingField(
                title = "Task Timeout (seconds)",
                description = "30–3600 seconds.",
                serverValue = sandbox.intOr("task_timeout_seconds", 300).toString(),
                enabled = enabled,
                onSave = { raw ->
                    val value = raw.trim().toIntOrNull()
                    if (value == null || value < 30 || value > 3600) {
                        "Enter a whole number between 30 and 3600."
                    } else {
                        patch("task_timeout_seconds", JsonPrimitive(value), "Saved task timeout.")
                        null
                    }
                },
            )
            var basePath by remember(sandbox.strOr("workspace_base_path", "")) {
                mutableStateOf(sandbox.strOr("workspace_base_path", ""))
            }
            SettingField(
                title = "Workspace Base Path",
                value = basePath,
                onValueChange = { basePath = it },
                description = "Self-hosted runner base path for cloned repositories. Leave blank for runner default.",
                placeholder = "/var/lib/orion/workspaces",
                enabled = enabled,
            )
            SettingPrimaryButton(
                text = "Save Base Path",
                onClick = { patch("workspace_base_path", JsonPrimitive(basePath.trim()), "Saved workspace base path.") },
                enabled = enabled,
            )
        }
    }
}

// =========================================================================
// Models & Credentials
// =========================================================================

@Composable
fun ModelsCredentialsSection(
    state: OrionUiState,
    onNavigate: (OrionDestination) -> Unit,
) {
    val configured = state.providers.filter { it.hasApiKey }
    val personalization = state.userPreferences?.preferences?.objOrEmpty("personalization")
        ?: SettingsDefaults.personalization()
    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        SettingsSectionCard(
            title = "Model Providers",
            description = "Credentials are stored server-side and are never displayed on Android.",
        ) {
            SettingValueRow(
                label = "Configured Providers",
                value = "${configured.size} of ${state.providers.size} ready",
                description = if (state.providers.isEmpty()) "Load providers from the AI Models screen." else null,
            )
            state.providers.forEach { provider ->
                Row(
                    modifier = Modifier.fillMaxWidth(),
                    horizontalArrangement = Arrangement.SpaceBetween,
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Column(modifier = Modifier.weight(1f)) {
                        Text(
                            text = provider.displayName.ifBlank { provider.name },
                            color = OrionColors.TextPrimary,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.Medium,
                        )
                        Text(
                            text = "${provider.providerType.ifBlank { provider.category }} · ${provider.authMethod}" +
                                if (provider.defaultModel.isNotBlank()) " · default: ${provider.defaultModel}" else "",
                            color = OrionColors.TextMuted,
                            fontSize = 12.sp,
                            lineHeight = 16.sp,
                        )
                    }
                    Spacer(modifier = Modifier.width(8.dp))
                    StatusPill(
                        text = when {
                            provider.hasApiKey && provider.available -> "Ready"
                            provider.hasApiKey -> "Configured"
                            else -> "Not configured"
                        },
                        color = when {
                            provider.hasApiKey && provider.available -> OrionColors.Success
                            provider.hasApiKey -> OrionColors.UpgradeAccent
                            else -> OrionColors.Medium
                        },
                    )
                }
            }
            SettingPrimaryButton(
                text = "Manage Providers & Credentials",
                onClick = { onNavigate(OrionDestination.PROVIDERS) },
                enabled = state.isAuthenticated,
            )
        }
        SettingsSectionCard(
            title = "Default Model Routing",
            description = "Personal model preference and fallback order from Personalization.",
        ) {
            SettingValueRow(
                label = "Default Model",
                value = personalization.strOr("default_model", "").ifBlank { "Auto (default routing)" },
            )
            SettingValueRow(
                label = "Fallback Provider Order",
                value = personalization.strListOr("model_fallback_order").joinToString(" → ").ifBlank { "Not set" },
            )
        }
    }
}

// =========================================================================
// Data Management
// =========================================================================

@Composable
fun DataManagementSection(state: OrionUiState, vm: OrionViewModel) {
    val retention = state.userPreferences?.preferences?.objOrEmpty("data_retention")
        ?: SettingsDefaults.dataRetention()
    var selectedSessionIds by remember { mutableStateOf(setOf<String>()) }
    var showDeleteSelected by remember { mutableStateOf(false) }
    var showClearAll by remember { mutableStateOf(false) }
    var clearConfirmation by remember { mutableStateOf("") }
    var showDeleteAccount by remember { mutableStateOf(false) }
    var accountConfirmation by remember { mutableStateOf("") }
    val enabled = state.isAuthenticated
    val retentionEnabled = enabled && state.settingsBusy != "preferences"

    val exportKinds = listOf(
        "chat_history" to "Chat History",
        "settings" to "Settings",
        "task_history" to "Task History",
        "audit_logs" to "Audit Logs",
    )

    if (showDeleteSelected) {
        AlertDialog(
            onDismissRequest = { showDeleteSelected = false },
            title = { Text("Delete selected conversations?") },
            text = { Text("${selectedSessionIds.size} conversation(s) will be permanently deleted. Requires maintainer role on affected workspaces.") },
            confirmButton = {
                TextButton(onClick = {
                    showDeleteSelected = false
                    vm.deleteConversations(selectedSessionIds.toList())
                    selectedSessionIds = emptySet()
                }) { Text("Delete", color = OrionColors.Critical) }
            },
            dismissButton = {
                TextButton(onClick = { showDeleteSelected = false }) { Text("Cancel") }
            },
        )
    }
    if (showClearAll) {
        AlertDialog(
            onDismissRequest = { showClearAll = false },
            title = { Text("Clear all conversation history?") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("This archives/deletes every conversation in your workspaces. Type CLEAR HISTORY to confirm.")
                    OutlinedTextField(
                        value = clearConfirmation,
                        onValueChange = { clearConfirmation = it },
                        singleLine = true,
                        shape = RoundedCornerShape(14.dp),
                        colors = orionTextFieldColors(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        showClearAll = false
                        vm.clearAllConversations(clearConfirmation)
                        clearConfirmation = ""
                    },
                    enabled = clearConfirmation.trim() == "CLEAR HISTORY",
                ) { Text("Clear All", color = OrionColors.Critical) }
            },
            dismissButton = {
                TextButton(onClick = { showClearAll = false; clearConfirmation = "" }) { Text("Cancel") }
            },
        )
    }
    if (showDeleteAccount) {
        AlertDialog(
            onDismissRequest = { showDeleteAccount = false },
            title = { Text("Delete your ORION account?") },
            text = {
                Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    Text("This permanently deletes your account and revokes all sessions. Type DELETE MY ACCOUNT to confirm.")
                    OutlinedTextField(
                        value = accountConfirmation,
                        onValueChange = { accountConfirmation = it },
                        singleLine = true,
                        shape = RoundedCornerShape(14.dp),
                        colors = orionTextFieldColors(),
                        modifier = Modifier.fillMaxWidth(),
                    )
                }
            },
            confirmButton = {
                TextButton(
                    onClick = {
                        showDeleteAccount = false
                        vm.deleteAccount(accountConfirmation)
                        accountConfirmation = ""
                    },
                    enabled = accountConfirmation.trim() == "DELETE MY ACCOUNT",
                ) { Text("Delete Account", color = OrionColors.Critical) }
            },
            dismissButton = {
                TextButton(onClick = { showDeleteAccount = false; accountConfirmation = "" }) { Text("Cancel") }
            },
        )
    }

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!enabled) {
            SettingBanner("Sign in to export data, manage conversations, and update retention.")
        }
        SettingsSectionCard(
            title = "Data Export",
            description = "Create sanitized JSON bundles, downloaded to the app's external Downloads directory.",
        ) {
            exportKinds.forEach { (kind, label) ->
                SettingSecondaryButton(
                    text = if (state.settingsBusy == "export:$kind") "Exporting $label..." else "Export $label",
                    onClick = { vm.createAndDownloadExport(kind) },
                    enabled = enabled && state.settingsBusy == null,
                    modifier = Modifier.fillMaxWidth(),
                )
            }
            SettingSecondaryButton(
                text = "Refresh Export History",
                onClick = { vm.refreshDataExports() },
                enabled = enabled,
                modifier = Modifier.fillMaxWidth(),
            )
            if (state.dataExports.isEmpty()) {
                Text("No export jobs yet.", color = OrionColors.TextSecondary, fontSize = 13.sp)
            } else {
                state.dataExports.take(10).forEach { job: ExportJobSummary ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = "${job.kind.replace('_', ' ')} · ${job.status}",
                                color = OrionColors.TextPrimary,
                                fontSize = 13.sp,
                                fontWeight = FontWeight.Medium,
                            )
                            Text(
                                text = "${formatTimestampLabel(job.createdAt)} · ${formatBytesLabel(job.sizeBytes)}" +
                                    if (job.sha256.isNotBlank()) " · sha256 ${job.sha256.take(10)}…" else "",
                                color = OrionColors.TextMuted,
                                fontSize = 11.sp,
                                lineHeight = 15.sp,
                            )
                        }
                        SettingSecondaryButton(
                            text = if (state.settingsBusy == "download:${job.id}") "Downloading..." else "Download",
                            onClick = { vm.downloadExistingExport(job.id, job.kind) },
                            enabled = enabled && state.settingsBusy == null,
                        )
                    }
                }
            }
        }
        SettingsSectionCard(
            title = "Conversation Archive & Deletion",
            description = "Select conversations to archive or permanently delete. Requires maintainer role on affected workspaces.",
        ) {
            if (state.sessions.isEmpty()) {
                Text("No conversations loaded.", color = OrionColors.TextSecondary, fontSize = 13.sp)
            } else {
                state.sessions.take(25).forEach { session ->
                    SettingCheckboxRow(
                        title = session.title?.takeIf { it.isNotBlank() } ?: "Untitled chat",
                        description = "${session.repoFullName?.takeIf { it.isNotBlank() } ?: "No repository"} · updated ${formatTimestampLabel(session.updatedAt ?: session.createdAt)}",
                        checked = session.id in selectedSessionIds,
                        onCheckedChange = { checked ->
                            selectedSessionIds = if (checked) selectedSessionIds + session.id else selectedSessionIds - session.id
                        },
                    )
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SettingSecondaryButton(
                    text = "Archive Selected (${selectedSessionIds.size})",
                    onClick = {
                        vm.archiveConversations(selectedSessionIds.toList())
                        selectedSessionIds = emptySet()
                    },
                    enabled = enabled && selectedSessionIds.isNotEmpty() && state.settingsBusy == null,
                    modifier = Modifier.weight(1f),
                )
                SettingSecondaryButton(
                    text = "Delete Selected",
                    onClick = { showDeleteSelected = true },
                    enabled = enabled && selectedSessionIds.isNotEmpty() && state.settingsBusy == null,
                    destructive = true,
                    modifier = Modifier.weight(1f),
                )
            }
            SettingSecondaryButton(
                text = "Clear All History",
                onClick = { showClearAll = true },
                enabled = enabled && state.settingsBusy == null,
                destructive = true,
                modifier = Modifier.fillMaxWidth(),
            )
        }
        SettingsSectionCard(
            title = "Retention Policy",
            description = "Retention is stored in your account preferences and used by backend cleanup jobs.",
        ) {
            SettingSelect(
                title = "Retention Period",
                selectedValue = retention.intOr("retention_days", 90).toString(),
                options = listOf("30" to "30 days", "90" to "90 days", "180" to "180 days", "365" to "365 days"),
                onSelect = { value ->
                    vm.updateUserPreferences(
                        nestedPatch("data_retention", "retention_days", JsonPrimitive(value.toInt())),
                        "Saved retention period.",
                    )
                },
                enabled = retentionEnabled,
            )
            NumericSettingField(
                title = "Archive Inactive After (days)",
                description = "Conversations inactive for this many days can be archived (1–3650).",
                serverValue = retention.intOr("archive_inactive_days", 30).toString(),
                enabled = retentionEnabled,
                onSave = { raw ->
                    val value = raw.trim().toIntOrNull()
                    if (value == null || value < 1 || value > 3650) {
                        "Enter a whole number between 1 and 3650."
                    } else {
                        vm.updateUserPreferences(
                            nestedPatch("data_retention", "archive_inactive_days", JsonPrimitive(value)),
                            "Saved archive inactivity window.",
                        )
                        null
                    }
                },
            )
            SettingToggleRow(
                title = "Include Reasoning in Exports",
                description = "Include stored model reasoning metadata in sanitized exports where available.",
                checked = retention.boolOr("include_reasoning_in_exports", true),
                enabled = retentionEnabled,
                onCheckedChange = { checked ->
                    vm.updateUserPreferences(
                        nestedPatch("data_retention", "include_reasoning_in_exports", JsonPrimitive(checked)),
                        "Saved export reasoning preference.",
                    )
                },
            )
        }
        SettingsSectionCard(
            title = "Account Deletion",
            description = "Permanently delete your ORION account and revoke all active sessions.",
        ) {
            SettingSecondaryButton(
                text = "Delete Account",
                onClick = { showDeleteAccount = true },
                enabled = enabled && state.settingsBusy == null,
                destructive = true,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

// =========================================================================
// Device Storage
// =========================================================================

@Composable
fun DeviceStorageSection(state: OrionUiState, vm: OrionViewModel) {
    val local = state.localDevice
    val stats = state.storageStats
    var deviceName by remember(local.deviceName) { mutableStateOf(local.deviceName) }
    var storageLimit by remember(local.storageLimitMb) { mutableStateOf(local.storageLimitMb) }
    var autoCleanup by remember(local.autoCleanupSnapshots) { mutableStateOf(local.autoCleanupSnapshots) }
    var cleanupDays by remember(local.autoCleanupDays) { mutableStateOf(local.autoCleanupDays) }
    var runtime by remember(local.preferredRuntime) { mutableStateOf(local.preferredRuntime) }
    var workspacePath by remember(local.localWorkspacePath) { mutableStateOf(local.localWorkspacePath) }
    val busy = state.settingsBusy
    val savedCsv = stats.snapshotsBytes + stats.tempBytes

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        SettingsSectionCard(
            title = "This Device",
            description = "Local storage policy applied on this Android device. Device registration syncs with your account.",
        ) {
            SettingField(
                title = "Device Name",
                value = deviceName,
                onValueChange = { if (it.length <= 200) deviceName = it },
                description = "1–200 characters.",
                enabled = busy != "device_settings",
            )
            SettingValueRow(
                label = "Device ID",
                value = local.deviceId.ifBlank { "Generating..." },
                description = "Stable identifier generated on this device.",
            )
            SettingSelect(
                title = "Storage Limit",
                selectedValue = storageLimit.toString(),
                options = listOf(
                    "512" to "512 MB",
                    "2048" to "2 GB",
                    "5120" to "5 GB",
                    "10240" to "10 GB",
                ),
                onSelect = { storageLimit = it.toIntOrNull() ?: 512 },
                description = "Maximum local cache/snapshot budget before cleanup is recommended.",
                enabled = busy != "device_settings",
            )
            SettingToggleRow(
                title = "Auto-Cleanup Snapshots",
                description = "Remove old local workspace snapshots automatically.",
                checked = autoCleanup,
                enabled = busy != "device_settings",
                onCheckedChange = { autoCleanup = it },
            )
            SettingSelect(
                title = "Snapshot Cleanup Window",
                selectedValue = cleanupDays.toString(),
                options = listOf("7" to "7 days", "14" to "14 days", "30" to "30 days"),
                onSelect = { cleanupDays = it.toIntOrNull() ?: 30 },
                enabled = busy != "device_settings" && autoCleanup,
            )
            SettingSelect(
                title = "Preferred Runtime",
                selectedValue = runtime,
                options = listOf("docker" to "Docker (hosted runner)", "local_isolated" to "Local isolated"),
                onSelect = { runtime = it },
                enabled = busy != "device_settings",
            )
            SettingField(
                title = "Local Workspace Path",
                value = workspacePath,
                onValueChange = { workspacePath = it },
                description = "Optional path hint for self-hosted runner workspaces.",
                placeholder = "/storage/emulated/0/ORION/workspaces",
                enabled = busy != "device_settings",
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SettingPrimaryButton(
                    text = if (busy == "device_settings") "Saving..." else "Save Policy",
                    onClick = {
                        vm.saveLocalDeviceSettings(
                            deviceName = deviceName,
                            storageLimitMb = storageLimit,
                            autoCleanupSnapshots = autoCleanup,
                            autoCleanupDays = cleanupDays,
                            preferredRuntime = runtime,
                            localWorkspacePath = workspacePath,
                        )
                    },
                    enabled = busy == null,
                    modifier = Modifier.weight(1f),
                )
                SettingSecondaryButton(
                    text = if (busy == "device_register") "Syncing..." else "Sync Device",
                    onClick = { vm.registerCurrentDevice() },
                    enabled = state.isAuthenticated && busy == null,
                )
            }
        }
        SettingsSectionCard(
            title = "Local Storage Usage",
            description = "ORION cache, snapshots, and configuration directories on this device.",
        ) {
            SettingValueRow(
                label = "Total Reclaimable",
                value = formatBytesLabel(savedCsv),
                description = "Cache ${formatBytesLabel(stats.tempBytes)} · Snapshots ${formatBytesLabel(stats.snapshotsBytes)} (${stats.snapshotCount})",
            )
            SettingValueRow(label = "Config Directory", value = stats.configDir.ifBlank { "—" })
            SettingValueRow(label = "Snapshots Directory", value = stats.snapshotsDir.ifBlank { "—" })
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SettingSecondaryButton(
                    text = "Refresh Stats",
                    onClick = { vm.refreshStorageStats() },
                    enabled = busy == null,
                    modifier = Modifier.weight(1f),
                )
                SettingSecondaryButton(
                    text = if (busy == "cache_clear") "Clearing..." else "Clear Cache & Snapshots",
                    onClick = { vm.clearOrionCache() },
                    enabled = busy == null,
                    destructive = true,
                    modifier = Modifier.weight(1f),
                )
            }
            Text(
                text = "Clearing cache preserves credentials, appearance, and device settings.",
                color = OrionColors.TextMuted,
                fontSize = 11.sp,
                lineHeight = 15.sp,
            )
        }
        SettingsSectionCard(
            title = "Registered Devices (${state.devices.size})",
            description = "Devices synced with your ORION account.",
        ) {
            if (state.devices.isEmpty()) {
                Text(
                    text = if (state.isAuthenticated) "No devices registered yet. Tap Sync Device to register this phone." else "Sign in to view registered devices.",
                    color = OrionColors.TextSecondary,
                    fontSize = 13.sp,
                )
            } else {
                state.devices.forEach { device: DeviceRegistrationItem ->
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(
                                text = device.deviceName.ifBlank { device.deviceId },
                                color = OrionColors.TextPrimary,
                                fontSize = 14.sp,
                                fontWeight = FontWeight.Medium,
                            )
                            Text(
                                text = "${device.platform.ifBlank { "unknown" }} · v${device.appVersion.ifBlank { "?" }} · seen ${formatTimestampLabel(device.lastSeenAt)}",
                                color = OrionColors.TextMuted,
                                fontSize = 11.sp,
                                lineHeight = 15.sp,
                            )
                        }
                        if (device.deviceId == local.deviceId) {
                            StatusPill("This device", OrionColors.Lime)
                        }
                    }
                }
            }
            SettingSecondaryButton(
                text = "Refresh Devices",
                onClick = { vm.refreshDevices() },
                enabled = state.isAuthenticated && busy == null,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}

// =========================================================================
// Audit Logs
// =========================================================================

@Composable
fun AuditLogsSection(state: OrionUiState, vm: OrionViewModel) {
    var repoFilter by remember { mutableStateOf("") }
    var actionFilter by remember { mutableStateOf("") }
    var decisionFilter by remember { mutableStateOf("") }
    val repoOptions = remember(state.repos) {
        listOf("" to "All repositories") + state.repos.map { it.id to it.fullName }
    }
    val decisionOptions = listOf(
        "" to "Any decision",
        "allow" to "Allow",
        "deny" to "Deny",
        "require_approval" to "Require approval",
        "blocked" to "Blocked",
    )
    val enabled = state.isAuthenticated
    val busy = state.settingsBusy == "audit:export"

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!enabled) {
            SettingBanner("Sign in to inspect or export audit events.")
        }
        SettingsSectionCard(
            title = "Filters",
            description = "Query workspace audit events by repository, action, and decision.",
        ) {
            SettingSelect(
                title = "Repository",
                selectedValue = repoFilter,
                options = repoOptions,
                onSelect = { repoFilter = it },
                enabled = enabled,
            )
            SettingField(
                title = "Action",
                value = actionFilter,
                onValueChange = { actionFilter = it },
                description = "Exact action name, e.g. approval.decided, repo.monitoring_enabled.",
                placeholder = "Any action",
                enabled = enabled,
            )
            SettingSelect(
                title = "Decision",
                selectedValue = decisionFilter,
                options = decisionOptions,
                onSelect = { decisionFilter = it },
                enabled = enabled,
            )
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SettingPrimaryButton(
                    text = if (state.auditLoading) "Loading..." else "Load Audit Events",
                    onClick = {
                        vm.refreshAuditEvents(
                            repoId = repoFilter.ifBlank { null },
                            action = actionFilter.trim().ifBlank { null },
                            decision = decisionFilter.ifBlank { null },
                        )
                    },
                    enabled = enabled && !state.auditLoading,
                    modifier = Modifier.weight(1f),
                )
                SettingSecondaryButton(
                    text = if (busy) "Exporting..." else "Export JSON",
                    onClick = {
                        vm.exportAuditEvents(
                            repoId = repoFilter.ifBlank { null },
                            action = actionFilter.trim().ifBlank { null },
                        )
                    },
                    enabled = enabled && !busy,
                )
            }
        }
        SettingsSectionCard(
            title = "Audit Events (${state.auditEvents.size})",
            description = state.auditExport?.let { "Last export: ${it.count} event(s) at ${formatTimestampLabel(it.exportedAt)}" }
                ?: "Recent backend audit trail entries.",
        ) {
            if (state.auditLoading && state.auditEvents.isEmpty()) {
                Text("Loading audit events...", color = OrionColors.TextSecondary, fontSize = 13.sp)
            } else if (state.auditEvents.isEmpty()) {
                Text(
                    text = "No audit events loaded. Tap Load Audit Events or refresh settings.",
                    color = OrionColors.TextSecondary,
                    fontSize = 13.sp,
                )
            } else {
                state.auditEvents.forEach { event ->
                    Column(
                        modifier = Modifier.fillMaxWidth(),
                        verticalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = event.action.ifBlank { "event" },
                                color = OrionColors.TextPrimary,
                                fontSize = 13.sp,
                                fontWeight = FontWeight.Medium,
                                modifier = Modifier.weight(1f),
                            )
                            if (event.decision.isNotBlank()) {
                                StatusPill(
                                    text = event.decision,
                                    color = when (event.decision.lowercase(Locale.US)) {
                                        "allow", "allowed", "approved" -> OrionColors.Success
                                        "deny", "denied", "blocked", "rejected" -> OrionColors.Critical
                                        else -> OrionColors.Medium
                                    },
                                )
                            }
                        }
                        Text(
                            text = "${event.actorType.ifBlank { "actor" }} ${event.actorId.take(12)} · ${formatTimestampLabel(event.occurredAt)}" +
                                if (!event.repoId.isNullOrBlank()) " · repo ${event.repoId}" else "",
                            color = OrionColors.TextMuted,
                            fontSize = 11.sp,
                            lineHeight = 15.sp,
                        )
                        val meta = event.metadata?.displayJson().orEmpty()
                        if (meta.isNotBlank() && meta != "{}") {
                            Text(
                                text = meta.take(220),
                                color = OrionColors.TextSecondary,
                                fontSize = 11.sp,
                                lineHeight = 15.sp,
                            )
                        }
                    }
                }
            }
        }
    }
}

// =========================================================================
// Usage & Billing
// =========================================================================

@Composable
fun UsageBillingSection(state: OrionUiState, vm: OrionViewModel) {
    val summary = state.usageSummary
    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!state.isAuthenticated) {
            SettingBanner("Sign in to view usage counters and billing status.")
        }
        SettingsSectionCard(
            title = "Usage Summary",
            description = "Activity counters and measured model cost for the active workspace.",
        ) {
            if (summary == null) {
                Text(
                    text = if (state.usageLoading) "Loading usage summary..." else "Usage summary not loaded yet.",
                    color = OrionColors.TextSecondary,
                    fontSize = 13.sp,
                )
            } else {
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    StatusPill(
                        text = if (summary.billingConfigured) "Billing configured" else "Billing not configured",
                        color = if (summary.billingConfigured) OrionColors.Success else OrionColors.Medium,
                    )
                    StatusPill(
                        text = if (summary.tokenUsageTracked) "Token ledger active" else "Token ledger inactive",
                        color = if (summary.tokenUsageTracked) OrionColors.Success else OrionColors.High,
                    )
                }
                SettingValueRow(label = "Plan", value = summary.plan?.takeIf { it.isNotBlank() }?.replaceFirstChar { it.uppercase() } ?: "Not set")
                SettingValueRow(label = "Tasks", value = summary.tasksTotal.toString())
                SettingValueRow(label = "Runs", value = summary.runsTotal.toString())
                SettingValueRow(label = "Security Scans", value = summary.securityScansTotal.toString())
                SettingValueRow(label = "Sessions", value = summary.sessionsTotal.toString())
                SettingValueRow(label = "Messages", value = summary.messagesTotal.toString())
                SettingValueRow(
                    label = "Measured Cost",
                    value = formatUsd(summary.measuredCostUsd),
                    description = if (summary.tokenUsageTracked) "Tracked from token ledger usage." else "Token-level usage is not currently tracked for this workspace.",
                )
                SettingValueRow(
                    label = "Budget Limit",
                    value = summary.budgetLimitUsd?.let { formatUsd2(it) } ?: "No workspace budget configured",
                    description = "Configured in Autonomous Agents → AI Cost Budget.",
                )
                if (summary.notice.isNotBlank()) {
                    SettingBanner(summary.notice)
                }
            }
            SettingSecondaryButton(
                text = if (state.usageLoading) "Refreshing..." else "Refresh Usage",
                onClick = { vm.refreshUsage() },
                enabled = state.isAuthenticated && !state.usageLoading,
                modifier = Modifier.fillMaxWidth(),
            )
        }
    }
}
