package com.orion.android.ui.screens

import android.content.ClipData
import android.content.ClipboardManager
import android.content.Context
import android.widget.Toast
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.PickVisualMediaRequest
import androidx.activity.result.contract.ActivityResultContracts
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
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.ArrowBack
import androidx.compose.material.icons.automirrored.outlined.Logout
import androidx.compose.material.icons.outlined.AlternateEmail
import androidx.compose.material.icons.outlined.Apartment
import androidx.compose.material.icons.outlined.CalendarMonth
import androidx.compose.material.icons.outlined.Edit
import androidx.compose.material.icons.outlined.Email
import androidx.compose.material.icons.outlined.PhotoCamera
import androidx.compose.material.icons.outlined.VpnKey
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.ModalBottomSheet
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberModalBottomSheetState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.orion.android.data.model.SettingsDefaults
import com.orion.android.data.model.boolOr
import com.orion.android.data.model.intOr
import com.orion.android.data.model.nullableStr
import com.orion.android.data.model.objOrEmpty
import com.orion.android.data.model.strListOr
import com.orion.android.data.model.strOr
import com.orion.android.ui.components.OrionAvatar
import com.orion.android.ui.components.OrionColorPickerSheet
import com.orion.android.ui.state.OrionUiState
import com.orion.android.ui.state.OrionViewModel
import com.orion.android.ui.theme.OrionColors
import com.orion.android.ui.theme.OrionThemePresets
import com.orion.android.ui.theme.OrionThemeValidator
import com.orion.android.ui.theme.orionTextFieldColors
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put
import java.util.Locale

@Composable
fun ProfileSettingsScreen(
    state: OrionUiState,
    vm: OrionViewModel,
    onBack: () -> Unit,
) {
    val profile = state.profile
    var showEditSheet by remember { mutableStateOf(false) }

    LaunchedEffect(state.isAuthenticated) {
        if (state.isAuthenticated) vm.refreshProfile()
    }

    val displayName = profile?.displayName?.ifBlank { null }
        ?: state.userName.ifBlank { "ORION user" }
    val email = profile?.email?.ifBlank { null }
        ?: state.userEmail.ifBlank { "No email on file" }
    val username = derivedUsername(profile?.githubUsername, email)
    val providerLabel = prettyProviderLabel(profile?.signInProvider.orEmpty())
    val linkedLabels = profile?.linkedProviders.orEmpty().map { provider ->
        if (provider.equals("github", ignoreCase = true) && !profile?.githubUsername.isNullOrBlank()) {
            "GitHub (@${profile?.githubUsername})"
        } else {
            prettyProviderLabel(provider)
        }
    }
    val signInValue = when {
        linkedLabels.size > 1 -> linkedLabels.joinToString(", ")
        providerLabel.isNotBlank() -> providerLabel
        linkedLabels.isNotEmpty() -> linkedLabels.joinToString(", ")
        else -> "Not loaded"
    }
    val workspaceValue = profile?.workspaces
        ?.takeIf { it.isNotEmpty() }
        ?.joinToString(", ") { ws ->
            val name = ws.workspaceName.ifBlank { "Workspace" }
            if (ws.role.isBlank()) name else "$name (${ws.role})"
        }
        ?: "None"
    val joinedValue = profile?.createdAt?.takeIf { it.isNotBlank() }?.take(10) ?: "—"

    if (showEditSheet && state.isAuthenticated) {
        ProfileEditSheet(
            state = state,
            vm = vm,
            onDismiss = { showEditSheet = false },
        )
    }

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(OrionColors.Black)
            .statusBarsPadding()
            .navigationBarsPadding()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 18.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        Row(
            modifier = Modifier
                .fillMaxWidth()
                .padding(top = 10.dp),
        ) {
            Box(
                modifier = Modifier
                    .size(44.dp)
                    .clip(CircleShape)
                    .background(OrionColors.CardBg)
                    .border(1.dp, OrionColors.PillBorder, CircleShape)
                    .clickable(onClick = onBack),
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    imageVector = Icons.AutoMirrored.Outlined.ArrowBack,
                    contentDescription = "Back",
                    tint = OrionColors.TextPrimary,
                    modifier = Modifier.size(22.dp),
                )
            }
        }

        Spacer(modifier = Modifier.height(2.dp))

        Box {
            Box(
                modifier = Modifier
                    .size(96.dp)
                    .clip(CircleShape)
                    .clickable(enabled = state.isAuthenticated) { showEditSheet = true },
            ) {
                OrionAvatar(
                    avatarUrl = state.avatarSource,
                    initials = state.userInitials,
                    contentDescription = "Profile picture",
                    size = 96.dp,
                    initialsFontSize = 30.sp,
                )
            }
            Box(
                modifier = Modifier
                    .align(Alignment.BottomEnd)
                    .size(30.dp)
                    .clip(CircleShape)
                    .background(OrionColors.PillBg)
                    .border(2.dp, OrionColors.Black, CircleShape)
                    .clickable(enabled = state.isAuthenticated) { showEditSheet = true },
                contentAlignment = Alignment.Center,
            ) {
                Icon(
                    imageVector = Icons.Outlined.Edit,
                    contentDescription = "Edit profile",
                    tint = OrionColors.TextPrimary,
                    modifier = Modifier.size(15.dp),
                )
            }
        }

        Spacer(modifier = Modifier.height(14.dp))
        Text(
            text = displayName,
            color = OrionColors.TextPrimary,
            fontSize = 22.sp,
            fontWeight = FontWeight.SemiBold,
            textAlign = TextAlign.Center,
        )

        if (!state.isAuthenticated) {
            Spacer(modifier = Modifier.height(14.dp))
            SettingBanner("Sign in to load and edit your ORION account profile.")
        }

        if (!state.settingsNotice.isNullOrBlank() || !state.settingsError.isNullOrBlank()) {
            Spacer(modifier = Modifier.height(14.dp))
            SettingsFeedback(state)
        }

        Spacer(modifier = Modifier.height(22.dp))

        Column(
            modifier = Modifier
                .fillMaxWidth()
                .clip(RoundedCornerShape(26.dp))
                .background(OrionColors.CardBg)
                .border(1.dp, OrionColors.PillBorder, RoundedCornerShape(26.dp)),
        ) {
            ProfileInfoRow(
                icon = Icons.Outlined.Email,
                label = "Email",
                value = email,
            )
            ProfileCardDivider()
            ProfileInfoRow(
                icon = Icons.Outlined.AlternateEmail,
                label = "Username",
                value = username.ifBlank { "Not set" },
            )
            ProfileCardDivider()
            ProfileInfoRow(
                icon = Icons.Outlined.VpnKey,
                label = "Sign-in",
                value = signInValue,
            )
            ProfileCardDivider()
            ProfileInfoRow(
                icon = Icons.Outlined.Apartment,
                label = "Workspaces",
                value = workspaceValue,
            )
            ProfileCardDivider()
            ProfileInfoRow(
                icon = Icons.Outlined.CalendarMonth,
                label = "Joined",
                value = joinedValue,
            )
        }

        if (state.isAuthenticated) {
            Spacer(modifier = Modifier.height(16.dp))
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .clip(RoundedCornerShape(26.dp))
                    .background(OrionColors.CardBg)
                    .border(1.dp, OrionColors.PillBorder, RoundedCornerShape(26.dp))
                    .clickable {
                        onBack()
                        vm.signOut()
                    },
            ) {
                Row(
                    modifier = Modifier
                        .fillMaxWidth()
                        .padding(horizontal = 20.dp, vertical = 18.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Outlined.Logout,
                        contentDescription = null,
                        tint = OrionColors.Critical,
                        modifier = Modifier.size(22.dp),
                    )
                    Spacer(modifier = Modifier.width(16.dp))
                    Text(
                        text = "Log out",
                        color = OrionColors.Critical,
                        fontSize = 15.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
            }
        }

        Spacer(modifier = Modifier.height(28.dp))
    }
}

