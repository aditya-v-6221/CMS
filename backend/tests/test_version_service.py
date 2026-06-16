"""Unit tests for app.services.version_service"""
import pytest
from fastapi import HTTPException

from app.services import version_service
from app.models.contract import Contract
from app.models.version import ContractVersion, ContractChange
from app.models.user import User
from app.core.security import hash_password


@pytest.fixture
def user(db):
    u = User(email="v@x.com", hashed_password=hash_password("pw"), role="editor", is_active=True)
    db.add(u)
    db.commit()
    db.refresh(u)
    return u


@pytest.fixture
def contract(db, user):
    c = Contract(
        original_filename="v.pdf",
        file_path="/tmp/v.pdf",
        file_type="pdf",
        file_size_bytes=100,
        title="Versioned Contract",
        lifecycle_status="draft",
        owner_id=user.id,
    )
    db.add(c)
    db.commit()
    db.refresh(c)
    return c


class TestTextToHtml:
    def test_plain_paragraph(self):
        html = version_service.text_to_html("Simple paragraph text")
        assert "<p" in html
        assert "Simple paragraph text" in html

    def test_key_value_paragraph(self):
        html = version_service.text_to_html("Party Name: Acme Corp")
        assert "data-field-path" in html
        assert "party_name" in html or "Party Name" in html

    def test_empty_string_returns_empty(self):
        result = version_service.text_to_html("")
        assert result == ""

    def test_multiple_paragraphs(self):
        text = "First paragraph\n\nSecond paragraph"
        html = version_service.text_to_html(text)
        assert html.count("<p") == 2

    def test_special_chars_escaped(self):
        html = version_service.text_to_html("A & B < C > D")
        assert "&amp;" in html or "A &amp; B" in html
        assert "&lt;" in html

    def test_duplicate_labels_get_unique_paths(self):
        text = "Name: Alice\n\nName: Bob"
        html = version_service.text_to_html(text)
        assert "name_2" in html


class TestHtmlToBlocks:
    def test_parses_field_path(self):
        html = '<p data-field-path="my_field">some text</p>'
        blocks = version_service._html_to_blocks(html)
        assert len(blocks) == 1
        assert blocks[0]["field_path"] == "my_field"
        assert blocks[0]["text"] == "some text"

    def test_multiple_blocks(self):
        html = (
            '<p data-field-path="a">text a</p>\n'
            '<p data-field-path="b">text b</p>'
        )
        blocks = version_service._html_to_blocks(html)
        assert len(blocks) == 2

    def test_empty_html_returns_empty_list(self):
        blocks = version_service._html_to_blocks("")
        assert blocks == []

    def test_no_data_field_path_uses_default(self):
        html = "<p>no path</p>"
        blocks = version_service._html_to_blocks(html)
        assert len(blocks) == 1
        assert blocks[0]["field_path"] == "block"


class TestBlocksToHtml:
    def test_round_trip(self):
        original_blocks = [
            {"field_path": "clause_1", "text": "Hello World"},
            {"field_path": "clause_2", "text": "Goodbye World"},
        ]
        html = version_service._blocks_to_html(original_blocks)
        recovered = version_service._html_to_blocks(html)
        assert len(recovered) == 2
        assert recovered[0]["text"] == "Hello World"
        assert recovered[1]["text"] == "Goodbye World"


class TestSlugify:
    def test_spaces_become_underscores(self):
        assert version_service._slugify("Hello World") == "hello_world"

    def test_special_chars_removed(self):
        assert version_service._slugify("a@b#c") == "a_b_c"

    def test_empty_string_returns_block(self):
        assert version_service._slugify("") == "block"

    def test_leading_trailing_stripped(self):
        assert version_service._slugify(" hello ") == "hello"


class TestParagraphsFromText:
    def test_splits_on_double_newline(self):
        text = "Para one\n\nPara two"
        result = version_service._paragraphs_from_text(text)
        assert len(result) == 2

    def test_strips_each_paragraph(self):
        text = "  Para one  \n\n  Para two  "
        result = version_service._paragraphs_from_text(text)
        assert result[0] == "Para one"

    def test_single_line_no_double_newline(self):
        text = "Single line"
        result = version_service._paragraphs_from_text(text)
        assert result == ["Single line"]

    def test_empty_string(self):
        result = version_service._paragraphs_from_text("")
        assert result == []

    def test_crlf_normalised(self):
        text = "Line one\r\n\r\nLine two"
        result = version_service._paragraphs_from_text(text)
        assert len(result) == 2


