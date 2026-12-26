package com.orion.android

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.graphics.Color as AndroidColor
import android.os.Build
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.SystemBarStyle
import androidx.activity.compose.BackHandler
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.activity.result.contract.ActivityResultContracts
import androidx.activity.viewModels
import androidx.compose.material3.DrawerValue
import androidx.compose.material3.ModalNavigationDrawer
import androidx.compose.material3.rememberDrawerState
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.SideEffect
import androidx.compose.ui.platform.LocalView
import com.orion.android.ui.theme.LocalOrionPalette
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.ui.graphics.Color
import androidx.core.content.ContextCompat
import com.orion.android.data.worker.OrionNotificationWorker
import com.orion.android.ui.components.OrionDrawerContent
import com.orion.android.ui.screens.ApprovalsScreen
import com.orion.android.ui.screens.AutomationsScreen
import com.orion.android.ui.screens.ChatScreen
import com.orion.android.ui.screens.GitHubScreen
import com.orion.android.ui.screens.LoginScreen
import com.orion.android.ui.screens.MemoryScreen
import com.orion.android.ui.screens.NotificationsScreen
import com.orion.android.ui.screens.ProvidersScreen
import com.orion.android.ui.screens.ReposScreen
import com.orion.android.ui.screens.SecurityScreen
import com.orion.android.ui.screens.SettingsScreen
import com.orion.android.ui.state.OrionDestination
import com.orion.android.ui.state.OrionUiState
import com.orion.android.ui.state.OrionViewModel
import com.orion.android.ui.theme.OrionTheme
import kotlinx.coroutines.launch

class MainActivity : ComponentActivity() {

    private val vm: OrionViewModel by viewModels()

    private val requestNotifPermission = registerForActivityResult(
        ActivityResultContracts.RequestPermission(),
    ) { _ -> }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge(
            statusBarStyle = SystemBarStyle.dark(AndroidColor.BLACK),
            navigationBarStyle = SystemBarStyle.dark(AndroidColor.BLACK),
        )

        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val granted = ContextCompat.checkSelfPermission(
                this,
                Manifest.permission.POST_NOTIFICATIONS,
            ) == PackageManager.PERMISSION_GRANTED
            if (!granted) {
                requestNotifPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
            }
        }

        OrionNotificationWorker.schedule(this)
        vm.handleAuthCallbackUri(intent?.data)

        setContent {
            OrionRoot(vm)
        }
    }

    override fun onNewIntent(intent: Intent) {
        super.onNewIntent(intent)
        setIntent(intent)
        vm.handleAuthCallbackUri(intent.data)
    }
}

@Composable
private fun OrionRoot(vm: OrionViewModel) {
    val state by vm.ui.collectAsState()
    OrionTheme(appearance = state.appearance) {
        val palette = LocalOrionPalette.current
        val view = LocalView.current
        SideEffect {
            val window = (view.context as? android.app.Activity)?.window ?: return@SideEffect
            val controller = androidx.core.view.WindowCompat.getInsetsController(window, view)
            controller.isAppearanceLightStatusBars = !palette.isDark
            controller.isAppearanceLightNavigationBars = !palette.isDark
        }
        OrionApp(vm, state)
    }
}