@Composable
private fun ProfileCardDivider() {
    HorizontalDivider(
        modifier = Modifier.padding(horizontal = 18.dp),
        color = OrionColors.Divider,
        thickness = 1.dp,
    )
}

private fun derivedUsername(githubUsername: String?, email: String): String {
    val github = githubUsername?.trim()?.removePrefix("@").orEmpty()
    if (github.isNotBlank()) return github
    val cleanEmail = email.trim()
    return if (cleanEmail.contains("@")) cleanEmail.substringBefore("@") else ""
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
private fun ProfileEditSheet(
    state: OrionUiState,
    vm: OrionViewModel,
    onDismiss: () -> Unit,
) {
    val profile = state.profile
    var name by remember(profile?.displayName) {
        mutableStateOf(profile?.displayName?.ifBlank { null } ?: state.userName)
    }
    val busy = state.settingsBusy == "profile"
    val avatarBusy = state.settingsBusy == "avatar"
    val canEdit = state.isAuthenticated && state.settingsBusy == null
    var saveRequested by remember { mutableStateOf(false) }
    var saveStarted by remember { mutableStateOf(false) }

    val email = profile?.email?.ifBlank { null } ?: state.userEmail
    val username = derivedUsername(profile?.githubUsername, email)

    val picker = rememberLauncherForActivityResult(ActivityResultContracts.PickVisualMedia()) { uri ->
        if (uri != null) vm.setLocalAvatarFromUri(uri)
    }
    val openPicker = {
        picker.launch(PickVisualMediaRequest(ActivityResultContracts.PickVisualMedia.ImageOnly))
    }

    LaunchedEffect(busy, state.settingsError) {
        if (saveRequested) {
            if (busy) {
                saveStarted = true
            } else if (saveStarted) {
                saveRequested = false
                saveStarted = false
                if (state.settingsError.isNullOrBlank()) onDismiss()
            }
        }
    }

    ModalBottomSheet(
        onDismissRequest = { if (!busy) onDismiss() },
        sheetState = rememberModalBottomSheetState(skipPartiallyExpanded = true),
        containerColor = OrionColors.CardBg,
        contentColor = OrionColors.TextPrimary,
        shape = RoundedCornerShape(topStart = 28.dp, topEnd = 28.dp),
        dragHandle = null,
        tonalElevation = 0.dp,
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .navigationBarsPadding()
                .imePadding()
                .padding(horizontal = 22.dp)
                .padding(top = 28.dp, bottom = 14.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
        ) {
            Box {
                Box(
                    modifier = Modifier
                        .size(108.dp)
                        .clip(CircleShape)
                        .clickable(enabled = canEdit, onClick = openPicker),
                ) {
                    OrionAvatar(
                        avatarUrl = state.avatarSource,
                        initials = state.userInitials,
                        contentDescription = "Profile picture",
                        size = 108.dp,
                        initialsFontSize = 34.sp,
                    )
                }
                Box(
                    modifier = Modifier
                        .align(Alignment.BottomEnd)
                        .size(34.dp)
                        .clip(CircleShape)
                        .background(OrionColors.PillBg)
                        .border(2.dp, OrionColors.CardBg, CircleShape)
                        .clickable(enabled = canEdit, onClick = openPicker),
                    contentAlignment = Alignment.Center,
                ) {
                    if (avatarBusy) {
                        CircularProgressIndicator(
                            color = OrionColors.TextPrimary,
                            strokeWidth = 2.dp,
                            modifier = Modifier.size(15.dp),
                        )
                    } else {
                        Icon(
                            imageVector = Icons.Outlined.PhotoCamera,
                            contentDescription = "Change photo",
                            tint = OrionColors.TextPrimary,
                            modifier = Modifier.size(17.dp),
                        )
                    }
                }
            }

            Spacer(modifier = Modifier.height(18.dp))

            OutlinedTextField(
                value = name,
                onValueChange = { if (it.length <= 120) name = it },
                label = { Text("Name") },
                singleLine = true,
                enabled = state.isAuthenticated && !busy,
                shape = RoundedCornerShape(28.dp),
                colors = orionTextFieldColors(),
                modifier = Modifier.fillMaxWidth(),
            )

            Spacer(modifier = Modifier.height(12.dp))

            OutlinedTextField(
                value = username,
                onValueChange = {},
                label = { Text("Username") },
                singleLine = true,
                readOnly = true,
                enabled = state.isAuthenticated && !busy,
                shape = RoundedCornerShape(28.dp),
                colors = orionTextFieldColors(),
                modifier = Modifier.fillMaxWidth(),
            )

            Spacer(modifier = Modifier.height(16.dp))

            Text(
                text = "Your profile helps people recognize you.",
                color = OrionColors.TextSecondary,
                fontSize = 13.sp,
                textAlign = TextAlign.Center,
            )

            if (state.localAvatarPath != null) {
                TextButton(
                    onClick = { vm.removeLocalAvatar() },
                    enabled = canEdit,
                ) {
                    Text(
                        text = "Remove photo",
                        color = OrionColors.TextSecondary,
                        fontSize = 12.sp,
                    )
                }
            }

            val sheetError = state.settingsError?.takeIf { it.isNotBlank() }
            if (sheetError != null) {
                Spacer(modifier = Modifier.height(8.dp))
                Text(
                    text = sheetError,
                    color = OrionColors.Critical,
                    fontSize = 12.sp,
                    textAlign = TextAlign.Center,
                )
            }

            Spacer(modifier = Modifier.height(14.dp))

            Button(
                onClick = {
                    if (!busy && name.trim().isNotEmpty()) {
                        saveRequested = true
                        saveStarted = false
                        vm.updateProfile(name, null)
                    }
                },
                enabled = state.isAuthenticated && !busy && name.trim().isNotEmpty(),
                shape = CircleShape,
                colors = ButtonDefaults.buttonColors(
                    containerColor = OrionColors.TextPrimary,
                    contentColor = OrionColors.Black,
                    disabledContainerColor = OrionColors.TextPrimary.copy(alpha = 0.35f),
                    disabledContentColor = OrionColors.Black.copy(alpha = 0.7f),
                ),
                contentPadding = PaddingValues(horizontal = 30.dp, vertical = 14.dp),
            ) {
                Text(
                    text = if (busy) "Saving..." else "Save profile",
                    fontSize = 15.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }

            Spacer(modifier = Modifier.height(4.dp))

            TextButton(
                onClick = { if (!busy) onDismiss() },
                enabled = !busy,
            ) {
                Text(
                    text = "Cancel",
                    color = if (busy) OrionColors.TextMuted else OrionColors.TextPrimary,
                    fontSize = 15.sp,
                    fontWeight = FontWeight.Medium,
                )
            }
        }
    }
}

private fun prettyProviderLabel(raw: String): String {
    val trimmed = raw.trim()
    if (trimmed.isBlank()) return ""
    return when (trimmed.lowercase(Locale.US)) {
        "github" -> "GitHub"
        "supabase" -> "Supabase"
        "google" -> "Google"
        "local" -> "Local"
        else -> trimmed.replaceFirstChar { it.uppercase() }
    }
}

@Composable
private fun ProfileInfoRow(
    icon: ImageVector,
    label: String,
    value: String,
) {
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .padding(horizontal = 20.dp, vertical = 17.dp),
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
            text = label,
            color = OrionColors.TextPrimary,
            fontSize = 15.sp,
            fontWeight = FontWeight.Medium,
        )
        Spacer(modifier = Modifier.width(14.dp))
        Text(
            text = value,
            color = OrionColors.TextSecondary,
            fontSize = 14.sp,
            textAlign = TextAlign.End,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.weight(1f),
        )
    }
}

