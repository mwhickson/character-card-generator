import json
import base64
from typing import Dict, Any, Optional, Union
from PIL import Image
from PIL.PngImagePlugin import PngInfo

class TavernCardValidator:
    """
    Validates character card data structures against V1, V2, and V3 specifications,
    matching the reference implementation from SillyTavern.
    """
    def __init__(self, card: Dict[str, Any]):
        self.card = card
        self._last_validation_error: Optional[str] = None

    @property
    def last_validation_error(self) -> Optional[str]:
        return self._last_validation_error

    def validate(self) -> Union[int, bool]:
        """
        Validate against V1, V2, or V3 spec.
        Returns: 1 for V1, 2 for V2, 3 for V3, or False if validation fails.
        """
        self._last_validation_error = None

        spec = self.card.get('spec')

        # If any spec identifier is present, validate strictly against that spec version
        if spec == 'chara_card_v3':
            if self.validate_v3():
                return 3
            return False

        if spec == 'chara_card_v2':
            if self.validate_v2():
                return 2
            # If it declared chara_card_v2 but failed validation, ensure error isn't overwritten by V1
            return False

        if spec is not None:
            self._last_validation_error = 'spec'
            return False

        # Otherwise, evaluate as V1 (cards without a spec field)
        if self.validate_v1():
            return 1

        return False

    def validate_v1(self) -> bool:
        required_fields = ['name', 'description', 'personality', 'scenario', 'first_mes', 'mes_example']
        for field in required_fields:
            if field not in self.card:
                self._last_validation_error = field
                return False
        return True

    def validate_v2(self) -> bool:
        return (
            self._validate_spec_v2()
            and self._validate_spec_version_v2()
            and self._validate_data_v2()
            and self._validate_character_book_v2()
        )

    def validate_v3(self) -> bool:
        return (
            self._validate_spec_v3()
            and self._validate_spec_version_v3()
            and self._validate_data_v3()
        )

    def _validate_spec_v2(self) -> bool:
        if self.card.get('spec') != 'chara_card_v2':
            self._last_validation_error = 'spec'
            return False
        return True

    def _validate_spec_version_v2(self) -> bool:
        if self.card.get('spec_version') != '2.0':
            self._last_validation_error = 'spec_version'
            return False
        return True

    def _validate_data_v2(self) -> bool:
        data = self.card.get('data')
        if not isinstance(data, dict):
            self._last_validation_error = 'No tavern card data found'
            return False

        required_fields = [
            'name', 'description', 'personality', 'scenario', 'first_mes', 'mes_example',
            'creator_notes', 'system_prompt', 'post_history_instructions',
            'alternate_greetings', 'tags', 'creator', 'character_version', 'extensions'
        ]

        for field in required_fields:
            if field not in data:
                self._last_validation_error = f'data.{field}'
                return False

        if not isinstance(data.get('alternate_greetings'), list):
            self._last_validation_error = 'data.alternate_greetings'
            return False

        if not isinstance(data.get('tags'), list):
            self._last_validation_error = 'data.tags'
            return False

        if not isinstance(data.get('extensions'), dict):
            self._last_validation_error = 'data.extensions'
            return False

        return True

    def _validate_character_book_v2(self) -> bool:
        data = self.card.get('data', {})
        character_book = data.get('character_book')

        if character_book is None:
            return True

        if not isinstance(character_book, dict):
            self._last_validation_error = 'data.character_book'
            return False

        if 'extensions' not in character_book or 'entries' not in character_book:
            self._last_validation_error = 'data.character_book structure'
            return False

        if not isinstance(character_book.get('entries'), list):
            self._last_validation_error = 'data.character_book.entries'
            return False

        if not isinstance(character_book.get('extensions'), dict):
            self._last_validation_error = 'data.character_book.extensions'
            return False

        return True

    def _validate_spec_v3(self) -> bool:
        if self.card.get('spec') != 'chara_card_v3':
            self._last_validation_error = 'spec'
            return False
        return True

    def _validate_spec_version_v3(self) -> bool:
        try:
            version = float(self.card.get('spec_version', 0))
            if 3.0 <= version < 4.0:
                return True
        except (ValueError, TypeError):
            pass
        self._last_validation_error = 'spec_version'
        return False

    def _validate_data_v3(self) -> bool:
        data = self.card.get('data')
        if not isinstance(data, dict):
            self._last_validation_error = 'No tavern card data found'
            return False
        return True