@Composable
private fun OrionApp(vm: OrionViewModel, state: OrionUiState) {
    if ((!state.isAuthenticated && !state.guestMode) || state.showLogin) {
        LoginScreen(
            state = state,
            onContinueWithGoogle = vm::continueWithGoogleSupabase,
            onEmailAuth = vm::signInWithSupabaseEmail,
            onCompletePairingWithCode = vm::completePairingWithCode,
            onRetrySupabaseConfig = { vm.refreshSupabaseConfig(showErrors = true) },
            onContinueAsGuest = vm::continueAsGuest,
            onOpenBackendSettings = vm::openSettingsFromLogin,
            onSaveSupabaseConfig = vm::saveSupabaseConfig,
            onClearSupabaseConfig = vm::clearSupabaseConfig,
            onBack = if (state.guestMode) vm::closeLoginScreen else null,
        )
        return
    }

    val drawerState = rememberDrawerState(DrawerValue.Closed)
    val scope = rememberCoroutineScope()

    val openDrawer: () -> Unit = {
        vm.refreshSessions()
        scope.launch { drawerState.open() }
    }
    val closeDrawer: () -> Unit = { scope.launch { drawerState.close() } }

    BackHandler(
        enabled = state.destination != OrionDestination.CHAT || drawerState.isOpen,
    ) {
        if (drawerState.isOpen) {
            closeDrawer()
        } else {
            vm.navigate(OrionDestination.CHAT)
        }
    }

    ModalNavigationDrawer(
        drawerState = drawerState,
        scrimColor = Color.Black.copy(alpha = 0.65f),
        drawerContent = {
            OrionDrawerContent(
                state = state,
                onNavigate = { dest ->
                    vm.navigate(dest)
                    closeDrawer()
                },
                onSelectSession = { session ->
                    vm.openSession(session)
                    closeDrawer()
                },
                onDeleteSession = { session -> vm.deleteSession(session.id) },
                onNewChat = {
                    vm.startNewChat()
                    closeDrawer()
                },
                onRetrySessions = vm::refreshSessions,
            )
        },
    ) {
        when (state.destination) {
            OrionDestination.CHAT -> ChatScreen(
                state = state,
                onOpenDrawer = openDrawer,
                onNavigate = vm::navigate,
                onComposerChange = vm::setComposerText,
                onSend = { vm.sendPrompt() },
                onQuickPrompt = { prompt -> vm.sendPrompt(prompt) },
                onDismissBanner = vm::clearBanner,
                onSelectRepo = vm::selectRepo,
                onSelectModel = vm::selectModel,
                onDecideDraftPr = { messageId, decision -> vm.decideDraftPr(messageId, decision) },
                onFixAlert = vm::fixMonitoringAlert,
            )

            OrionDestination.REPOS -> ReposScreen(
                state = state,
                onOpenDrawer = openDrawer,
                onRefresh = vm::refreshRepos,
                onSelectRepo = { repo ->
                    vm.selectRepo(repo)
                    vm.navigate(OrionDestination.CHAT)
                },
                onOpenGitHub = { vm.navigate(OrionDestination.GITHUB) },
            )

            OrionDestination.GITHUB -> GitHubScreen(
                state = state,
                onOpenDrawer = openDrawer,
                onRefresh = vm::refreshGitHub,
                onConnectOAuth = vm::connectGitHubOAuth,
                onDisconnect = vm::disconnectGitHub,
                onInstallApp = vm::installGitHubApp,
                onSyncInstallations = vm::syncGitHubInstallations,
            )

            OrionDestination.PROVIDERS -> ProvidersScreen(
                state = state,
                onOpenDrawer = openDrawer,
                onRefresh = vm::refreshProviders,
                onConfigure = vm::configureProvider,
                onTest = vm::testProvider,
                onDiscover = vm::discoverModels,
                onRemove = vm::removeProvider,
            )

            OrionDestination.SECURITY -> SecurityScreen(
                state = state,
                onOpenDrawer = openDrawer,
                onRefresh = vm::refreshSecurity,
                onTriggerScan = vm::triggerScan,
            )

            OrionDestination.APPROVALS -> ApprovalsScreen(
                state = state,
                onOpenDrawer = openDrawer,
                onRefresh = vm::refreshApprovals,
                onDecide = vm::decideApproval,
            )

            OrionDestination.NOTIFICATIONS -> NotificationsScreen(
                state = state,
                onOpenDrawer = openDrawer,
                onRefresh = vm::refreshNotifications,
                onMarkRead = vm::markNotificationRead,
                onMarkAllRead = vm::markAllNotificationsRead,
            )

            OrionDestination.MEMORY -> MemoryScreen(
                state = state,
                onOpenDrawer = openDrawer,
                onRefresh = vm::refreshMemory,
                onScopeChange = vm::setMemoryScope,
                onQueryChange = vm::setMemoryQuery,
            )

            OrionDestination.AUTOMATIONS -> AutomationsScreen(
                state = state,
                onOpenDrawer = openDrawer,
                onRefresh = vm::refreshRepos,
                onUpdate = vm::updateRepoAutomation,
            )

            OrionDestination.SETTINGS -> SettingsScreen(
                state = state,
                vm = vm,
                onOpenDrawer = openDrawer,
                onNavigate = vm::navigate,
                onRefreshSettings = vm::refreshSettings,
                onSaveBaseUrl = vm::saveBaseUrl,
                onSaveSupabaseConfig = vm::saveSupabaseConfig,
                onClearSupabaseConfig = vm::clearSupabaseConfig,
                onOpenLogin = vm::openLoginScreen,
                onSignInWithToken = vm::signInWithToken,
                onDevSignIn = vm::devSignIn,
                onSignOut = vm::signOut,
                onToggleDailyAlerts = vm::setDailyAlertsEnabled,
                onMarkAllRead = vm::markAllNotificationsRead,
                onCheckHealth = vm::checkHealth,
            )
        }
    }
}