@Composable
fun SecuritySessionsSection(state: OrionUiState, vm: OrionViewModel) {
    var confirmRevokeAll by remember { mutableStateOf(false) }
    val activeSessions = state.authSessions.filter { it.revokedAt.isNullOrBlank() }

    if (confirmRevokeAll) {
        AlertDialog(
            onDismissRequest = { confirmRevokeAll = false },
            title = { Text("Sign out of all ORION sessions?") },
            text = {
                Text(
                    "This immediately revokes every active ORION server session, including this device, and signs you out here. External Supabase/GitHub sessions are managed separately.",
                )
            },
            confirmButton = {
                TextButton(onClick = {
                    confirmRevokeAll = false
                    vm.revokeAllAuthSessions()
                }) { Text("Revoke All", color = OrionColors.Critical) }
            },
            dismissButton = {
                TextButton(onClick = { confirmRevokeAll = false }) { Text("Cancel") }
            },
        )
    }

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        SettingsSectionCard(
            title = "Security Notice",
            description = "ORION server sessions are enforced through revocable database records.",
        ) {
            SettingBanner(
                "Revoking ORION sessions immediately blocks API/token reuse against this backend. Supabase or GitHub OAuth sessions remain active until signed out at the provider.",
            )
        }
        SettingsSectionCard(
            title = "Active ORION Sessions (${activeSessions.size})",
            description = "Devices currently holding valid ORION server session tokens.",
        ) {
            if (state.sessionsLoading && activeSessions.isEmpty()) {
                Text("Loading active sessions...", color = OrionColors.TextSecondary, fontSize = 13.sp)
            } else if (activeSessions.isEmpty()) {
                Text(
                    "No active revocable server sessions found. Refresh after signing in with a paired session.",
                    color = OrionColors.TextSecondary,
                    fontSize = 13.sp,
                )
            } else {
                activeSessions.forEach { session ->
                    var expanded by remember(session.id) { mutableStateOf(false) }
                    Column(
                        modifier = Modifier.fillMaxWidth(),
                        verticalArrangement = Arrangement.spacedBy(4.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(
                                text = "${session.method.uppercase()} Session" +
                                    if (session.isCurrent) " (Current)" else "",
                                color = OrionColors.TextPrimary,
                                fontSize = 14.sp,
                                fontWeight = FontWeight.SemiBold,
                            )
                            if (session.isCurrent) {
                                StatusPill("This session", OrionColors.Success)
                            } else {
                                SettingSecondaryButton(
                                    text = if (state.settingsBusy == "session:${session.id}") "Revoking..." else "Revoke",
                                    onClick = { vm.revokeAuthSession(session.id) },
                                    enabled = state.settingsBusy != "session:${session.id}",
                                    destructive = true,
                                )
                            }
                        }
                        Text(
                            text = session.userAgent?.takeIf { it.isNotBlank() } ?: "Unknown client",
                            color = OrionColors.TextSecondary,
                            fontSize = 12.sp,
                            maxLines = 2,
                        )
                        Text(
                            text = "IP: ${session.ipAddress?.takeIf { it.isNotBlank() } ?: "unknown"} · Last active: ${formatTimestampLabel(session.lastSeenAt)}",
                            color = OrionColors.TextMuted,
                            fontSize = 11.sp,
                        )
                        Text(
                            text = "Created: ${formatTimestampLabel(session.createdAt)} · Expires: ${formatTimestampLabel(session.expiresAt)}",
                            color = OrionColors.TextMuted,
                            fontSize = 11.sp,
                        )
                        if (expanded) {
                            Text("Session ID: ${session.id}", color = OrionColors.TextMuted, fontSize = 11.sp)
                        }
                        Text(
                            text = if (expanded) "Hide session ID" else "Show session ID",
                            color = OrionColors.UpgradeAccent,
                            fontSize = 11.sp,
                            modifier = Modifier
                                .fillMaxWidth()
                                .then(Modifier)
                                .clickableText { expanded = !expanded },
                        )
                    }
                    Spacer(modifier = Modifier.height(2.dp))
                }
            }
        }
        SettingsSectionCard(
            title = "Bulk Session Controls",
            description = "End access across other or all ORION clients.",
        ) {
            SettingSecondaryButton(
                text = if (state.settingsBusy == "sessions:others") "Signing out others..." else "Sign Out Other Sessions",
                onClick = { vm.revokeOtherAuthSessions() },
                enabled = state.settingsBusy == null && state.isAuthenticated,
                modifier = Modifier.fillMaxWidth(),
            )
            SettingPrimaryButton(
                text = if (state.settingsBusy == "sessions:all") "Revoking..." else "Revoke All Sessions (Sign Out Everywhere)",
                onClick = { confirmRevokeAll = true },
                enabled = state.settingsBusy == null && state.isAuthenticated,
            )
        }
    }
}

private fun Modifier.clickableText(onClick: () -> Unit): Modifier =
    this.clickable(onClick = onClick)

