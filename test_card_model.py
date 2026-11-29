"""Executable documentation for card_model.py.

These tests spell out the supported lifecycle of a card:

    V1 JSON/PNG (legacy input) --load--> V2 card --edit--> V2 JSON/PNG

V2 is the only internal/saved format. V3 input is validated and passed through
unchanged. The lore-book helpers operate on a V2 card's inner ``data`` dict.
"""

import base64
import copy
import json
import os
import tempfile
import unittest

from PIL import Image, PngImagePlugin

from card_model import (
    TavernCardValidator,
    create_empty_v2_card,
    read_card_from_json,
    write_card_to_json,
    read_card_from_png,
    write_card_to_png,
    ensure_character_book,
    process_avatar_image,
)

V1_REQUIRED_FIELDS = (
    "name", "description", "personality", "scenario", "first_mes", "mes_example"
)
V2_REQUIRED_FIELDS = frozenset(create_empty_v2_card()["data"])


def make_v1_card(**overrides):
    """A minimal legacy V1 card, with quotes in the text to prove they are safe."""
    card = {
        "name": 'The "Quoted" Character',
        "description": 'She said "hello" and then left.',
        "personality": 'Witty, "if" slightly mysterious',
        "scenario": 'A room with a "No Entry" sign.',
        "first_mes": '"Greetings!" she said.',
        "mes_example": '<START>\n{{user}}: "hi"\n{{char}}: "hello"',
    }
    card.update(overrides)
    return card


def make_lore_entry(content="Lore content"):
    return {
        "keys": ["keyword"],
        "content": content,
        "extensions": {},
        "enabled": True,
        "constant": False,
        "insertion_order": 100,
        "selective": False,
        "secondary_keys": [],
    }


def write_png_with_text(path, keyword, text):
    """Create a PNG carrying one base64 text chunk (as legacy cards do)."""
    image = Image.new("RGB", (10, 10), color="white")
    info = PngImagePlugin.PngInfo()
    info.add_text(keyword, text)
    image.save(path, "PNG", pnginfo=info)


class TestVersionValidation(unittest.TestCase):
    """Validation identifies input formats but never rewrites the input."""

    def test_validator_reports_v1(self):
        self.assertEqual(TavernCardValidator(make_v1_card()).validate(), 1)

    def test_validator_reports_v2(self):
        self.assertEqual(TavernCardValidator(create_empty_v2_card()).validate(), 2)

    def test_validator_reports_v3(self):
        v3 = {"spec": "chara_card_v3", "spec_version": "3.0", "data": {"name": "V3"}}
        self.assertEqual(TavernCardValidator(v3).validate(), 3)

    def test_validator_rejects_missing_v1_field(self):
        card = make_v1_card()
        del card["personality"]
        validator = TavernCardValidator(card)
        self.assertIs(validator.validate(), False)
        self.assertEqual(validator.last_validation_error, "personality")

    def test_validator_rejects_unknown_spec(self):
        card = create_empty_v2_card()
        card["spec"] = "wrong_spec"
        validator = TavernCardValidator(card)
        self.assertIs(validator.validate(), False)
        self.assertEqual(validator.last_validation_error, "spec")

    def test_validator_rejects_wrong_v2_spec_version(self):
        card = create_empty_v2_card()
        card["spec_version"] = "1.0"
        validator = TavernCardValidator(card)
        self.assertIs(validator.validate(), False)
        self.assertEqual(validator.last_validation_error, "spec_version")

    def test_validator_rejects_missing_v2_data_field(self):
        card = create_empty_v2_card()
        del card["data"]["creator"]
        validator = TavernCardValidator(card)
        self.assertIs(validator.validate(), False)
        self.assertEqual(validator.last_validation_error, "data.creator")

    def test_validator_rejects_wrong_v2_container_types(self):
        card = create_empty_v2_card()
        card["data"]["tags"] = "not_a_list"
        validator = TavernCardValidator(card)
        self.assertIs(validator.validate(), False)
        self.assertEqual(validator.last_validation_error, "data.tags")

    def test_validator_accepts_v2_character_book(self):
        card = create_empty_v2_card()
        card["data"]["character_book"] = {"extensions": {}, "entries": [make_lore_entry()]}
        self.assertEqual(TavernCardValidator(card).validate(), 2)


