package com.orion.android.data.model

import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.put

/** Canonical defaults mirrored from services/api/src/orion_api/routes/settings.py and apps/web/src/types/settings.ts. */
object SettingsDefaults {

    fun general(): JsonObject = buildJsonObject {
        put("default_mode", "chat")
        put("default_workspace_id", JsonNull)
        put("default_repo_id", JsonNull)
        put("language", "en")
        put("timestamp_format", "relative")
        put("auto_save_editor", true)
        put("restore_last_session", true)
        put("confirm_destructive", true)
        put("default_execution_location", "hosted")
    }

    fun appearance(): JsonObject = buildJsonObject {
        put("color_mode", "dark")
        put("preset", "orion-dark")
        put("accent_color", "#10A37F")
        put("background_color", "#0F0F11")
        put("foreground_color", "#EDEDED")
        put("font_family", "inter")
        put("font_size", "md")
        put("density", "comfortable")
        put("reduced_motion", false)
        put("custom_overrides", JsonObject(emptyMap()))
    }

    fun personalization(): JsonObject = buildJsonObject {
        put("custom_instructions", "")
        put("coding_languages", jsonStringList(listOf("Python", "TypeScript")))
        put("framework_conventions", "")
        put("coding_style", "clean_modular")
        put("test_before_change", true)
        put("response_verbosity", "balanced")
        put("reasoning_effort", "medium")
        put("default_model", "")
        put("model_fallback_order", jsonStringList(listOf("openrouter", "cloudflare", "gemini", "groq")))
    }

    fun dataRetention(): JsonObject = buildJsonObject {
        put("retention_days", 90)
        put("archive_inactive_days", 30)
        put("include_reasoning_in_exports", true)
    }

    fun userPreferences(): JsonObject = buildJsonObject {
        put("general", general())
        put("appearance", appearance())
        put("personalization", personalization())
        put("data_retention", dataRetention())
    }

    fun workspaceAgent(): JsonObject = buildJsonObject {
        put("default_autonomy_level", "approval_controlled")
        put("allow_read_only_analysis", true)
        put("allow_file_modification", true)
        put("allow_terminal_execution", true)
        put("max_concurrent_tasks", 2)
        put("max_runtime_minutes", 45)
        put("ai_cost_budget_usd", 10.0)
        put("retry_limits", 3)
        put(
            "allowed_workflows",
            jsonStringList(listOf("ISSUE_TO_PR", "CI_REPAIR", "PR_REVIEW", "SECURITY_REMEDIATION")),
        )
        put("require_github_approval", true)
        put("allow_chat_security_fixes", true)
        put("allow_chat_draft_prs", true)
        put("allow_workflow_and_lockfile_fixes", false)
        put("auto_investigate_ci", false)
        put("auto_generate_patches", false)
    }

    fun workspacePersonalization(): JsonObject = buildJsonObject {
        put("shared_instructions", "")
        put("shared_provider_order", jsonStringList(listOf("openrouter", "cloudflare", "gemini", "groq")))
    }

    fun workspaceSandbox(): JsonObject = buildJsonObject {
        put("default_runtime", "docker")
        put("max_cpu_cores", 2)
        put("max_memory_mb", 1024)
        put("task_timeout_seconds", 300)
        put("network_restricted", true)
        put("auto_cleanup_sandboxes", true)
        put("auto_cleanup_snapshots", true)
        put("workspace_base_path", "")
    }

    fun workspacePreferences(): JsonObject = buildJsonObject {
        put("agent", workspaceAgent())
        put("personalization", workspacePersonalization())
        put("sandbox", workspaceSandbox())
    }

    fun notificationEvents(): List<String> = listOf(
        "agent_task_completed",
        "agent_failed",
        "human_approval_required",
        "ci_pipeline_failure",
        "critical_vulnerability",
        "security_scan_completed",
        "repo_connection_lost",
        "monitoring_failure",
        "draft_pr_created",
    )

    fun notificationPreferences(): JsonObject = buildJsonObject {
        put(
            "channels",
            buildJsonObject {
                put("in_app", true)
                put("desktop_native", true)
                put("email", false)
            },
        )
        put(
            "events",
            buildJsonObject {
                notificationEvents().forEach { put(it, true) }
            },
        )
        put("min_severity", "info")
        put("frequency", "realtime")
        put(
            "quiet_hours",
            buildJsonObject {
                put("enabled", false)
                put("start", "22:00")
                put("end", "07:00")
            },
        )
        put("repo_overrides", JsonObject(emptyMap()))
        put("email_configured", false)
    }