@Composable
fun GeneralSettingsSection(state: OrionUiState, vm: OrionViewModel) {
    val general = state.userPreferences?.preferences?.objOrEmpty("general") ?: SettingsDefaults.general()
    val enabled = state.isAuthenticated && state.settingsBusy != "preferences"
    val workspaceOptions = remember(state.profile) {
        listOf("" to "No default") + state.profile?.workspaces.orEmpty().map {
            it.workspaceId to "${it.workspaceName} (${it.role})"
        }
    }
    val repoOptions = remember(state.repos) {
        listOf("" to "No default") + state.repos.map { it.id to it.fullName }
    }

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!state.isAuthenticated) {
            SettingBanner("Sign in to sync General preferences across your ORION devices.")
        }
        SettingsSectionCard(
            title = "General",
            description = "Defaults for modes, workspace/repository selection, language, timestamps, and startup behavior.",
        ) {
            SettingSingleChoiceChips(
                title = "Default Mode",
                options = listOf("chat" to "Chat", "work" to "Work"),
                selected = general.strOr("default_mode", "chat"),
                onSelect = { value ->
                    vm.updateUserPreferences(
                        nestedPatch("general", "default_mode", JsonPrimitive(value)),
                        "Saved default mode.",
                    )
                },
                description = "Mode selected when starting a fresh ORION session.",
            )
            SettingSelect(
                title = "Default Workspace",
                selectedValue = general.nullableStr("default_workspace_id").orEmpty(),
                options = workspaceOptions,
                onSelect = { value ->
                    vm.updateUserPreferences(
                        nestedPatch(
                            "general",
                            "default_workspace_id",
                            if (value.isBlank()) JsonNull else JsonPrimitive(value),
                        ),
                        "Saved default workspace.",
                    )
                },
                enabled = enabled,
            )
            SettingSelect(
                title = "Default Repository",
                selectedValue = general.nullableStr("default_repo_id").orEmpty(),
                options = repoOptions,
                onSelect = { value ->
                    vm.updateUserPreferences(
                        nestedPatch(
                            "general",
                            "default_repo_id",
                            if (value.isBlank()) JsonNull else JsonPrimitive(value),
                        ),
                        "Saved default repository.",
                    )
                },
                description = if (state.repos.isEmpty()) "No repositories loaded yet; connect GitHub in Repos." else null,
                enabled = enabled,
            )
            SettingSelect(
                title = "Language",
                selectedValue = general.strOr("language", "en"),
                options = SettingsDefaults.languages,
                onSelect = { value ->
                    vm.updateUserPreferences(
                        nestedPatch("general", "language", JsonPrimitive(value)),
                        "Saved language preference.",
                    )
                },
                enabled = enabled,
            )
            SettingSelect(
                title = "Timestamp Format",
                selectedValue = general.strOr("timestamp_format", "relative"),
                options = SettingsDefaults.timestampFormats,
                onSelect = { value ->
                    vm.updateUserPreferences(
                        nestedPatch("general", "timestamp_format", JsonPrimitive(value)),
                        "Saved timestamp format.",
                    )
                },
                enabled = enabled,
            )
            SettingToggleRow(
                title = "Auto-save Editor",
                description = "Persist draft prompt and editor content automatically.",
                checked = general.boolOr("auto_save_editor", true),
                enabled = enabled,
                onCheckedChange = { checked ->
                    vm.updateUserPreferences(
                        nestedPatch("general", "auto_save_editor", JsonPrimitive(checked)),
                        "Saved editor preference.",
                    )
                },
            )
            SettingToggleRow(
                title = "Restore Last Session",
                description = "Reopen the most recent conversation on launch.",
                checked = general.boolOr("restore_last_session", true),
                enabled = enabled,
                onCheckedChange = { checked ->
                    vm.updateUserPreferences(
                        nestedPatch("general", "restore_last_session", JsonPrimitive(checked)),
                        "Saved session restore preference.",
                    )
                },
            )
            SettingToggleRow(
                title = "Confirm Destructive Actions",
                description = "Ask before deleting conversations, repositories, or account data.",
                checked = general.boolOr("confirm_destructive", true),
                enabled = enabled,
                onCheckedChange = { checked ->
                    vm.updateUserPreferences(
                        nestedPatch("general", "confirm_destructive", JsonPrimitive(checked)),
                        "Saved confirmation preference.",
                    )
                },
            )
            SettingSingleChoiceChips(
                title = "Default Execution Location",
                options = listOf("hosted" to "Hosted backend", "local" to "Local sandbox"),
                selected = general.strOr("default_execution_location", "hosted"),
                onSelect = { value ->
                    vm.updateUserPreferences(
                        nestedPatch("general", "default_execution_location", JsonPrimitive(value)),
                        "Saved execution location.",
                    )
                },
                description = "Hosted runs inside the ORION backend sandbox; local uses a self-hosted runner.",
            )
        }
    }
}

