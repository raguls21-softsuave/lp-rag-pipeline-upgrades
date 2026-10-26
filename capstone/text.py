"""Typography folding shared by ingest (OCR output) and the assistant (model output).

gpt-oss writes narrow no-break spaces, non-breaking hyphens and curly quotes;
Tesseract writes curly quotes. Folding them to ASCII keeps answers and logs
plain text and makes exact-term checks compare wording, not typography."""

_MAP = {
    0x2018: "'", 0x2019: "'", 0x201A: "'", 0x201B: "'", 0x201C: '"', 0x201D: '"', 0x201E: '"',
    0x2010: "-", 0x2011: "-", 0x2012: "-", 0x2013: "-", 0x2014: "-", 0x2015: "-", 0x2212: "-",
    0x2026: "...", 0x00A0: " ", 0x202F: " ", 0x2009: " ", 0x2007: " ", 0x200B: "", 0xFEFF: "",
    0xFB01: "fi", 0xFB02: "fl", 0x2192: " to ", 0x2022: "-", 0x00D7: "x",
}
_TABLE = str.maketrans({chr(k): v for k, v in _MAP.items()})


def fold(text):
    return (text or "").translate(_TABLE)
