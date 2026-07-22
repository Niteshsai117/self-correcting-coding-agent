"""Parses the model's search/replace edit block format (see Phase 0 architecture doc).

Format:
    <<<FILE: path/to/file.py>>>
    <<<SEARCH>>>
    exact original code
    <<<REPLACE>>>
    exact new code
    <<<END>>>
"""

import re
from dataclasses import dataclass

_BLOCK_RE = re.compile(
    r"<<<FILE:\s*(?P<file>[^>\n]+?)\s*>>>\s*\n"
    r"<<<SEARCH>>>\s*\n(?P<old>.*?)\n<<<REPLACE>>>\s*\n(?P<new>.*?)\n<<<END>>>",
    re.DOTALL,
)


@dataclass
class EditBlock:
    file: str
    old: str
    new: str


def parse_edit_blocks(text: str) -> list[EditBlock]:
    return [
        EditBlock(file=m.group("file").strip(), old=m.group("old"), new=m.group("new"))
        for m in _BLOCK_RE.finditer(text)
    ]