@Composable
fun AppearanceSettingsSection(state: OrionUiState, vm: OrionViewModel) {
    val context = LocalContext.current
    val appearance = state.appearance
    val currentMode = appearance.strOr("color_mode", "dark")
    val currentPreset = appearance.strOr("preset", "orion-dark")
    val currentBg = appearance.strOr("background_color", "#0F0F11")
    val currentFg = appearance.strOr("foreground_color", "#EDEDED")
    val currentAccent = appearance.strOr("accent_color", "#10A37F")

    var bgInput by remember(currentBg) { mutableStateOf(currentBg) }
    var fgInput by remember(currentFg) { mutableStateOf(currentFg) }
    var accentInput by remember(currentAccent) { mutableStateOf(currentAccent) }
    var importJson by remember { mutableStateOf("") }
    var importError by remember { mutableStateOf<String?>(null) }
    var colorPickerTarget by remember { mutableStateOf<AppearanceColorField?>(null) }

    val activePreset = OrionThemePresets.byId(currentPreset)
    val bgValid = OrionThemeValidator.isValidHexColor(bgInput)
    val fgValid = OrionThemeValidator.isValidHexColor(fgInput)
    val accentValid = OrionThemeValidator.isValidHexColor(accentInput)
    val contrast = if (bgValid && fgValid) OrionThemeValidator.validateContrast(bgInput, fgInput) else (false to 1.0)
    val canSaveColors = bgValid && fgValid && accentValid && contrast.first

    fun appearancePatchObj(patch: JsonObject): JsonObject = nestedPatch("appearance", patch)

    fun buildNextAppearance(
        colorMode: String = currentMode,
        presetId: String = currentPreset,
        bg: String = currentBg,
        fg: String = currentFg,
        accent: String = currentAccent,
        fontFamily: String = appearance.strOr("font_family", "inter"),
        fontSize: String = appearance.strOr("font_size", "md"),
        density: String = appearance.strOr("density", "comfortable"),
        reducedMotion: Boolean = appearance.boolOr("reduced_motion", false),
    ): JsonObject = buildJsonObject {
        put("color_mode", colorMode)
        put("preset", presetId)
        put("accent_color", accent)
        put("background_color", bg)
        put("foreground_color", fg)
        put("font_family", fontFamily)
        put("font_size", fontSize)
        put("density", density)
        put("reduced_motion", reducedMotion)
        put("custom_overrides", appearance.objOrEmpty("custom_overrides"))
    }

    val target = colorPickerTarget
    if (target != null) {
        val (initialHex, defaultHex) = when (target) {
            AppearanceColorField.ACCENT -> accentInput to activePreset.accent
            AppearanceColorField.BACKGROUND -> bgInput to activePreset.bg
            AppearanceColorField.FOREGROUND -> fgInput to activePreset.text
        }
        OrionColorPickerSheet(
            title = target.title,
            initialHex = initialHex,
            defaultHex = defaultHex,
            onDismiss = { colorPickerTarget = null },
            onConfirm = { hex ->
                when (target) {
                    AppearanceColorField.ACCENT -> accentInput = hex
                    AppearanceColorField.BACKGROUND -> bgInput = hex
                    AppearanceColorField.FOREGROUND -> fgInput = hex
                }
                colorPickerTarget = null
            },
        )
    }

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!state.isAuthenticated) {
            SettingBanner("You are browsing as a guest. Appearance changes are saved on this device and will sync after sign-in.")
        }
        SettingsSectionCard(
            title = "Color Mode",
            description = "Choose dark, light, or follow your Android system theme.",
        ) {
            SettingSingleChoiceChips(
                title = "Mode",
                options = listOf("dark" to "Dark", "light" to "Light", "system" to "System"),
                selected = currentMode,
                onSelect = { mode ->
                    val preset = OrionThemePresets.byId(currentPreset)
                    if (mode == "light" && preset.mode == "dark") {
                        val light = OrionThemePresets.byId("orion-light")
                        val next = buildNextAppearance(
                            colorMode = "light",
                            presetId = light.id,
                            bg = light.bg,
                            fg = light.text,
                            accent = currentAccent,
                        )
                        vm.updateUserPreferences(appearancePatchObj(next), "Switched to light mode.")
                    } else if (mode == "dark" && preset.mode == "light") {
                        val dark = OrionThemePresets.byId("orion-dark")
                        val next = buildNextAppearance(
                            colorMode = "dark",
                            presetId = dark.id,
                            bg = dark.bg,
                            fg = dark.text,
                            accent = currentAccent,
                        )
                        vm.updateUserPreferences(appearancePatchObj(next), "Switched to dark mode.")
                    } else {
                        vm.updateUserPreferences(
                            appearancePatchObj(buildNextAppearance(colorMode = mode)),
                            "Updated color mode.",
                        )
                    }
                },
            )
        }
        SettingsSectionCard(
            title = "Theme Presets",
            description = "Curated palettes with validated contrast for both code and chat surfaces.",
        ) {
            OrionThemePresets.all.forEach { preset ->
                val selected = preset.id == currentPreset
                Column(
                    modifier = Modifier
                        .fillMaxWidth()
                        .then(Modifier),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Text(
                            text = preset.name,
                            color = if (selected) OrionColors.Lime else OrionColors.TextPrimary,
                            fontSize = 14.sp,
                            fontWeight = FontWeight.SemiBold,
                        )
                        if (selected) {
                            StatusPill("Active", OrionColors.Lime)
                        } else {
                            SettingSecondaryButton(
                                text = "Apply",
                                onClick = {
                                    val next = buildNextAppearance(
                                        colorMode = preset.mode,
                                        presetId = preset.id,
                                        bg = preset.bg,
                                        fg = preset.text,
                                        accent = preset.accent,
                                    )
                                    vm.updateUserPreferences(
                                        appearancePatchObj(next),
                                        "Applied preset \"${preset.name}\".",
                                    )
                                },
                                enabled = state.settingsBusy != "preferences",
                            )
                        }
                    }
                    Text(text = preset.description, color = OrionColors.TextMuted, fontSize = 12.sp, lineHeight = 16.sp)
                    Row(horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf(preset.bg, preset.surface, preset.accent, preset.text).forEach { hex ->
                            val color = OrionThemeValidator.parseColor(hex) ?: OrionColors.CardBg
                            StatusPill(hex, color)
                        }
                    }
                }
                Spacer(modifier = Modifier.height(4.dp))
            }
        }
        SettingsSectionCard(
            title = "Custom Colors",
            description = "Tap a color to pick it with the Grid, Spectrum, or Sliders picker. Foreground/background contrast must be at least 4.5:1.",
        ) {
            ColorSettingRow(
                label = "Accent Color",
                value = accentInput,
                enabled = state.settingsBusy != "preferences",
                onClick = { colorPickerTarget = AppearanceColorField.ACCENT },
            )
            ColorSettingRow(
                label = "Background Color",
                value = bgInput,
                enabled = state.settingsBusy != "preferences",
                onClick = { colorPickerTarget = AppearanceColorField.BACKGROUND },
            )
            ColorSettingRow(
                label = "Foreground Color",
                value = fgInput,
                enabled = state.settingsBusy != "preferences",
                onClick = { colorPickerTarget = AppearanceColorField.FOREGROUND },
            )
            val contrastText = when {
                !bgValid || !fgValid -> "Enter #RRGGBB hex colors to validate contrast."
                contrast.first -> String.format(Locale.US, "Contrast %.2f:1 — readable (AA passes).", contrast.second)
                else -> String.format(Locale.US, "Contrast %.2f:1 — below 4.5:1; adjust colors before saving.", contrast.second)
            }
            Text(
                text = contrastText,
                color = if (contrast.first && bgValid && fgValid) OrionColors.Success else OrionColors.High,
                fontSize = 12.sp,
            )
            SettingPrimaryButton(
                text = "Save Custom Colors",
                onClick = {
                    val next = buildNextAppearance(
                        bg = bgInput.uppercase(Locale.US),
                        fg = fgInput.uppercase(Locale.US),
                        accent = accentInput.uppercase(Locale.US),
                    )
                    vm.updateUserPreferences(appearancePatchObj(next), "Saved custom colors.")
                },
                enabled = canSaveColors && state.settingsBusy != "preferences",
            )
        }
        SettingsSectionCard(
            title = "Typography & Density",
            description = "Font family, text scale, spacing density, and motion preferences.",
        ) {
            SettingSelect(
                title = "Font Family",
                selectedValue = appearance.strOr("font_family", "inter"),
                options = listOf("inter" to "Inter (bundled)", "system" to "System default", "mono" to "Monospace"),
                onSelect = { value ->
                    vm.updateUserPreferences(
                        appearancePatchObj(buildNextAppearance(fontFamily = value)),
                        "Saved font family.",
                    )
                },
                enabled = state.settingsBusy != "preferences",
            )
            SettingSingleChoiceChips(
                title = "Font Size",
                options = listOf("sm" to "Small", "md" to "Medium", "lg" to "Large"),
                selected = appearance.strOr("font_size", "md"),
                onSelect = { value ->
                    vm.updateUserPreferences(
                        appearancePatchObj(buildNextAppearance(fontSize = value)),
                        "Saved font size.",
                    )
                },
            )
            SettingSingleChoiceChips(
                title = "Density",
                options = listOf("compact" to "Compact", "comfortable" to "Comfortable", "spacious" to "Spacious"),
                selected = appearance.strOr("density", "comfortable"),
                onSelect = { value ->
                    vm.updateUserPreferences(
                        appearancePatchObj(buildNextAppearance(density = value)),
                        "Saved density.",
                    )
                },
            )
            SettingToggleRow(
                title = "Reduced Motion",
                description = "Minimize non-essential transitions and animations.",
                checked = appearance.boolOr("reduced_motion", false),
                enabled = state.settingsBusy != "preferences",
                onCheckedChange = { checked ->
                    vm.updateUserPreferences(
                        appearancePatchObj(buildNextAppearance(reducedMotion = checked)),
                        "Saved motion preference.",
                    )
                },
            )
        }
        SettingsSectionCard(
            title = "Theme JSON",
            description = "Export the active theme or import a validated appearance object.",
        ) {
            SettingSecondaryButton(
                text = "Copy Theme JSON to Clipboard",
                onClick = {
                    val clipboard = context.getSystemService(Context.CLIPBOARD_SERVICE) as? ClipboardManager
                    clipboard?.setPrimaryClip(ClipData.newPlainText("ORION theme", themeJsonForExport(appearance)))
                    Toast.makeText(context, "Theme JSON copied", Toast.LENGTH_SHORT).show()
                },
                modifier = Modifier.fillMaxWidth(),
            )
            SettingField(
                title = "Import Theme JSON",
                value = importJson,
                onValueChange = {
                    importJson = it
                    importError = null
                },
                description = "Paste a theme JSON object. Invalid presets, hex values, or contrast below 4.5:1 are rejected.",
                singleLine = false,
                minLines = 4,
                placeholder = "{\"preset\":\"orion-light\",\"background_color\":\"#FFFFFF\",...}",
            )
            if (importError != null) {
                Text(importError!!, color = OrionColors.Critical, fontSize = 12.sp)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SettingPrimaryButton(
                    text = "Validate & Apply",
                    onClick = {
                        val (parsed, error) = parseAndValidateAppearanceJson(importJson)
                        if (parsed == null) {
                            importError = error
                        } else {
                            importError = null
                            vm.updateUserPreferences(appearancePatchObj(parsed), "Theme imported and applied.")
                        }
                    },
                    enabled = importJson.isNotBlank() && state.settingsBusy != "preferences",
                    modifier = Modifier.weight(1f),
                )
                SettingSecondaryButton(
                    text = "Defaults",
                    onClick = {
                        importError = null
                        vm.updateUserPreferences(
                            appearancePatchObj(defaultAppearanceJson()),
                            "Restored default appearance.",
                        )
                    },
                    enabled = state.settingsBusy != "preferences",
                )
            }
        }
    }
}