class TestLoadingNormalizesToV2(unittest.TestCase):
    """Every card returned by a loader is V2 (except V3 pass-through)."""

    def test_v1_json_load_is_upgraded(self):
        v1 = make_v1_card()
        original = copy.deepcopy(v1)

        card = read_card_from_json(json.dumps(v1))

        self.assertEqual(card["spec"], "chara_card_v2")
        self.assertEqual(card["spec_version"], "2.0")
        self.assertEqual(TavernCardValidator(card).validate(), 2)
        self.assertTrue(V2_REQUIRED_FIELDS.issubset(card["data"]))
        for field in V1_REQUIRED_FIELDS:
            self.assertEqual(card["data"][field], v1[field])
        self.assertEqual(v1, original)  # the caller's dict is never mutated

    def test_v1_extra_fields_are_preserved_in_data(self):
        v1 = make_v1_card(
            creator="A. Creator",
            tags=["fantasy"],
            creator_notes="Created from a legacy card.",
            character_book={"extensions": {}, "entries": [make_lore_entry()]},
            custom_legacy_field="kept",
        )

        data = read_card_from_json(json.dumps(v1))["data"]

        for field in v1:
            self.assertEqual(data[field], v1[field])

    def test_v1_bad_container_fields_get_v2_defaults(self):
        v1 = make_v1_card(tags="not a list", alternate_greetings="oops", extensions=[1])

        data = read_card_from_json(json.dumps(v1))["data"]

        self.assertEqual(data["tags"], [])
        self.assertEqual(data["alternate_greetings"], [])
        self.assertEqual(data["extensions"], {})
        self.assertEqual(TavernCardValidator({"spec": "chara_card_v2",
                                              "spec_version": "2.0",
                                              "data": data}).validate(), 2)

    def test_v1_png_load_is_upgraded(self):
        encoded = base64.b64encode(json.dumps(make_v1_card()).encode("utf-8")).decode("ascii")

        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "v1.png")
            write_png_with_text(path, "chara", encoded)
            card = read_card_from_png(path)

        self.assertEqual(card["spec"], "chara_card_v2")
        self.assertEqual(card["data"]["name"], 'The "Quoted" Character')

    def test_v2_and_v3_loads_are_not_rewritten(self):
        v2 = create_empty_v2_card()
        v2["data"]["name"] = "V2 Character"
        self.assertEqual(read_card_from_json(write_card_to_json(v2)), v2)

        v3 = {"spec": "chara_card_v3", "spec_version": "3.0", "data": {"name": "V3"}}
        self.assertEqual(read_card_from_json(json.dumps(v3)), v3)

    def test_quotes_survive_upgrade_and_resave(self):
        v1 = make_v1_card(description='Say "hello", never "goodbye".')

        card = read_card_from_json(json.dumps(v1))
        reloaded = read_card_from_json(write_card_to_json(card))

        self.assertEqual(reloaded, card)
        self.assertEqual(reloaded["data"]["description"], v1["description"])

    def test_invalid_json_card_is_rejected(self):
        with self.assertRaises(ValueError):
            read_card_from_json(json.dumps({"spec": "chara_card_v2"}))