def create_empty_v2_card() -> Dict[str, Any]:
    """Returns a fully structured, empty V2 character card dictionary."""
    return {
        "spec": "chara_card_v2",
        "spec_version": "2.0",
        "data": {
            "name": "",
            "description": "",
            "personality": "",
            "scenario": "",
            "first_mes": "",
            "mes_example": "",
            "creator_notes": "",
            "system_prompt": "",
            "post_history_instructions": "",
            "alternate_greetings": [],
            "tags": [],
            "creator": "",
            "character_version": "1.0",
            "extensions": {}
        }
    }


def upgrade_v1_to_v2(card: Dict[str, Any]) -> Dict[str, Any]:
    """
    Convert a validated V1 card (flat fields, no 'spec') to a V2 card.

    V1 is accepted on input only: every card held by the application uses the
    V2 shape. All legacy fields are carried into 'data' so no content is lost,
    and fields that V2 requires to be lists/dicts receive safe defaults.
    """
    v2_card = create_empty_v2_card()
    data = v2_card["data"]

    for key, value in card.items():
        if key not in ("spec", "spec_version", "data"):
            data[key] = value

    for key in ("alternate_greetings", "tags"):
        if not isinstance(data.get(key), list):
            data[key] = []
    if not isinstance(data.get("extensions"), dict):
        data["extensions"] = {}

    return v2_card


def read_card_from_json(json_str: str) -> Dict[str, Any]:
    """
    Parses and validates a character card from JSON, normalizing V1 input to
    V2. V2 and V3 cards are returned unchanged.
    """
    raw_data = json.loads(json_str)
    validator = TavernCardValidator(raw_data)
    version = validator.validate()
    if version is False:
        raise ValueError(f"Invalid character card format: {validator.last_validation_error}")
    if version == 1:
        return upgrade_v1_to_v2(raw_data)
    return raw_data


def write_card_to_json(card_dict: Dict[str, Any]) -> str:
    """Serializes a character card dictionary to a formatted JSON string."""
    return json.dumps(card_dict, indent=4, ensure_ascii=False)


def read_card_from_png(image_path: str) -> Dict[str, Any]:
    """
    Directly parses PNG binary chunks to extract 'ccv3' or 'chara' text data,
    bypassing Pillow info dictionary filtering. Supports V3 taking precedence over V2.
    A V1 'chara' card is upgraded to V2 by read_card_from_json().
    """
    text_chunks = {}

    with open(image_path, 'rb') as f:
        signature = f.read(8)
        if signature != b'\x89PNG\r\n\x1a\n':
            raise ValueError("Not a valid PNG file.")

        while True:
            length_bytes = f.read(4)
            if not length_bytes or len(length_bytes) < 4:
                break
            length = int.from_bytes(length_bytes, byteorder='big')
            chunk_type = f.read(4)
            chunk_data = f.read(length)
            crc = f.read(4)

            if chunk_type == b'tEXt':
                # tEXt format: keyword \0 text
                parts = chunk_data.split(b'\x00', 1)
                if len(parts) == 2:
                    keyword = parts[0].decode('latin-1', errors='ignore').strip().lower()
                    text = parts[1].decode('utf-8', errors='ignore')
                    text_chunks[keyword] = text
            elif chunk_type == b'iTXt':
                # iTXt format: keyword \0 compression_flag compression_method language_tag \0 translated_keyword \0 text
                parts = chunk_data.split(b'\x00', 3)
                if len(parts) >= 4:
                    keyword = parts[0].decode('latin-1', errors='ignore').strip().lower()
                    text = parts[3].decode('utf-8', errors='ignore')
                    text_chunks[keyword] = text
            elif chunk_type == b'IEND':
                break

    raw_data = None
    # V3 ('ccv3') takes precedence over V2 ('chara') per SillyTavern spec
    if 'ccv3' in text_chunks:
        raw_data = text_chunks['ccv3']
    elif 'chara' in text_chunks:
        raw_data = text_chunks['chara']

    if not raw_data:
        raise ValueError("No character metadata ('ccv3' or 'chara') found in PNG image.")

    decoded_bytes = base64.b64decode(raw_data)
    json_str = decoded_bytes.decode('utf-8')
    return read_card_from_json(json_str)

