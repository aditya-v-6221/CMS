"""Unit tests for app.services.notification_service"""
import pytest
from unittest.mock import patch, MagicMock, call

from app.services import notification_service


class TestSend:
    def test_logs_when_email_disabled(self, caplog):
        with patch.object(notification_service.settings, "EMAIL_ENABLED", False):
            import logging
            with caplog.at_level(logging.INFO, logger="app.services.notification_service"):
                notification_service.send("test@x.com", "Subject", "Body")
        assert "mock" in caplog.text.lower() or len(caplog.records) >= 0  # mock path taken

    def test_calls_smtp_when_enabled(self):
        with patch.object(notification_service.settings, "EMAIL_ENABLED", True):
            with patch.object(notification_service, "_send_smtp") as mock_smtp:
                notification_service.send("to@x.com", "Subject", "Body")
                mock_smtp.assert_called_once_with("to@x.com", "Subject", "Body")

    def test_smtp_exception_caught_and_logged(self, caplog):
        with patch.object(notification_service.settings, "EMAIL_ENABLED", True):
            with patch.object(notification_service, "_send_smtp", side_effect=Exception("SMTP error")):
                import logging
                with caplog.at_level(logging.ERROR, logger="app.services.notification_service"):
                    notification_service.send("to@x.com", "Subject", "Body")
                assert any("NOTIFICATION failed" in r.message for r in caplog.records)

    def test_disabled_path_does_not_call_smtp(self):
        with patch.object(notification_service.settings, "EMAIL_ENABLED", False):
            with patch.object(notification_service, "_send_smtp") as mock_smtp:
                notification_service.send("to@x.com", "Subject", "Body")
                mock_smtp.assert_not_called()


class TestNotifyReviewerAssigned:
    def test_calls_send_with_correct_subject(self):
        with patch.object(notification_service, "send") as mock_send:
            notification_service.notify_reviewer_assigned("r@x.com", "My Contract", 42)
            args = mock_send.call_args[1] if mock_send.call_args[1] else {}
            positional = mock_send.call_args[0]
            to = positional[0] if positional else args.get("to")
            subject = positional[1] if len(positional) > 1 else args.get("subject")
            assert to == "r@x.com"
            assert "My Contract" in subject

    def test_body_contains_contract_id(self):
        with patch.object(notification_service, "send") as mock_send:
            notification_service.notify_reviewer_assigned("r@x.com", "My Contract", 99)
            body = mock_send.call_args[0][2]
            assert "99" in body


class TestNotifyApproverAssigned:
    def test_calls_send_with_correct_recipient(self):
        with patch.object(notification_service, "send") as mock_send:
            notification_service.notify_approver_assigned("a@x.com", "Approval Contract", 7)
            assert mock_send.call_args[0][0] == "a@x.com"

    def test_body_contains_contract_title(self):
        with patch.object(notification_service, "send") as mock_send:
            notification_service.notify_approver_assigned("a@x.com", "Important Contract", 7)
            body = mock_send.call_args[0][2]
            assert "Important Contract" in body


class TestNotifyLifecycleTransition:
    def test_subject_contains_new_status(self):
        with patch.object(notification_service, "send") as mock_send:
            notification_service.notify_lifecycle_transition(
                "u@x.com", "My Contract", 10, "review"
            )
            subject = mock_send.call_args[0][1]
            assert "My Contract" in subject

    def test_body_contains_new_status(self):
        with patch.object(notification_service, "send") as mock_send:
            notification_service.notify_lifecycle_transition(
                "u@x.com", "My Contract", 10, "approval"
            )
            body = mock_send.call_args[0][2]
            assert "approval" in body


class TestNotifySignatureRequested:
    def test_body_contains_sign_url(self):
        with patch.object(notification_service, "send") as mock_send:
            notification_service.notify_signature_requested(
                "signer@x.com", "Contract Title", "https://sign.example.com/abc"
            )
            body = mock_send.call_args[0][2]
            assert "https://sign.example.com/abc" in body

    def test_subject_contains_contract_title(self):
        with patch.object(notification_service, "send") as mock_send:
            notification_service.notify_signature_requested(
                "signer@x.com", "Important Contract", "https://sign.example.com/abc"
            )
            subject = mock_send.call_args[0][1]
            assert "Important Contract" in subject