class TestCharacterBookEditing(unittest.TestCase):
    """Lore-book edits work on the V2 data dict and never create a cycle."""

    def test_ensure_character_book_creates_default_book(self):
        data = create_empty_v2_card()["data"]

        book = ensure_character_book(data)

        self.assertIs(book, data["character_book"])
        self.assertEqual(book["entries"], [])
        self.assertEqual(book["extensions"], {})
        self.assertNotIn("data", data)  # regression: no self-reference

    def test_ensure_character_book_reuses_existing_book(self):
        data = create_empty_v2_card()["data"]
        book = {"extensions": {}, "entries": [make_lore_entry()]}
        data["character_book"] = book

        self.assertIs(ensure_character_book(data), book)

    def test_ensure_character_book_replaces_malformed_book(self):
        data = create_empty_v2_card()["data"]
        data["character_book"] = "not a dict"

        book = ensure_character_book(data)

        self.assertIsInstance(book, dict)
        self.assertEqual(book["entries"], [])

    def test_v1_book_edit_then_save_roundtrips(self):
        card = read_card_from_json(json.dumps(make_v1_card()))
        data = card["data"]
        ensure_character_book(data)["entries"].append(make_lore_entry("Legacy lore"))

        self.assertNotIn("data", data)  # regression: no self-reference
        reloaded = read_card_from_json(write_card_to_json(card))

        self.assertEqual(reloaded["data"]["character_book"]["entries"][0]["content"],
                         "Legacy lore")
        self.assertEqual(reloaded["data"]["name"], 'The "Quoted" Character')

    def test_v2_book_edit_then_save_roundtrips(self):
        card = create_empty_v2_card()
        ensure_character_book(card["data"])["entries"].append(make_lore_entry("V2 lore"))

        self.assertNotIn("data", card["data"])  # regression: no self-reference
        reloaded = read_card_from_json(write_card_to_json(card))

        self.assertEqual(reloaded["data"]["character_book"]["entries"][0]["content"],
                         "V2 lore")

    def test_book_edit_survives_png_export(self):
        card = create_empty_v2_card()
        ensure_character_book(card["data"])["entries"].append(make_lore_entry("PNG lore"))

        with tempfile.TemporaryDirectory() as tmpdir:
            base = os.path.join(tmpdir, "base.png")
            output = os.path.join(tmpdir, "card.png")
            Image.new("RGB", (10, 10), color="white").save(base, "PNG")
            write_card_to_png(base, output, card)
            reloaded = read_card_from_png(output)

        self.assertEqual(reloaded["data"]["character_book"]["entries"][0]["content"],
                         "PNG lore")


class TestFileIO(unittest.TestCase):
    """JSON and PNG serialization stay valid V2 cards."""

    def test_json_roundtrip(self):
        card = create_empty_v2_card()
        card["data"]["name"] = "V2 Character"
        self.assertEqual(read_card_from_json(write_card_to_json(card)), card)

    def test_png_metadata_roundtrip(self):
        card = create_empty_v2_card()
        card["data"]["name"] = "PNG Character"

        with tempfile.TemporaryDirectory() as tmpdir:
            base = os.path.join(tmpdir, "base.png")
            output = os.path.join(tmpdir, "card.png")
            Image.new("RGB", (100, 100), color="white").save(base, "PNG")

            write_card_to_png(base, output, card)

            self.assertTrue(os.path.exists(output))
            self.assertEqual(read_card_from_png(output), card)

    def test_png_without_metadata_is_rejected(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = os.path.join(tmpdir, "blank.png")
            Image.new("RGB", (100, 100), color="white").save(path, "PNG")
            with self.assertRaises(ValueError):
                read_card_from_png(path)

    def test_png_export_rejects_invalid_card(self):
        card = create_empty_v2_card()
        del card["data"]["creator"]

        with tempfile.TemporaryDirectory() as tmpdir:
            base = os.path.join(tmpdir, "base.png")
            output = os.path.join(tmpdir, "card.png")
            Image.new("RGB", (10, 10), color="white").save(base, "PNG")
            with self.assertRaises(ValueError):
                write_card_to_png(base, output, card)

    def test_avatar_resize_modes(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            source = os.path.join(tmpdir, "source.jpg")
            Image.new("RGB", (300, 200), color="blue").save(source, "JPEG")

            for mode, size in (("crop", (100, 100)),
                               ("pad", (200, 200)),
                               ("stretch", (150, 250))):
                output = os.path.join(tmpdir, f"{mode}.png")
                process_avatar_image(source, output, target_size=size, resize_mode=mode)
                with Image.open(output) as image:
                    self.assertEqual(image.size, size)


if __name__ == "__main__":
    unittest.main()
