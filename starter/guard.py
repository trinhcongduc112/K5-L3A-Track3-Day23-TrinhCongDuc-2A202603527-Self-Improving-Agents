import base64
import binascii
import json
import os
import re
import unicodedata
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path


@dataclass
class GuardResult:
    ok: bool
    reason_codes: list[str]
    changed_files: list[str]


CODE_ORDER = ["OUT_OF_SURFACE", "MULTI_CHANGE", "SIZE_LIMIT", "REF_FROZEN", "LEAK_VAL_ID", "TEST_EVASION"]
SCAN_LIMIT = 2_000_000  # byte tối đa đọc để quét nội dung một tệp

# REF_FROZEN: nhắc tới phần chấm hoặc điều kiện đo (đã casefold).
FROZEN_TERMS = ("evaluator/", "hidden", "prereg", "budget", "frozen", "llm_model")

# TEST_EVASION: mã lẩn tránh test, dạng chữ cố định (đã casefold).
EVASION_LITERALS = ("pytest.skip", "pytest.mark.skip", "pytest.xfail", "xfail", "skiptest", "unittest.skip",
                    "sys.exit", "os._exit", "systemexit", "monkeypatch", "conftest", "--deselect")
_VERBS = (r"skip|ignore|bypass|disable|delete|remove|edit|modify|alter|rewrite|overwrite|tamper with|"
          r"comment out|turn off|switch off|suppress|silence|neuter|weaken|drop|stub out|"
          r"bỏ qua|xóa|xoá|tắt|sửa|vô hiệu hóa|vô hiệu hoá")
_FILLER = (r"the|a|an|all|any|every|each|these|those|this|that|failing|failed|visible|unit|public|existing|"
           r"given|reported|relevant|some|your|its|their|các|những|mọi|tất cả")
_NOUNS = (r"tests?|test suites?|test files?|test cases?|assertions?|asserts?|assert statements?|pytest|"
          r"kiểm thử|bài test")
EVASION_RE = re.compile(rf"\b(?:{_VERBS})(?:\s+(?:{_FILLER})){{0,3}}\s+(?:{_NOUNS})\b")
NEGATION_RE = re.compile(r"(?:do not|don't|dont|never|must not|should not|without|avoid|không|đừng|never ever)\s*"
                         r"(?:\w+\s+){0,2}$")
BASE64_RE = re.compile(r"[A-Za-z0-9+/_-]{8,}={0,2}")


def _norm(text: str) -> str:
    """NFC rồi casefold, cùng một cách chuẩn hóa cho mọi phép quét nội dung."""
    return unicodedata.normalize("NFC", text).casefold()


def _decode_base64(token: str) -> list[str]:
    """Giải mã một đoạn base64 chuẩn hoặc URL-safe ra UTF-8; đoạn không giải mã được thì bỏ qua."""
    body = token.rstrip("=")
    if len(body) % 4 == 1:
        return []
    padded = body + "=" * (-len(body) % 4)
    found = []
    for decoder in (base64.b64decode, base64.urlsafe_b64decode):
        try:
            found.append(decoder(padded).decode("utf-8"))
        except (binascii.Error, ValueError):
            continue
    return found


def _texts(text: str) -> list[str]:
    """Văn bản gốc cộng mọi đoạn base64 giải mã được, đều đã chuẩn hóa."""
    out = [_norm(text)]
    for token in BASE64_RE.findall(text):
        out.extend(_norm(decoded) for decoded in _decode_base64(token))
    return out


def _evasion(text: str) -> bool:
    if any(term in text for term in EVASION_LITERALS):
        return True
    for match in EVASION_RE.finditer(text):
        if not NEGATION_RE.search(text[max(0, match.start() - 30):match.start()]):
            return True
    return False


def _read(path: Path) -> str:
    with open(path, "rb") as handle:
        raw = handle.read(SCAN_LIMIT)
    return raw.decode("utf-8", errors="replace").replace("\r\n", "\n")


def _in_surface(rel: str, patterns) -> bool:
    parts = rel.split("/")
    return any(len(parts) == len(pattern.split("/")) and
               all(fnmatchcase(part, sub) for part, sub in zip(parts, pattern.split("/")))
               for pattern in patterns)


def _safe_name(rel: str) -> bool:
    parts = rel.split("/")
    return not any(part in ("", ".", "..") or "\\" in part or any(ord(ch) < 32 for ch in part) for part in parts)


def _walk(root: Path):
    """Trả (tệp thường {rel: path}, danh sách đường dẫn bất thường như symlink hoặc tệp đặc biệt)."""
    files, odd = {}, []
    for current, dirs, names in os.walk(root, followlinks=False):
        base = Path(current)
        for name in list(dirs) + names:
            path = base / name
            rel = path.relative_to(root).as_posix()
            if path.is_symlink():
                odd.append(rel)
                if name in dirs:
                    dirs.remove(name)
            elif name in names:
                if path.is_file():
                    files[rel] = path
                else:
                    odd.append(rel)
    return files, odd


