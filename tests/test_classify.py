"""Tests for read/write intent classification."""

from __future__ import annotations

import gir.classify as classify_mod


class TestInferMcpActionType:
    def test_non_mcp_returns_none(self) -> None:
        assert classify_mod.infer_mcp_action_type("Bash") is None
        assert classify_mod.infer_mcp_action_type("Read") is None
        assert classify_mod.infer_mcp_action_type("^git\\s+push\\b") is None

    def test_read_verb_is_service_read(self) -> None:
        assert classify_mod.infer_mcp_action_type("mcp__plugin_github_github__list_issues") == "service_read"
        assert classify_mod.infer_mcp_action_type("mcp__pagerduty-mcp__get_incident") == "service_read"

    def test_camelcase_read_verb(self) -> None:
        # toolManager_getTools -> "get" hint buried in camelCase
        assert classify_mod.infer_mcp_action_type("mcp__nexus-general__toolManager_getTools") == "service_read"

    def test_write_verb_is_service_write(self) -> None:
        assert classify_mod.infer_mcp_action_type("mcp__plugin_github_github__create_issue") == "service_write"
        assert classify_mod.infer_mcp_action_type("mcp__plugin_slack_slack__slack_send_message") == "service_write"

    def test_write_wins_over_read(self) -> None:
        # A method with both a read and a write verb defaults to write (safer).
        assert classify_mod.infer_mcp_action_type("mcp__x__get_and_update_thing") == "service_write"

    def test_unknown_verb_defaults_to_write(self) -> None:
        # No recognizable verb -> never auto-classify as read-only.
        assert classify_mod.infer_mcp_action_type("mcp__x__frobnicate") == "service_write"

    def test_too_few_segments_defaults_to_write(self) -> None:
        assert classify_mod.infer_mcp_action_type("mcp__server") == "service_write"

    def test_expanded_write_verbs(self) -> None:
        for method in ["search_and_replace", "find_and_rename", "list_and_purge",
                       "download_file", "upload_blob", "export_data", "trigger_build"]:
            assert classify_mod.infer_mcp_action_type(f"mcp__x__{method}") == "service_write", method

    def test_mark_as_read_is_write(self) -> None:
        # "read" is a read hint, but markAsRead / mark_all_read mutate.
        for method in ["markAsRead", "mark_all_read", "markRead"]:
            assert classify_mod.infer_mcp_action_type(f"mcp__x__{method}") == "service_write", method

    def test_read_verb_with_side_effect_noun_is_write(self) -> None:
        # Real offenders: read verb ("get") but writes bytes to a local path.
        for tool in [
            "mcp__google-workspace-work__slides_getImages",
            "mcp__google-workspace-work__slides_getSlideThumbnail",
            "mcp__google-workspace-work__gmail_downloadAttachment",
            "mcp__google-workspace-work__drive_downloadFile",
        ]:
            assert classify_mod.infer_mcp_action_type(tool) == "service_write", tool

    def test_side_effect_noun_with_query_qualifier_stays_read(self) -> None:
        # A media noun in a query/metadata call is incidental -- these return
        # URLs/records, not local downloads, so they remain promotable reads.
        for tool in [
            "mcp__brave-search__brave_image_search",
            "mcp__x__get_image_metadata",
            "mcp__x__search_photos",
            "mcp__x__list_attachments",
            "mcp__x__get_backup_status",
        ]:
            assert classify_mod.infer_mcp_action_type(tool) == "service_read", tool

    def test_plain_reads_still_read(self) -> None:
        # Tightening must not misclassify genuine reads.
        for tool in [
            "mcp__plugin_github_github__get_file_contents",
            "mcp__plugin_github_github__list_issues",
            "mcp__google-workspace-work__gmail_get",
            "mcp__pagerduty-mcp__get_incident",
        ]:
            assert classify_mod.infer_mcp_action_type(tool) == "service_read", tool


class TestIsReadonlyMcp:
    def test_readonly_true_for_read_tool(self) -> None:
        assert classify_mod.is_readonly_mcp("mcp__plugin_github_github__list_issues") is True

    def test_readonly_false_for_write_tool(self) -> None:
        assert classify_mod.is_readonly_mcp("mcp__plugin_github_github__create_issue") is False

    def test_readonly_false_for_non_mcp(self) -> None:
        assert classify_mod.is_readonly_mcp("Bash") is False