    fun shortcuts(): JsonObject = buildJsonObject {
        put("new_task", "Alt+N")
        put("open_settings", "Mod+,")
        put("search_repositories", "Alt+R")
        put("switch_chat_work", "Alt+M")
        put("open_command_palette", "Mod+K")
        put("open_repo_explorer", "Alt+E")
        put("navigate_sessions_prev", "Alt+ArrowUp")
        put("navigate_sessions_next", "Alt+ArrowDown")
        put("focus_prompt_editor", "Alt+/")
        put("toggle_sidebar", "Mod+B")
        put("open_approval_queue", "Alt+A")
    }

    fun shortcutMeta(): List<ShortcutMeta> = listOf(
        ShortcutMeta("new_task", "New Task / Chat", "Start a new conversation"),
        ShortcutMeta("open_settings", "Open Settings", "Jump to settings"),
        ShortcutMeta("search_repositories", "Search Repositories", "Focus repository search"),
        ShortcutMeta("switch_chat_work", "Switch Chat / Work", "Toggle chat and work modes"),
        ShortcutMeta("open_command_palette", "Command Palette", "Open the global command palette"),
        ShortcutMeta("open_repo_explorer", "Repository Explorer", "Open the repo file explorer"),
        ShortcutMeta("navigate_sessions_prev", "Previous Session", "Navigate to the previous session"),
        ShortcutMeta("navigate_sessions_next", "Next Session", "Navigate to the next session"),
        ShortcutMeta("focus_prompt_editor", "Focus Prompt Editor", "Focus the chat composer"),
        ShortcutMeta("toggle_sidebar", "Toggle Sidebar", "Collapse or expand the sidebar"),
        ShortcutMeta("open_approval_queue", "Approval Queue", "Open pending approvals"),
    )

    fun notificationEventLabels(): Map<String, String> = linkedMapOf(
        "agent_task_completed" to "Agent task completed",
        "agent_failed" to "Agent task failed",
        "human_approval_required" to "Human approval required",
        "ci_pipeline_failure" to "CI pipeline failure",
        "critical_vulnerability" to "Critical vulnerability",
        "security_scan_completed" to "Security scan completed",
        "repo_connection_lost" to "Repository connection lost",
        "monitoring_failure" to "Monitoring failure",
        "draft_pr_created" to "Draft PR created",
    )

    val languages: List<Pair<String, String>> = listOf(
        "en" to "English",
        "es" to "Español",
        "fr" to "Français",
        "de" to "Deutsch",
        "hi" to "हिन्दी",
        "ja" to "日本語",
        "pt" to "Português",
        "zh" to "中文",
    )

    val timestampFormats: List<Pair<String, String>> = listOf(
        "relative" to "Relative (2m ago)",
        "absolute_24h" to "Absolute 24-hour",
        "absolute_12h" to "Absolute 12-hour",
    )

    val autonomyLevels: List<Pair<String, String>> = listOf(
        "read_only" to "Read Only",
        "suggest_changes" to "Suggest Changes",
        "sandbox_execution" to "Sandbox Execution",
        "approval_controlled" to "Approval Controlled",
    )

    val codingStyles: List<Pair<String, String>> = listOf(
        "clean_modular" to "Clean & modular",
        "concise" to "Concise",
        "thorough_documented" to "Thorough & documented",
    )

    val verbosityOptions: List<Pair<String, String>> = listOf(
        "concise" to "Concise",
        "balanced" to "Balanced",
        "detailed" to "Detailed",
    )

    val reasoningOptions: List<Pair<String, String>> = listOf(
        "low" to "Low",
        "medium" to "Medium",
        "high" to "High",
    )

    val scanFrequencies: List<Pair<String, String>> = listOf(
        "push" to "On push",
        "hourly" to "Hourly",
        "daily" to "Daily",
        "weekly" to "Weekly",
    )

    val scannerOptions: List<Pair<String, String>> = listOf(
        "sast" to "SAST (code)",
        "sca" to "SCA (dependencies)",
        "secrets" to "Secrets",
        "workflows" to "Workflows",
    )

    val workflowOptions: List<Pair<String, String>> = listOf(
        "ISSUE_TO_PR" to "Issue to PR",
        "CI_REPAIR" to "CI repair",
        "PR_REVIEW" to "PR review",
        "SECURITY_REMEDIATION" to "Security remediation",
    )

    val approvalPolicies: List<Pair<String, String>> = listOf(
        "auto_verified_only" to "Auto: verified only",
        "auto_all_sanitized" to "Auto: all sanitized",
        "manual_approval" to "Manual approval",
    )

    val memoryScopes: List<Pair<String, String>> = listOf(
        "user" to "Personal",
        "workspace" to "Workspace",
        "repository" to "Repository",
    )
}

data class ShortcutMeta(val id: String, val label: String, val description: String)
