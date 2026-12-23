"""Shared normalization for story identities and comparison keys."""
import unicodedata

def normalize_name(value: str) -> str:
    return ' '.join(unicodedata.normalize('NFKC',value).split()).casefold()