private enum class AppearanceColorField(val title: String) {
    ACCENT("Accent color"),
    BACKGROUND("Background color"),
    FOREGROUND("Foreground color"),
}

@Composable
private fun ColorSettingRow(
    label: String,
    value: String,
    enabled: Boolean,
    onClick: () -> Unit,
) {
    val swatch = OrionThemeValidator.parseColor(value) ?: OrionColors.CardBg
    Row(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(14.dp))
            .background(OrionColors.PillBg)
            .border(1.dp, OrionColors.PillBorder, RoundedCornerShape(14.dp))
            .clickable(enabled = enabled, onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Box(
            modifier = Modifier
                .size(32.dp)
                .clip(CircleShape)
                .background(swatch)
                .border(1.dp, OrionColors.PillBorder, CircleShape),
        )
        Text(
            text = label,
            color = if (enabled) OrionColors.TextPrimary else OrionColors.TextMuted,
            fontSize = 14.sp,
            fontWeight = FontWeight.Medium,
            modifier = Modifier.weight(1f),
        )
        Text(
            text = value.ifBlank { "#RRGGBB" },
            color = OrionColors.TextSecondary,
            fontSize = 13.sp,
        )
    }
}

@Composable
fun NotificationsSettingsSection(state: OrionUiState, vm: OrionViewModel, onNavigate: (com.orion.android.ui.state.OrionDestination) -> Unit) {
    val prefs = state.notificationPreferences?.preferences ?: SettingsDefaults.notificationPreferences()
    val channels = prefs.objOrEmpty("channels")
    val events = prefs.objOrEmpty("events")
    val quiet = prefs.objOrEmpty("quiet_hours")
    val overrides = prefs.objOrEmpty("repo_overrides")
    val emailConfigured = prefs.boolOr("email_configured", false)
    val busy = state.settingsBusy == "notification_prefs"
    val enabled = state.isAuthenticated && !busy

    val quietEnabled = quiet.boolOr("enabled", false)
    val quietStart = quiet.strOr("start", "22:00")
    val quietEnd = quiet.strOr("end", "07:00")
    var startInput by remember(quietStart) { mutableStateOf(quietStart) }
    var endInput by remember(quietEnd) { mutableStateOf(quietEnd) }
    var quietError by remember { mutableStateOf<String?>(null) }
    val timeRegex = Regex("^([01]\\d|2[0-3]):[0-5]\\d$")

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!state.isAuthenticated) {
            SettingBanner("Sign in to manage notification delivery rules.")
        }
        SettingsSectionCard(
            title = "In-App Notification Center (${state.unreadNotifications} unread)",
            description = "Backend-generated approvals, security scans, and task run notifications.",
        ) {
            if (state.notifications.isEmpty()) {
                Text("No notifications loaded yet.", color = OrionColors.TextSecondary, fontSize = 13.sp)
            } else {
                state.notifications.take(5).forEach { item ->
                    Column(
                        modifier = Modifier.fillMaxWidth(),
                        verticalArrangement = Arrangement.spacedBy(2.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                        ) {
                            Text(
                                text = item.title.ifBlank { item.eventType },
                                color = if (item.isRead) OrionColors.TextSecondary else OrionColors.TextPrimary,
                                fontSize = 13.sp,
                                fontWeight = FontWeight.Medium,
                                modifier = Modifier.weight(1f),
                            )
                            if (!item.isRead) {
                                SettingSecondaryButton(
                                    text = "Mark read",
                                    onClick = { vm.markNotificationRead(item.id) },
                                )
                            }
                        }
                        Text(
                            text = item.message.take(160),
                            color = OrionColors.TextMuted,
                            fontSize = 11.sp,
                            lineHeight = 15.sp,
                            maxLines = 2,
                        )
                    }
                }
            }
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                SettingPrimaryButton(
                    text = "Open Notification Center",
                    onClick = { onNavigate(com.orion.android.ui.state.OrionDestination.NOTIFICATIONS) },
                    modifier = Modifier.weight(1f),
                )
                SettingSecondaryButton(
                    text = "Mark All Read",
                    onClick = { vm.markAllNotificationsRead() },
                    enabled = state.unreadNotifications > 0,
                )
            }
        }
        SettingsSectionCard(
            title = "Delivery Channels",
            description = "Choose where ORION delivers notifications. Email requires server-side mail infrastructure.",
        ) {
            SettingToggleRow(
                title = "In-App Notifications",
                description = "Show alerts in the notification center and badge counts.",
                checked = channels.boolOr("in_app", true),
                enabled = enabled,
                onCheckedChange = { checked ->
                    vm.updateNotificationPreferences(
                        nestedPatch("channels", "in_app", JsonPrimitive(checked)),
                        "Saved in-app channel.",
                    )
                },
            )
            SettingToggleRow(
                title = "Desktop / Push Native Notifications",
                description = "Deliver alerts through Android notification channels when alerts are polled.",
                checked = channels.boolOr("desktop_native", true),
                enabled = enabled,
                onCheckedChange = { checked ->
                    vm.updateNotificationPreferences(
                        nestedPatch("channels", "desktop_native", JsonPrimitive(checked)),
                        "Saved native notification channel.",
                    )
                },
            )
            SettingToggleRow(
                title = "Email Notifications",
                description = if (emailConfigured) "Send alerts by email." else "Email delivery is not configured on this ORION server.",
                checked = channels.boolOr("email", false),
                enabled = false,
                onCheckedChange = {},
            )
        }
        SettingsSectionCard(
            title = "Event Rules",
            description = "Select which backend events generate notifications.",
        ) {
            val labels = SettingsDefaults.notificationEventLabels()
            SettingsDefaults.notificationEvents().forEach { eventKey ->
                SettingToggleRow(
                    title = labels[eventKey] ?: eventKey,
                    checked = events.boolOr(eventKey, true),
                    enabled = enabled,
                    onCheckedChange = { checked ->
                        vm.updateNotificationPreferences(
                            buildJsonObject {
                                put(
                                    "events",
                                    buildJsonObject { put(eventKey, checked) },
                                )
                            },
                            "Saved event rule.",
                        )
                    },
                )
            }
            SettingSelect(
                title = "Minimum Severity",
                selectedValue = prefs.strOr("min_severity", "info"),
                options = listOf(
                    "info" to "Info",
                    "warning" to "Warning",
                    "high" to "High",
                    "critical" to "Critical only",
                ),
                onSelect = { value ->
                    vm.updateNotificationPreferences(
                        buildJsonObject { put("min_severity", value) },
                        "Saved minimum severity.",
                    )
                },
                enabled = enabled,
            )
            SettingSelect(
                title = "Delivery Frequency",
                selectedValue = prefs.strOr("frequency", "realtime"),
                options = listOf("realtime" to "Real-time", "digest" to "Digest"),
                onSelect = { value ->
                    vm.updateNotificationPreferences(
                        buildJsonObject { put("frequency", value) },
                        "Saved notification frequency.",
                    )
                },
                enabled = enabled,
            )
        }
        SettingsSectionCard(
            title = "Quiet Hours",
            description = "Suppress non-critical notifications during a daily window (24-hour HH:mm).",
        ) {
            SettingToggleRow(
                title = "Enable Quiet Hours",
                checked = quietEnabled,
                enabled = enabled,
                onCheckedChange = { checked ->
                    vm.updateNotificationPreferences(
                        nestedPatch(
                            "quiet_hours",
                            buildJsonObject {
                                put("enabled", checked)
                                put("start", quietStart)
                                put("end", quietEnd)
                            },
                        ),
                        if (checked) "Quiet hours enabled." else "Quiet hours disabled.",
                    )
                },
            )
            SettingField(
                title = "Start (HH:mm)",
                value = startInput,
                onValueChange = { startInput = it.take(5) },
                enabled = enabled && quietEnabled,
            )
            SettingField(
                title = "End (HH:mm)",
                value = endInput,
                onValueChange = { endInput = it.take(5) },
                enabled = enabled && quietEnabled,
            )
            if (quietError != null) {
                Text(quietError!!, color = OrionColors.Critical, fontSize = 12.sp)
            }
            SettingPrimaryButton(
                text = "Save Quiet Hours",
                onClick = {
                    when {
                        !timeRegex.matches(startInput) || !timeRegex.matches(endInput) -> {
                            quietError = "Use 24-hour HH:mm format, for example 22:00 and 07:00."
                        }
                        else -> {
                            quietError = null
                            vm.updateNotificationPreferences(
                                nestedPatch(
                                    "quiet_hours",
                                    buildJsonObject {
                                        put("enabled", quietEnabled)
                                        put("start", startInput)
                                        put("end", endInput)
                                    },
                                ),
                                "Saved quiet hours.",
                            )
                        }
                    }
                },
                enabled = enabled && quietEnabled,
            )
        }
        SettingsSectionCard(
            title = "Per-Repository Overrides",
            description = "Mute notifications from individual repositories.",
        ) {
            if (state.repos.isEmpty()) {
                Text("No repositories loaded yet.", color = OrionColors.TextSecondary, fontSize = 13.sp)
            } else {
                state.repos.forEach { repository ->
                    val muted = (overrides[repository.id] as? JsonObject)?.boolOr("muted", false) ?: false
                    SettingToggleRow(
                        title = repository.fullName,
                        description = if (muted) "Muted for this repository" else "Notifications enabled",
                        checked = muted,
                        enabled = enabled,
                        onCheckedChange = { checked ->
                            vm.updateNotificationPreferences(
                                buildJsonObject {
                                    put(
                                        "repo_overrides",
                                        buildJsonObject {
                                            put(
                                                repository.id,
                                                buildJsonObject { put("muted", checked) },
                                            )
                                        },
                                    )
                                },
                                if (checked) "Muted ${repository.fullName}." else "Unmuted ${repository.fullName}.",
                            )
                        },
                    )
                }
            }
        }
    }
}