class TestIsHeading:
    def test_all_caps_short_is_heading(self):
        assert version_service._is_heading("DEFINITIONS") is True

    def test_numbered_section_is_heading(self):
        assert version_service._is_heading("1. Introduction") is True

    def test_ends_with_colon_is_heading(self):
        assert version_service._is_heading("Payment Terms:") is True

    def test_regular_sentence_is_not_heading(self):
        assert version_service._is_heading("This is a regular sentence.") is False

    def test_empty_string_is_not_heading(self):
        assert version_service._is_heading("") is False

    def test_long_all_caps_is_not_heading(self):
        long_text = "A" * 121
        assert version_service._is_heading(long_text) is False


class TestEnsureInitialVersion:
    def test_creates_v1_when_none_exists(self, db, user, contract):
        v1 = version_service.ensure_initial_version(db, contract, user.id, text_override="Hello World")
        assert v1.version_number == 1
        assert v1.status == "draft"

    def test_returns_existing_version_if_present(self, db, user, contract):
        v1 = version_service.ensure_initial_version(db, contract, user.id, text_override="Hello")
        db.commit()
        v1_again = version_service.ensure_initial_version(db, contract, user.id, text_override="Hello")
        assert v1.id == v1_again.id

    def test_version_content_contains_text(self, db, user, contract):
        v1 = version_service.ensure_initial_version(db, contract, user.id, text_override="Contract Text Here")
        assert "Contract Text Here" in v1.content

    def test_sets_current_version_id_on_contract(self, db, user, contract):
        v1 = version_service.ensure_initial_version(db, contract, user.id, text_override="Text")
        db.refresh(contract)
        assert contract.current_version_id == v1.id


class TestProposeChange:
    @pytest.fixture
    def versioned_contract(self, db, user, contract):
        version_service.ensure_initial_version(db, contract, user.id, text_override="Party Name: Acme\n\nScope: Work")
        db.commit()
        db.refresh(contract)
        return contract

    def test_empty_field_path_raises_422(self, db, user, versioned_contract):
        with pytest.raises(HTTPException) as exc:
            version_service.propose_change(
                db, versioned_contract,
                field_path="",
                original_text="original",
                proposed_text="new",
                user_id=user.id,
            )
        assert exc.value.status_code == 422

    def test_same_text_raises_422(self, db, user, versioned_contract):
        with pytest.raises(HTTPException) as exc:
            version_service.propose_change(
                db, versioned_contract,
                field_path="some_field",
                original_text="same",
                proposed_text="same",
                user_id=user.id,
            )
        assert exc.value.status_code == 422

    def test_valid_change_created(self, db, user, versioned_contract):
        change = version_service.propose_change(
            db, versioned_contract,
            field_path="party_name",
            original_text="Acme Corp",
            proposed_text="Beta Corp",
            user_id=user.id,
        )
        assert change.id is not None
        assert change.status == "pending"
        assert change.field_path == "party_name"


class TestUpdateChangeStatus:
    @pytest.fixture
    def change(self, db, user, contract):
        version_service.ensure_initial_version(db, contract, user.id, text_override="Clause: text")
        db.commit()
        chg = version_service.propose_change(
            db, contract,
            field_path="clause",
            original_text="text",
            proposed_text="new text",
            user_id=user.id,
        )
        return chg

    def test_accepts_valid_status(self, db, contract, change):
        updated = version_service.update_change_status(db, contract.id, change.id, "accepted")
        assert updated.status == "accepted"

    def test_rejects_invalid_status(self, db, contract, change):
        with pytest.raises(HTTPException) as exc:
            version_service.update_change_status(db, contract.id, change.id, "invalid_status")
        assert exc.value.status_code == 422

    def test_raises_404_for_nonexistent_change(self, db, contract):
        with pytest.raises(HTTPException) as exc:
            version_service.update_change_status(db, contract.id, 99999, "accepted")
        assert exc.value.status_code == 404


class TestComputeLineChanges:
    def test_identical_strings_return_empty(self):
        result = version_service._compute_line_changes("line1\nline2", "line1\nline2")
        assert result == []

    def test_single_replacement(self):
        result = version_service._compute_line_changes("old text", "new text")
        assert ("old text", "new text") in result

    def test_insertion_has_empty_old_line(self):
        result = version_service._compute_line_changes("line1", "line1\nnew line")
        assert any(old == "" for old, new in result)

    def test_deletion_has_empty_new_line(self):
        result = version_service._compute_line_changes("line1\ndelete me", "line1")
        assert any(new == "" for old, new in result)
