package com.orion.android.ui.screens

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Icon
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextDecoration
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.orion.android.R
import com.orion.android.ui.state.OrionUiState
import com.orion.android.ui.theme.OrionColors
import com.orion.android.ui.theme.orionTextFieldColors

@Composable
fun LoginScreen(
    state: OrionUiState,
    onContinueWithGoogle: () -> Unit,
    onEmailAuth: (email: String, password: String, isSignUp: Boolean) -> Unit,
    onCompletePairingWithCode: (String) -> Unit,
    onRetrySupabaseConfig: () -> Unit,
    onContinueAsGuest: () -> Unit,
    onOpenBackendSettings: () -> Unit,
    onSaveSupabaseConfig: (url: String, anonKey: String) -> Unit,
    onClearSupabaseConfig: () -> Unit,
    onBack: (() -> Unit)? = null,
) {
    var showEmailForm by remember { mutableStateOf(false) }
    var showSupabaseForm by remember { mutableStateOf(false) }
    var isSignUp by remember { mutableStateOf(false) }
    var email by remember(state.userEmail) { mutableStateOf(state.userEmail) }
    var password by remember { mutableStateOf("") }
    var pairingCode by remember { mutableStateOf("") }
    var supabaseUrlInput by remember(state.supabaseUrl) { mutableStateOf(state.supabaseUrl) }
    var supabaseKeyInput by remember(state.supabaseAnonKey) { mutableStateOf(state.supabaseAnonKey) }

    val fieldColors = orionTextFieldColors()

    Column(
        modifier = Modifier
            .fillMaxSize()
            .background(OrionColors.Black)
            .statusBarsPadding()
            .navigationBarsPadding()
            .imePadding()
            .verticalScroll(rememberScrollState())
            .padding(horizontal = 24.dp),
        horizontalAlignment = Alignment.CenterHorizontally,
    ) {
        if (onBack != null && state.guestMode) {
            Row(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(top = 10.dp),
            ) {
                Row(
                    modifier = Modifier
                        .clip(CircleShape)
                        .clickable(onClick = onBack)
                        .padding(horizontal = 6.dp, vertical = 8.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Icon(
                        imageVector = Icons.AutoMirrored.Outlined.ArrowBack,
                        contentDescription = "Back",
                        tint = OrionColors.TextPrimary,
                        modifier = Modifier.size(20.dp),
                    )
                    Spacer(modifier = Modifier.width(6.dp))
                    Text(
                        text = "Back to guest chat",
                        color = OrionColors.TextPrimary,
                        fontSize = 14.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
            }
        }

        Spacer(modifier = Modifier.height(36.dp))

        Image(
            painter = painterResource(id = R.drawable.orion_logo),
            contentDescription = "ORION logo",
            contentScale = ContentScale.Fit,
            modifier = Modifier.size(width = 96.dp, height = 112.dp),
        )

        Spacer(modifier = Modifier.height(14.dp))

        Text(
            text = "Welcome to ORION",
            fontSize = 30.sp,
            fontWeight = FontWeight.SemiBold,
            color = OrionColors.TextPrimary,
            letterSpacing = (-0.5).sp,
            textAlign = TextAlign.Center,
        )

        Spacer(modifier = Modifier.height(10.dp))

        Text(
            text = "Bring your repositories, your bugs, and your\nnext Draft PR. Log in for the full experience.",
            fontSize = 15.sp,
            lineHeight = 22.sp,
            color = OrionColors.TextSecondary,
            textAlign = TextAlign.Center,
        )

        if (showEmailForm) {
            Spacer(modifier = Modifier.height(20.dp))
            EmailAuthCard(
                email = email,
                password = password,
                isSignUp = isSignUp,
                isBusy = state.isBusy,
                onEmailChange = { email = it },
                onPasswordChange = { password = it },
                onToggleMode = { isSignUp = !isSignUp },
                onSubmit = { onEmailAuth(email, password, isSignUp) },
                onCancel = { showEmailForm = false },
            )
        }

        if (showSupabaseForm) {
            Spacer(modifier = Modifier.height(16.dp))
            SupabaseConfigCard(
                url = supabaseUrlInput,
                anonKey = supabaseKeyInput,
                manual = state.supabaseManual,
                onUrlChange = { supabaseUrlInput = it },
                onKeyChange = { supabaseKeyInput = it },
                onSave = {
                    onSaveSupabaseConfig(supabaseUrlInput, supabaseKeyInput)
                },
                onClear = {
                    onClearSupabaseConfig()
                    supabaseUrlInput = ""
                    supabaseKeyInput = ""
                },
                onClose = { showSupabaseForm = false },
            )
        }

        Spacer(modifier = Modifier.height(24.dp))

        // Feedback banners
        if (!state.errorMessage.isNullOrBlank()) {
            Text(
                text = state.errorMessage,
                color = OrionColors.Critical,
                fontSize = 13.sp,
                lineHeight = 18.sp,
                textAlign = TextAlign.Center,
                modifier = Modifier.padding(bottom = 10.dp),
            )
        }
        if (!state.statusMessage.isNullOrBlank()) {
            Text(
                text = state.statusMessage,
                color = OrionColors.Success,
                fontSize = 13.sp,
                lineHeight = 18.sp,
                textAlign = TextAlign.Center,
                modifier = Modifier.padding(bottom = 10.dp),
            )
        }
        if (!state.errorMessage.isNullOrBlank() &&
            (state.errorMessage.contains("Supabase", ignoreCase = true) ||
                state.errorMessage.contains("config", ignoreCase = true))
        ) {
            Row(
                modifier = Modifier.padding(bottom = 10.dp),
                horizontalArrangement = Arrangement.spacedBy(8.dp),
            ) {
                OutlinedButton(
                    onClick = {
                        showSupabaseForm = true
                        onRetrySupabaseConfig()
                    },
                    shape = CircleShape,
                    border = androidx.compose.foundation.BorderStroke(1.dp, OrionColors.PillBorder),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = OrionColors.TextPrimary),
                ) {
                    Text(
                        text = "Retry config",
                        color = OrionColors.TextPrimary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
                OutlinedButton(
                    onClick = { showSupabaseForm = true },
                    shape = CircleShape,
                    border = androidx.compose.foundation.BorderStroke(1.dp, OrionColors.PillBorder),
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = OrionColors.TextPrimary),
                ) {
                    Text(
                        text = "Supabase settings",
                        color = OrionColors.TextPrimary,
                        fontSize = 13.sp,
                        fontWeight = FontWeight.Medium,
                    )
                }
            }
        }

        if (state.pairingPending) {
            PairingPendingCard(
                code = pairingCode,
                onCodeChange = { pairingCode = it },
                isBusy = state.isBusy,
                onComplete = { onCompletePairingWithCode(pairingCode) },
                onRestart = {
                    pairingCode = ""
                    onContinueWithGoogle()
                },
            )
            Spacer(modifier = Modifier.height(12.dp))
        }

        // Disclaimer
        Text(
            text = "ORION can make mistakes. Always review Draft PRs and security changes before merging.",
            color = OrionColors.TextSecondary,
            fontSize = 12.sp,
            lineHeight = 17.sp,
            textAlign = TextAlign.Center,
        )
        Text(
            text = "Backend: ${state.baseUrl.trimEnd('/')} (tap to change)",
            color = OrionColors.TextMuted,
            fontSize = 11.sp,
            textDecoration = TextDecoration.Underline,
            modifier = Modifier
                .clickable(onClick = onOpenBackendSettings)
                .padding(top = 6.dp),
        )
        val supabaseSummary = when {
            state.supabaseUrl.isBlank() -> "Supabase: not configured (tap to set up manually)"
            else -> "Supabase: ${state.supabaseUrl.removePrefix("https://").removePrefix("http://")}${if (state.supabaseManual) " (manual)" else ""} · tap to edit"
        }
        Text(
            text = supabaseSummary,
            color = if (state.supabaseUrl.isBlank()) OrionColors.High else OrionColors.TextMuted,
            fontSize = 11.sp,
            textDecoration = TextDecoration.Underline,
            modifier = Modifier
                .clickable { showSupabaseForm = !showSupabaseForm }
                .padding(top = 4.dp, bottom = 16.dp),
        )

        // 1. Primary white pill: Continue with Google (real Supabase OAuth)
        Button(
            onClick = onContinueWithGoogle,
            enabled = !state.isBusy,
            shape = CircleShape,
            colors = ButtonDefaults.buttonColors(
                containerColor = Color.White,
                contentColor = Color(0xFF111111),
                disabledContainerColor = Color.White.copy(alpha = 0.55f),
                disabledContentColor = Color(0xFF111111),
            ),
            modifier = Modifier
                .fillMaxWidth()
                .height(54.dp),
        ) {
            if (state.isBusy) {
                CircularProgressIndicator(
                    color = Color(0xFF111111),
                    strokeWidth = 2.dp,
                    modifier = Modifier.size(20.dp),
                )
            } else {
                GoogleGIcon(modifier = Modifier.size(20.dp))
                Spacer(modifier = Modifier.width(10.dp))
                Text(
                    text = "Continue with Google",
                    color = Color(0xFF111111),
                    fontSize = 16.sp,
                    fontWeight = FontWeight.SemiBold,
                )
            }
        }

        Spacer(modifier = Modifier.height(12.dp))

        // 2. Outlined pill: Continue with email (real Supabase email/password)
        OutlinedButton(
            onClick = { showEmailForm = true },
            enabled = !state.isBusy,
            shape = CircleShape,
            border = androidx.compose.foundation.BorderStroke(1.dp, OrionColors.PillBorder),
            colors = ButtonDefaults.outlinedButtonColors(
                containerColor = Color.Transparent,
                contentColor = OrionColors.TextPrimary,
            ),
            modifier = Modifier
                .fillMaxWidth()
                .height(54.dp),
        ) {
            Text(
                text = "Continue with email",
                fontSize = 16.sp,
                fontWeight = FontWeight.Medium,
            )
        }

        Spacer(modifier = Modifier.height(12.dp))

        // 3. Outlined pill: Continue as guest
        OutlinedButton(
            onClick = onContinueAsGuest,
            enabled = !state.isBusy,
            shape = CircleShape,
            border = androidx.compose.foundation.BorderStroke(1.dp, OrionColors.PillBorder),
            colors = ButtonDefaults.outlinedButtonColors(
                containerColor = Color.Transparent,
                contentColor = OrionColors.TextPrimary,
            ),
            modifier = Modifier
                .fillMaxWidth()
                .height(54.dp),
        ) {
            Text(
                text = "Continue as guest",
                fontSize = 16.sp,
                fontWeight = FontWeight.Medium,
            )
        }

        Spacer(modifier = Modifier.height(28.dp))
    }
}

@Composable
private fun PairingPendingCard(
    code: String,
    onCodeChange: (String) -> Unit,
    isBusy: Boolean,
    onComplete: () -> Unit,
    onRestart: () -> Unit,
) {
    val fieldColors = orionTextFieldColors()
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(22.dp))
            .background(OrionColors.InfoBg)
            .border(1.dp, OrionColors.InfoBorder, RoundedCornerShape(22.dp))
            .padding(16.dp),
    ) {
        Text(
            text = "Finish Google sign-in",
            color = OrionColors.TextPrimary,
            fontSize = 16.sp,
            fontWeight = FontWeight.SemiBold,
        )
        Spacer(modifier = Modifier.height(4.dp))
        Text(
            text = "Complete Google sign-in in the browser that opened. If you were not returned to the app automatically, copy the one-time code shown in the browser and paste it here.",
            color = OrionColors.TextSecondary,
            fontSize = 12.sp,
            lineHeight = 17.sp,
        )
        Spacer(modifier = Modifier.height(10.dp))
        OutlinedTextField(
            value = code,
            onValueChange = onCodeChange,
            label = { Text("One-time code") },
            placeholder = { Text("Paste code from browser") },
            singleLine = true,
            shape = RoundedCornerShape(14.dp),
            colors = fieldColors,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(modifier = Modifier.height(10.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                onClick = onComplete,
                enabled = !isBusy && code.isNotBlank(),
                shape = CircleShape,
                colors = ButtonDefaults.buttonColors(
                    containerColor = OrionColors.Lime,
                    contentColor = OrionColors.LimeInk,
                ),
                modifier = Modifier.weight(1f),
            ) {
                Text(
                    text = if (isBusy) "Verifying..." else "Finish sign-in",
                    fontWeight = FontWeight.SemiBold,
                )
            }
            OutlinedButton(
                onClick = onRestart,
                enabled = !isBusy,
                shape = CircleShape,
                border = androidx.compose.foundation.BorderStroke(1.dp, OrionColors.PillBorder),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = OrionColors.TextPrimary),
            ) {
                Text(
                    text = "Restart",
                    color = OrionColors.TextPrimary,
                )
            }
        }
    }
}

@Composable
private fun EmailAuthCard(
    email: String,
    password: String,
    isSignUp: Boolean,
    isBusy: Boolean,
    onEmailChange: (String) -> Unit,
    onPasswordChange: (String) -> Unit,
    onToggleMode: () -> Unit,
    onSubmit: () -> Unit,
    onCancel: () -> Unit,
) {
    val fieldColors = orionTextFieldColors()

    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(22.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, OrionColors.PillBorder, RoundedCornerShape(22.dp))
            .padding(16.dp),
    ) {
        Text(
            text = if (isSignUp) "Create account" else "Sign in with email",
            color = OrionColors.TextPrimary,
            fontSize = 16.sp,
            fontWeight = FontWeight.SemiBold,
        )
        Spacer(modifier = Modifier.height(10.dp))
        OutlinedTextField(
            value = email,
            onValueChange = onEmailChange,
            label = { Text("Email") },
            singleLine = true,
            shape = RoundedCornerShape(14.dp),
            colors = fieldColors,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(modifier = Modifier.height(8.dp))
        OutlinedTextField(
            value = password,
            onValueChange = onPasswordChange,
            label = { Text("Password") },
            visualTransformation = PasswordVisualTransformation(),
            singleLine = true,
            shape = RoundedCornerShape(14.dp),
            colors = fieldColors,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(modifier = Modifier.height(12.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Button(
                onClick = onSubmit,
                enabled = !isBusy,
                shape = CircleShape,
                colors = ButtonDefaults.buttonColors(
                    containerColor = OrionColors.Lime,
                    contentColor = OrionColors.LimeInk,
                ),
                modifier = Modifier.weight(1f),
            ) {
                Text(
                    text = if (isSignUp) "Sign up" else "Sign in",
                    fontWeight = FontWeight.SemiBold,
                )
            }
            OutlinedButton(
                onClick = onCancel,
                shape = CircleShape,
                border = androidx.compose.foundation.BorderStroke(1.dp, OrionColors.PillBorder),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = OrionColors.TextSecondary),
            ) {
                Text("Close")
            }
        }
        Spacer(modifier = Modifier.height(8.dp))
        Text(
            text = if (isSignUp) "Already have an account? Sign in" else "New to ORION? Create an account",
            color = OrionColors.TextSecondary,
            fontSize = 13.sp,
            textAlign = TextAlign.Center,
            modifier = Modifier
                .fillMaxWidth()
                .clickable(onClick = onToggleMode)
                .padding(vertical = 4.dp),
        )
    }
}

@Composable
private fun SupabaseConfigCard(
    url: String,
    anonKey: String,
    manual: Boolean,
    onUrlChange: (String) -> Unit,
    onKeyChange: (String) -> Unit,
    onSave: () -> Unit,
    onClear: () -> Unit,
    onClose: () -> Unit,
) {
    val fieldColors = orionTextFieldColors()
    Column(
        modifier = Modifier
            .fillMaxWidth()
            .clip(RoundedCornerShape(22.dp))
            .background(OrionColors.CardBg)
            .border(1.dp, OrionColors.PillBorder, RoundedCornerShape(22.dp))
            .padding(16.dp),
    ) {
        Text(
            text = "Supabase settings",
            color = OrionColors.TextPrimary,
            fontSize = 16.sp,
            fontWeight = FontWeight.SemiBold,
        )
        Spacer(modifier = Modifier.height(4.dp))
        Text(
            text = "Used only if the backend config endpoint is rate-limited or offline. Stored on this device; never sent anywhere except your Supabase project.",
            color = OrionColors.TextSecondary,
            fontSize = 12.sp,
            lineHeight = 17.sp,
        )
        Spacer(modifier = Modifier.height(10.dp))
        OutlinedTextField(
            value = url,
            onValueChange = onUrlChange,
            label = { Text("Supabase Project URL") },
            placeholder = { Text("https://<project>.supabase.co") },
            singleLine = true,
            shape = RoundedCornerShape(14.dp),
            colors = fieldColors,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(modifier = Modifier.height(8.dp))
        OutlinedTextField(
            value = anonKey,
            onValueChange = onKeyChange,
            label = { Text("Supabase anon (publishable) key") },
            singleLine = true,
            visualTransformation = PasswordVisualTransformation(),
            shape = RoundedCornerShape(14.dp),
            colors = fieldColors,
            modifier = Modifier.fillMaxWidth(),
        )
        Spacer(modifier = Modifier.height(12.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(
                onClick = onSave,
                shape = CircleShape,
                colors = ButtonDefaults.buttonColors(
                    containerColor = OrionColors.Lime,
                    contentColor = OrionColors.LimeInk,
                ),
                modifier = Modifier.weight(1f),
            ) {
                Text("Save", fontWeight = FontWeight.SemiBold)
            }
            OutlinedButton(
                onClick = onClose,
                shape = CircleShape,
                border = androidx.compose.foundation.BorderStroke(1.dp, OrionColors.PillBorder),
                colors = ButtonDefaults.outlinedButtonColors(contentColor = OrionColors.TextSecondary),
            ) {
                Text("Close")
            }
        }
        if (manual) {
            Spacer(modifier = Modifier.height(6.dp))
            Text(
                text = "Reset to backend-provided config",
                color = OrionColors.UpgradeAccent,
                fontSize = 12.sp,
                modifier = Modifier
                    .clickable(onClick = onClear)
                    .padding(vertical = 4.dp),
            )
        }
    }
}

@Composable
private fun GoogleGIcon(modifier: Modifier = Modifier) {
    Canvas(modifier = modifier) {
        val strokeWidth = size.minDimension * 0.22f
        val stroke = Stroke(width = strokeWidth, cap = StrokeCap.Butt)
        val pad = strokeWidth / 2f
        val arcSize = Size(size.width - strokeWidth, size.height - strokeWidth)
        val topLeft = Offset(pad, pad)

        // Red top arc
        drawArc(Color(0xFFEA4335), -145f, 100f, false, topLeft, arcSize, style = stroke)
        // Yellow left arc
        drawArc(Color(0xFFFBBC05), 145f, 70f, false, topLeft, arcSize, style = stroke)
        // Green bottom arc
        drawArc(Color(0xFF34A853), 45f, 100f, false, topLeft, arcSize, style = stroke)
        // Blue right arc
        drawArc(Color(0xFF4285F4), -10f, 55f, false, topLeft, arcSize, style = stroke)
        // Blue crossbar
        drawLine(
            color = Color(0xFF4285F4),
            start = Offset(size.width * 0.50f, size.height * 0.50f),
            end = Offset(size.width * 0.92f, size.height * 0.50f),
            strokeWidth = strokeWidth,
            cap = StrokeCap.Butt,
        )
    }
}