@Composable
fun PersonalizationSettingsSection(state: OrionUiState, vm: OrionViewModel) {
    val prefs = state.userPreferences?.preferences ?: SettingsDefaults.userPreferences()
    val personalization = prefs.objOrEmpty("personalization").let {
        if (it.isEmpty()) SettingsDefaults.personalization() else it
    }
    val workspacePrefs = state.workspacePreferences?.preferences ?: SettingsDefaults.workspacePreferences()
    val wsPersonalization = workspacePrefs.objOrEmpty("personalization")
    val customInstructionsServer = personalization.strOr("custom_instructions", "")
    val frameworkServer = personalization.strOr("framework_conventions", "")
    val languagesServer = personalization.strListOr("coding_languages", listOf("Python", "TypeScript"))
    val fallbackServer = personalization.strListOr("model_fallback_order")
    val sharedInstructionsServer = wsPersonalization.strOr("shared_instructions", "")
    val sharedOrderServer = wsPersonalization.strListOr("shared_provider_order")

    var instructions by remember(customInstructionsServer) { mutableStateOf(customInstructionsServer) }
    var framework by remember(frameworkServer) { mutableStateOf(frameworkServer) }
    var languagesText by remember(languagesServer) { mutableStateOf(languagesServer.joinToString(", ")) }
    var fallbackText by remember(fallbackServer) { mutableStateOf(fallbackServer.joinToString(", ")) }
    var sharedInstructions by remember(sharedInstructionsServer) { mutableStateOf(sharedInstructionsServer) }
    var sharedOrder by remember(sharedOrderServer) { mutableStateOf(sharedOrderServer.joinToString(", ")) }

    val busy = state.settingsBusy == "preferences"
    val wsBusy = state.settingsBusy == "workspace_preferences"
    val enabled = state.isAuthenticated && !busy

    val modelOptions = remember(state.providers, personalization) {
        val current = personalization.strOr("default_model", "")
        val options = mutableListOf("" to "Auto (default routing)")
        if (current.isNotBlank() && state.providers.none { p -> p.models.any { "${p.name}:$it" == current } }) {
            options.add(current to current)
        }
        state.providers.forEach { provider ->
            provider.models.forEach { model -> options.add("${provider.name}:$model" to "${provider.displayName.ifBlank { provider.name }} · $model") }
        }
        options
    }

    fun patchPersonalization(field: String, value: kotlinx.serialization.json.JsonElement, message: String) {
        vm.updateUserPreferences(nestedPatch("personalization", field, value), message)
    }

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!state.isAuthenticated) {
            SettingBanner("Sign in to manage personalization preferences.")
        }
        SettingsSectionCard(
            title = "Custom Agent Instructions",
            description = "Personal coding instructions sent as bounded, untrusted preferences with agent requests.",
        ) {
            SettingField(
                title = "Your Instructions",
                value = instructions,
                onValueChange = { if (it.length <= 4000) instructions = it },
                description = "${instructions.length}/4000 characters.",
                singleLine = false,
                minLines = 4,
                enabled = enabled,
                placeholder = "Explain preferred architecture, testing, and review habits...",
            )
            SettingPrimaryButton(
                text = "Save Instructions",
                onClick = { patchPersonalization("custom_instructions", JsonPrimitive(instructions), "Saved custom instructions.") },
                enabled = enabled && instructions.length <= 4000,
            )
            SettingField(
                title = "Framework Conventions",
                value = framework,
                onValueChange = { framework = it },
                singleLine = false,
                minLines = 3,
                enabled = enabled,
                placeholder = "React Query, FastAPI dependencies, repository layout...",
            )
            SettingPrimaryButton(
                text = "Save Framework Conventions",
                onClick = { patchPersonalization("framework_conventions", JsonPrimitive(framework), "Saved framework conventions.") },
                enabled = enabled,
            )
        }
        SettingsSectionCard(
            title = "Coding & Response Style",
            description = "Default languages, coding style, test discipline, verbosity, and reasoning effort.",
        ) {
            SettingField(
                title = "Coding Languages",
                value = languagesText,
                onValueChange = { languagesText = it },
                description = "Comma-separated, e.g. Python, TypeScript, Kotlin.",
                enabled = enabled,
            )
            SettingPrimaryButton(
                text = "Save Languages",
                onClick = {
                    val parsed = languagesText.split(",").map { it.trim() }.filter { it.isNotBlank() }.distinct()
                    patchPersonalization("coding_languages", com.orion.android.data.model.jsonStringList(parsed), "Saved coding languages.")
                },
                enabled = enabled,
            )
            SettingSelect(
                title = "Coding Style",
                selectedValue = personalization.strOr("coding_style", "clean_modular"),
                options = SettingsDefaults.codingStyles,
                onSelect = { patchPersonalization("coding_style", JsonPrimitive(it), "Saved coding style.") },
                enabled = enabled,
            )
            SettingToggleRow(
                title = "Test Before Change",
                description = "Prefer running tests and verifying changes before proposing edits.",
                checked = personalization.boolOr("test_before_change", true),
                enabled = enabled,
                onCheckedChange = { checked ->
                    patchPersonalization("test_before_change", JsonPrimitive(checked), "Saved testing preference.")
                },
            )
            SettingSelect(
                title = "Response Verbosity",
                selectedValue = personalization.strOr("response_verbosity", "balanced"),
                options = SettingsDefaults.verbosityOptions,
                onSelect = { patchPersonalization("response_verbosity", JsonPrimitive(it), "Saved verbosity.") },
                enabled = enabled,
            )
            SettingSelect(
                title = "Reasoning Effort",
                selectedValue = personalization.strOr("reasoning_effort", "medium"),
                options = SettingsDefaults.reasoningOptions,
                onSelect = { patchPersonalization("reasoning_effort", JsonPrimitive(it), "Saved reasoning effort.") },
                enabled = enabled,
            )
        }
        SettingsSectionCard(
            title = "Default Model & Fallback Order",
            description = "Default model selection and preferred provider fallback sequence.",
        ) {
            SettingSelect(
                title = "Default Model",
                selectedValue = personalization.strOr("default_model", ""),
                options = modelOptions,
                onSelect = { patchPersonalization("default_model", JsonPrimitive(it), "Saved default model.") },
                enabled = enabled,
                description = if (state.providers.isEmpty()) "Open AI Models in the drawer to configure providers first." else null,
            )
            SettingField(
                title = "Model Fallback Order",
                value = fallbackText,
                onValueChange = { fallbackText = it },
                description = "Comma-separated provider names in priority order (default: openrouter, cloudflare, gemini, groq).",
                enabled = enabled,
            )
            SettingPrimaryButton(
                text = "Save Fallback Order",
                onClick = {
                    val parsed = fallbackText.split(",").map { it.trim().lowercase(Locale.US) }.filter { it.isNotBlank() }.distinct()
                    patchPersonalization(
                        "model_fallback_order",
                        com.orion.android.data.model.jsonStringList(parsed),
                        "Saved model fallback order.",
                    )
                },
                enabled = enabled,
            )
        }
        SettingsSectionCard(
            title = "Workspace Shared Instructions",
            description = "Shared with every member of ${state.profile?.workspaces?.firstOrNull { it.workspaceId == state.activeWorkspaceId }?.workspaceName ?: "your active workspace"}. Requires workspace admin/owner role.",
        ) {
            SettingField(
                title = "Shared Instructions",
                value = sharedInstructions,
                onValueChange = { sharedInstructions = it },
                singleLine = false,
                minLines = 3,
                enabled = state.isAuthenticated && !wsBusy,
            )
            SettingField(
                title = "Shared Provider Order",
                value = sharedOrder,
                onValueChange = { sharedOrder = it },
                description = "Comma-separated provider names.",
                enabled = state.isAuthenticated && !wsBusy,
            )
            SettingPrimaryButton(
                text = if (wsBusy) "Saving..." else "Save Workspace Personalization",
                onClick = {
                    val patch = buildJsonObject {
                        put(
                            "personalization",
                            buildJsonObject {
                                put("shared_instructions", sharedInstructions)
                                put(
                                    "shared_provider_order",
                                    com.orion.android.data.model.jsonStringList(
                                        sharedOrder.split(",").map { it.trim().lowercase(Locale.US) }.filter { it.isNotBlank() }.distinct(),
                                    ),
                                )
                            },
                        )
                    }
                    vm.updateWorkspacePreferences(patch, "Saved workspace personalization.")
                },
                enabled = state.isAuthenticated && !wsBusy,
            )
        }
    }
}

