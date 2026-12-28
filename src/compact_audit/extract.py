"""Deterministic, deliberately conservative surface-pattern extraction."""
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path

CATEGORIES = ('decision', 'constraint', 'error', 'file_edit', 'todo')
MAX_ITEMS = 500
SOURCE_LIMIT = 500


def normalize(text):
    return re.sub(r'[\W_]+', ' ', unicodedata.normalize('NFC', text).casefold()).strip()


@dataclass(frozen=True)
class Item:
    category: str
    key: str
    text: str
    severity: str
    basename: str = ''


@dataclass
class Extraction:
    items: list
    parse_errors: int = 0
    truncated: bool = False


DECISION = re.compile(r'\b(?:decision\s*:|decided to\b|we will use\b|chosen\b|agreed to\b|going with\b)', re.I)
CONSTRAINT = re.compile(r'\b(?:must not\b|never\s+\S|do not\b|must always\b|only\s+\S|required\b)', re.I)
ERROR = re.compile(r'\b(?:error\b|traceback\b|failed\b|failed with\b|exit code\s*[:=]?\s*-?0*[1-9]\d*\b)', re.I)
EDIT = re.compile(r'\b(?:edited|changed|created|deleted|modified|wrote|rewrote|updated)\b', re.I)
# Match complete path components, including platform-specific roots.
_COMPONENT = r'[\w.-]+'
_PREFIX = r'(?:(?:[A-Za-z]:)?[/\\]|~/|(?:\.{1,2}[/\\]))?(?:' + _COMPONENT + r'[/\\])*'
_EXTENSIONS = r'py|js|ts|md|json|yaml|toml|go|rs|tsx|jsx|yml|css|scss|html|htm|sh|bash|zsh|c|h|cpp|hpp|java|rb|php|txt|cfg|ini|sql|xml|svg|vue|svelte|lock'
PATH = re.compile(r'(?<![\w/\\.:-])' + _PREFIX + r'(?:' + _COMPONENT + r'\.(?i:' + _EXTENSIONS + r')\b|Dockerfile\b|Makefile\b|LICENSE\b|\.gitignore\b|\.env\.example\b|(?i:src|tests|docs)[/\\][\w./\\-]+)')
URL = re.compile(r'\b[a-zA-Z][a-zA-Z0-9+.-]*://\S+')

TODO = re.compile(r'\b(?:todo|fixme|not done|remaining|next step|still need)\b', re.I)


def _text_value(value):
    """Extract textual blocks; unsupported selected values are errors."""
    if isinstance(value, str):
        return value
    if isinstance(value, dict):
        for key in ('content', 'text', 'message'):
            if key in value:
                return _text_value(value[key])
        return ''
    if isinstance(value, list):
        blocks = []
        for block in value:
            if isinstance(block, str):
                blocks.append(block)
            elif isinstance(block, dict):
                # Non-text blocks (including scalar metadata) are ignored.
                for key in ('text', 'content'):
                    if key in block and isinstance(block[key], (str, list)):
                        blocks.append(_text_value(block[key]))
                        break
        return '\n'.join(blocks)
    raise ValueError('expected text, blocks, or message object')


def read_transcript(path, text_override=None):
    """Return non-empty source lines and the number of malformed records."""
    path = Path(path)
    text = path.read_text(encoding='utf-8-sig') if text_override is None else text_override.lstrip('\ufeff')
    suffix = path.suffix.lower()
    if str(path) == '-':
        first = next ( (line for line in text.splitlines() if line.strip()), '' )
        suffix = '.jsonl' if first.lstrip().startswith('{') else ''
    lines, errors = [], 0
    if suffix == '.json':
        try:
            data = json.loads(text)
            if isinstance(data, dict):
                data = data.get('messages')
            if not isinstance(data, list):
                raise ValueError('expected messages list')
        except (ValueError, TypeError):
            return [], 1
        records = data
    elif suffix == '.jsonl':
        records = []
        for raw in text.splitlines():
            if raw.strip():
                try:
                    record = json.loads(raw)
                    if not isinstance(record, dict):
                        raise ValueError('expected object')
                    records.append(record)
                except (ValueError, TypeError):
                    errors += 1
    else:
        return [line for line in text.splitlines() if line.strip()], 0
    for record in records:
        try:
            if not isinstance(record, (str, dict)):
                raise ValueError('expected message')
            value = _text_value(record)
            lines.extend(line for line in value.splitlines() if line.strip())
        except (ValueError, TypeError):
            errors += 1
    return lines, errors


def extract(lines, parse_errors=0):
    items, seen = [], set()
    truncated = False
    for line in lines:
        candidates = []
        for category, pattern in (('decision', DECISION), ('constraint', CONSTRAINT), ('error', ERROR)):
            if pattern.search(line):
                key = normalize(re.sub(r'\d+', '', line) if category == 'error' else line)
                candidates.append(Item(category, key, line[:SOURCE_LIMIT], 'HIGH'))
        if EDIT.search(line):
            urls = [match.span() for match in URL.finditer(line)]
            for match in PATH.finditer(line):
                if any(start <= match.start() < end for start, end in urls):
                    continue
                path = match.group().rstrip('./\\').replace('\\', '/')
                candidates.append(Item('file_edit', normalize(path), line[:SOURCE_LIMIT], 'MEDIUM', normalize(path.rsplit('/', 1)[-1])))
        if TODO.search(line):
            candidates.append(Item('todo', normalize(line), line[:SOURCE_LIMIT], 'MEDIUM'))
        for item in candidates:
            identity = (item.category, item.key)
            if identity in seen:
                continue
            seen.add(identity)
            if len(items) < MAX_ITEMS:
                items.append(item)
            else:
                truncated = True
    return Extraction(items, parse_errors, truncated)
