import re
import unicodedata


def _build_nfkc_single_char_variant_map() -> dict[str, set[str]]:
    variant_map: dict[str, set[str]] = {}
    for start, end in (
        (0x2E80, 0x2EFF),  # CJK Radicals Supplement
        (0x2F00, 0x2FDF),  # Kangxi Radicals
        (0xF900, 0xFAFF),  # CJK Compatibility Ideographs
        (0xFE30, 0xFE4F),  # CJK Compatibility Forms
        (0xFF00, 0xFFEF),  # Halfwidth and Fullwidth Forms
    ):
        for codepoint in range(start, end + 1):
            char = chr(codepoint)
            normalized = unicodedata.normalize("NFKC", char)
            if len(normalized) == 1 and normalized != char:
                variant_map.setdefault(normalized, set()).add(char)
    return variant_map


NFKC_SINGLE_CHAR_VARIANTS = _build_nfkc_single_char_variant_map()


def build_keyword_regex(keyword: str) -> str:
    parts: list[str] = []
    for char in keyword.strip():
        normalized = unicodedata.normalize("NFKC", char)
        variants = {char}
        if len(normalized) == 1:
            variants.add(normalized)
            variants.update(NFKC_SINGLE_CHAR_VARIANTS.get(normalized, set()))
        if len(variants) == 1:
            parts.append(re.escape(char))
        else:
            escaped_variants = "".join(re.escape(item) for item in sorted(variants))
            parts.append(f"[{escaped_variants}]")
    return "".join(parts)