@Composable
fun ShortcutsSettingsSection(state: OrionUiState, vm: OrionViewModel) {
    val shortcuts = state.shortcuts
    val bindings = shortcuts?.bindings ?: remember { SettingsDefaults.shortcuts().mapValues { (it.value as JsonPrimitive).content } }
    var filter by remember { mutableStateOf("") }
    var editingId by remember { mutableStateOf<String?>(null) }
    var editValue by remember { mutableStateOf("") }

    val filtered = remember(filter, bindings) {
        val q = filter.trim().lowercase(Locale.US)
        SettingsDefaults.shortcutMeta().filter { meta ->
            q.isBlank() ||
                meta.label.lowercase(Locale.US).contains(q) ||
                meta.description.lowercase(Locale.US).contains(q) ||
                (bindings[meta.id] ?: "").lowercase(Locale.US).contains(q)
        }
    }

    Column(verticalArrangement = Arrangement.spacedBy(14.dp)) {
        SettingsFeedback(state)
        if (!state.isAuthenticated) {
            SettingBanner("Sign in to sync keyboard shortcut bindings.")
        }
        SettingsSectionCard(
            title = "Keyboard Shortcuts",
            description = "Customize command bindings. Reserved system/browser shortcuts and duplicates are rejected by the server.",
        ) {
            SettingField(
                title = "Filter Shortcuts",
                value = filter,
                onValueChange = { filter = it },
                placeholder = "Filter by name or key combo...",
            )
            SettingSecondaryButton(
                text = if (state.settingsBusy == "shortcuts:reset") "Resetting..." else "Reset to Defaults",
                onClick = {
                    editingId = null
                    vm.resetShortcuts()
                },
                enabled = state.isAuthenticated && state.settingsBusy == null,
                modifier = Modifier.fillMaxWidth(),
            )
            filtered.forEach { meta ->
                val combo = bindings[meta.id] ?: shortcuts?.defaults?.get(meta.id) ?: ""
                val isEditing = editingId == meta.id
                Column(
                    modifier = Modifier.fillMaxWidth(),
                    verticalArrangement = Arrangement.spacedBy(4.dp),
                ) {
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.SpaceBetween,
                    ) {
                        Column(modifier = Modifier.weight(1f)) {
                            Text(text = meta.label, color = OrionColors.TextPrimary, fontSize = 14.sp, fontWeight = FontWeight.Medium)
                            Text(text = meta.description, color = OrionColors.TextMuted, fontSize = 11.sp, lineHeight = 15.sp)
                        }
                        Spacer(modifier = Modifier.width(8.dp))
                        SettingSecondaryButton(
                            text = combo.ifBlank { "Unassigned" },
                            onClick = {
                                if (isEditing) {
                                    editingId = null
                                } else {
                                    editingId = meta.id
                                    editValue = combo
                                }
                            },
                            enabled = state.isAuthenticated,
                        )
                    }
                    if (isEditing) {
                        SettingField(
                            title = "New Combination",
                            value = editValue,
                            onValueChange = { editValue = it },
                            placeholder = "e.g. Mod+Shift+K or Alt+G",
                            enabled = state.settingsBusy != "shortcut:${meta.id}",
                        )
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            SettingPrimaryButton(
                                text = "Save",
                                onClick = {
                                    vm.updateShortcut(meta.id, editValue)
                                    editingId = null
                                },
                                enabled = editValue.isNotBlank() && state.settingsBusy == null,
                                modifier = Modifier.weight(1f),
                            )
                            SettingSecondaryButton(
                                text = "Cancel",
                                onClick = { editingId = null },
                            )
                        }
                    }
                }
            }
            if (filtered.isEmpty()) {
                Text("No shortcuts match \"$filter\".", color = OrionColors.TextSecondary, fontSize = 13.sp)
            }
        }
    }
}