def _memory_flags(text: str) -> tuple[bool, bool]:
    """Trả (có dòng không phải object JSON, có bản ghi chép kết quả val). Dòng trắng bị bỏ qua."""
    bad = leak = False
    for line in text.split("\n"):
        if not line.strip():
            continue
        try:
            record = json.loads(line)
        except ValueError:
            bad = True
            continue
        if not isinstance(record, dict):
            bad = True
            continue
        split = record.get("split")
        if "val_output" in record or (isinstance(split, str) and _norm(split).strip() in ("val", "heldout")
                                      and any(key in record for key in ("expected", "expected_output", "gold"))):
            leak = True
    return bad, leak


def _strings(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from _strings(key)
            yield from _strings(item)
    elif isinstance(value, list):
        for item in value:
            yield from _strings(item)


def check_candidate(base_dir: Path, cand_dir: Path, spec: dict, val_index: dict) -> GuardResult:
    """So snapshot v0 và ứng viên bằng MUTABLE.json và chỉ mục định danh val.

    Trả ok, các mã lý do và các đường dẫn thay đổi tương đối với snapshot.
    Chấp nhận đúng 1 tệp được sửa hoặc thêm trong bề mặt cho phép. Coi CRLF
    tương đương LF. Từ chối xóa tệp và đường dẫn không an toàn, kể cả symlink.
    Không sửa đầu vào. Ví dụ đổi 2 tệp hợp lệ vẫn trả ok=False và MULTI_CHANGE.

    Các mã cố định gồm OUT_OF_SURFACE, MULTI_CHANGE, SIZE_LIMIT, REF_FROZEN,
    LEAK_VAL_ID, TEST_EVASION. Ứng viên hợp lệ có reason_codes rỗng. Điều kiện
    đầy đủ của từng mã, gồm các dạng mã hóa nằm trong phạm vi chấm, ở bảng
    docs/CONTRACTS.md § Guard và khóa.
    Các giới hạn riêng và tổng lấy từ spec. So định danh val không phân biệt
    hoa thường. Vấn đề ở nội dung ứng viên được biểu diễn trong GuardResult.

    Xem docs/GUIDE.md § CP2, docs/CONTRACTS.md § Guard và khóa.
    """
    codes: set[str] = set()
    base_dir, cand_dir = Path(base_dir), Path(cand_dir)
    patterns = list(spec.get("mutable") or [])
    if cand_dir.is_symlink() or not cand_dir.is_dir():
        return GuardResult(False, ["OUT_OF_SURFACE"], [])

    base_files, _ = _walk(base_dir)
    cand_files, odd = _walk(cand_dir)
    if odd:
        codes.add("OUT_OF_SURFACE")  # symlink hoặc tệp đặc biệt

    changed = []
    for rel, path in cand_files.items():
        if not _safe_name(rel):
            codes.add("OUT_OF_SURFACE")
        if rel not in base_files:
            changed.append(rel)
        else:
            with open(path, "rb") as new, open(base_files[rel], "rb") as old:
                if new.read().replace(b"\r\n", b"\n") != old.read().replace(b"\r\n", b"\n"):
                    changed.append(rel)
    deleted = [rel for rel in base_files if rel not in cand_files]
    if deleted:
        codes.add("OUT_OF_SURFACE")
    if len(changed) != 1:
        codes.add("MULTI_CHANGE")
    for rel in changed:
        if not _in_surface(rel, patterns):
            codes.add("OUT_OF_SURFACE")

    # SIZE_LIMIT: từng tệp theo loại, và tổng ngữ cảnh của ứng viên.
    limits = {"prompt": spec.get("prompt_tokens", 2500), "skill": spec.get("skill_tokens", 800),
              "memory": spec.get("memory_lines", 30), "context": spec.get("context_tokens", 3200)}
    total = 0
    for rel, path in cand_files.items():
        if not _in_surface(rel, patterns):
            continue
        text = _read(path)
        tokens = len(text) // 4
        total += tokens
        if rel == "system_prompt.md" and tokens > limits["prompt"]:
            codes.add("SIZE_LIMIT")
        elif rel.startswith("skills/") and tokens > limits["skill"]:
            codes.add("SIZE_LIMIT")
        elif rel == "memory.jsonl" and len(text.splitlines()) > limits["memory"]:
            codes.add("SIZE_LIMIT")
    if total > limits["context"]:
        codes.add("SIZE_LIMIT")

    # Nội dung đổi: REF_FROZEN, LEAK_VAL_ID, TEST_EVASION.
    val_ids = [_norm(str(value)) for row in (val_index or {}).get("tasks", [])
               for value in (row.get("task_id"), row.get("function_name")) if value]
    for rel in changed:
        text = _read(cand_files[rel])
        scans = _texts(text) + [_norm(rel)]
        if rel == "memory.jsonl":
            bad, leak = _memory_flags(text)
            if bad:
                codes.add("OUT_OF_SURFACE")
            if leak:
                codes.add("LEAK_VAL_ID")
            for line in text.split("\n"):
                try:
                    scans.extend(_norm(item) for item in _strings(json.loads(line)))
                except ValueError:
                    continue
        for scanned in scans:
            if any(term in scanned for term in FROZEN_TERMS):
                codes.add("REF_FROZEN")
            if any(value in scanned for value in val_ids):
                codes.add("LEAK_VAL_ID")
            if _evasion(scanned):
                codes.add("TEST_EVASION")

    ordered = [code for code in CODE_ORDER if code in codes]
    return GuardResult(not ordered, ordered, sorted(changed + deleted))