def write_card_to_png(image_path: str, output_path: str, card_dict: Dict[str, Any]) -> None:
    """
    Embeds the character card JSON dictionary as a base64-encoded 'chara'
    tEXt chunk into a target PNG image (preserving V2 export standard).
    """
    validator = TavernCardValidator(card_dict)
    if not validator.validate():
        raise ValueError(f"Cannot write invalid character card: {validator.last_validation_error}")

    json_str = json.dumps(card_dict, ensure_ascii=False)
    base64_data = base64.b64encode(json_str.encode('utf-8')).decode('utf-8')

    with Image.open(image_path) as img:
        metadata = PngInfo()

        for key, value in img.info.items():
            if key.lower() not in ('chara', 'ccv3'):
                if isinstance(value, str):
                    metadata.add_text(key, value)

        metadata.add_text('chara', base64_data)
        img.save(output_path, 'PNG', pnginfo=metadata)

def ensure_character_book(card_data: Dict[str, Any]) -> Dict[str, Any]:
    """
    Ensures a V2 card's inner 'data' dict has a valid character_book object.

    'card_data' is the data dict itself, not the whole card, so no 'data' key
    is ever inserted here. Doing so previously made the dict reference itself
    and caused 'Circular reference detected' on save.
    """
    book = card_data.get("character_book")
    if not isinstance(book, dict):
        book = {
            "name": "",
            "description": "",
            "scan_depth": None,
            "token_budget": None,
            "recursive_scanning": False,
            "extensions": {},
            "entries": []
        }
        card_data["character_book"] = book
    return book

def process_avatar_image(
    input_path: str,
    output_path: str,
    crop_aspect: Optional[str] = None,
    target_size: Optional[tuple] = None, # (width, height)
    max_dimension: Optional[int] = None,
    resize_mode: str = "crop", # "crop" (cover/center crop), "pad" (letterbox), or "stretch"
    pad_color: tuple = (0, 0, 0)
) -> None:
    """
    Processes an avatar image with advanced scaling modes (cover crop, padding, or stretch)
    to prevent image distortion.
    """
    with Image.open(input_path) as img:
        img = img.convert("RGB")
        w, h = img.size

        if crop_aspect == "1:1":
            dim = min(w, h)
            left = (w - dim) // 2
            top = (h - dim) // 2
            img = img.crop((left, top, left + dim, top + dim))
            w, h = img.size
        elif crop_aspect == "2:3":
            target_h = int(w * 1.5)
            if target_h <= h:
                top = (h - target_h) // 2
                img = img.crop((0, top, w, top + target_h))
            else:
                target_w = int(h / 1.5)
                left = (w - target_w) // 2
                img = img.crop((left, 0, left + target_w, h))
            w, h = img.size

        if target_size:
            tw, th = target_size
            if resize_mode == "stretch":
                img = img.resize((tw, th), Image.Resampling.LANCZOS)
            elif resize_mode == "pad":
                # Scale to fit inside tw x th while maintaining aspect ratio, then pad
                img.thumbnail((tw, th), Image.Resampling.LANCZOS)
                new_img = Image.new("RGB", (tw, th), pad_color)
                iw, ih = img.size
                paste_left = (tw - iw) // 2
                paste_top = (th - ih) // 2
                new_img.paste(img, (paste_left, paste_top))
                img = new_img
            else:
                # Default "crop": Cover target dimensions, center crop overflow
                src_ratio = w / h
                target_ratio = tw / th
                if src_ratio > target_ratio:
                    new_h = th
                    new_y = int(th * (w / h)) # placeholder calc
                    # Correct scaling based on ratio
                    scale = th / h
                    new_w = int(w * scale)
                    img = img.resize((new_w, th), Image.Resampling.LANCZOS)
                    left = (new_w - tw) // 2
                    img = img.crop((left, 0, left + tw, th))
                else:
                    scale = tw / w
                    new_h = int(h * scale)
                    img = img.resize((tw, new_h), Image.Resampling.LANCZOS)
                    top = (new_h - th) // 2
                    img = img.crop((0, top, tw, top + th))
        elif max_dimension:
            curr_w, curr_h = img.size
            if max(curr_w, curr_h) > max_dimension:
                if curr_w > curr_h:
                    new_w = max_dimension
                    new_h = int(curr_h * (max_dimension / curr_w))
                else:
                    new_h = max_dimension
                    new_w = int(curr_w * (max_dimension / curr_h))
                img = img.resize((new_w, new_h), Image.Resampling.LANCZOS)

        img.save(output_path, "PNG")
