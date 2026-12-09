import shutil
import tempfile
from pathlib import Path

# Giữ nguyên tên smoke ở mức module: test thay hàm này bằng bản giả.
# Cho sẵn thêm: harness.registry_ops.snapshot(registry_dir, version) kiểm schema
# state, checksum memory và manifest <version>.sha256.json; harness.contracts có
# file_hash, tree_hash, write_json, atomic_text; tools.lock có verify.
from harness.contracts import atomic_text, file_hash, read_json, tree_hash, write_json
from harness.registry_ops import ReleaseBlocked, smoke, smoke_label, snapshot
from tools import lock as lock_tools


def _smoke_passed(path, *extra) -> dict:
    """Chạy smoke của bản đích; mọi lỗi hoặc kết quả khác 3/3 đều chặn thao tác."""
    try:
        result = smoke(path, *extra)
    except Exception as exc:
        raise ReleaseBlocked(f"Smoke không chạy được: {exc}") from exc
    if not isinstance(result, dict) or result.get("passed") != 3 or result.get("total") != 3:
        raise ReleaseBlocked(f"Smoke chưa đạt 3/3: {smoke_label(result)}")
    return result


def release(version: str, gate_report: Path, lock: Path, approve: bool) -> dict:
    """Nhận phiên bản v1, đường dẫn biên bản gate, lock và phê duyệt tường minh.

    lock là <workspace>/results/lock.json, vì vậy workspace = lock.parent.parent
    và registry = workspace/"versions". Trình tự:

    1. Chặn khi approve khác True hoặc version khác "v1".
    2. tools.lock.verify(workspace, lock) xác minh ứng viên và PREREG còn khớp.
    3. Biên bản gate phải ACCEPT, exit_code 0, lock_hash bằng file_hash(lock),
       cand_hash và prereg_hash khớp lock.
    4. Chép candidates/<tên trong lock> sang thư mục tạm, ghi lại
       state.json.memory_sha256 = file_hash(memory.jsonl).
    5. smoke(thư mục tạm, workspace) trả {"passed": 3, "total": 3} mới đi tiếp.
    6. Tạo versions/v1 (đã có mà tree_hash khác thì chặn), ghi
       versions/v1.sha256.json = {"snapshot_hash": ...}, rồi atomic_text ACTIVE.

    Trả {"active": "v1", "smoke": "3/3", "snapshot_hash": ...}; smoke là chuỗi
    do smoke_label tạo. Mọi điều kiện không đạt ném ReleaseBlocked và giữ
    ACTIVE. Ví dụ smoke 2/3 chặn phát hành v1.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    if approve is not True:
        raise ReleaseBlocked("Phát hành cần phê duyệt tường minh")
    if version != "v1":
        raise ReleaseBlocked("Chỉ phát hành được v1")
    lock, gate_report = Path(lock), Path(gate_report)
    workspace = lock.parent.parent
    registry = workspace / "versions"
    try:
        locked = lock_tools.verify(workspace, lock)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReleaseBlocked(f"Khóa ứng viên hoặc PREREG không còn khớp: {exc}") from exc
    try:
        report = read_json(gate_report)
        accepted = (report["decision"] == "ACCEPT" and report["exit_code"] == 0
                    and report["lock_hash"] == file_hash(lock)
                    and report["cand_hash"] == locked["cand_hash"]
                    and report["prereg_hash"] == locked["prereg_hash"])
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ReleaseBlocked(f"Biên bản gate không hợp lệ: {exc}") from exc
    if not accepted:
        raise ReleaseBlocked("Biên bản gate không phải ACCEPT khớp với khóa")
    try:
        source = lock_tools.candidate_path(workspace, locked["candidate"])
    except (ValueError, KeyError) as exc:
        raise ReleaseBlocked(f"Không tìm thấy ứng viên đã khóa: {exc}") from exc

    with tempfile.TemporaryDirectory() as folder:
        staged = Path(folder) / "v1"
        try:
            shutil.copytree(source, staged, symlinks=True)
            state = read_json(staged / "state.json")
            state["memory_sha256"] = file_hash(staged / "memory.jsonl")
            write_json(staged / "state.json", state)
        except (OSError, ValueError, KeyError) as exc:
            raise ReleaseBlocked(f"Không dựng được snapshot v1: {exc}") from exc
        result = _smoke_passed(staged, workspace)
        staged_hash = tree_hash(staged)
        target = registry / "v1"
        created = False
        try:
            if target.exists() or target.is_symlink():
                if target.is_symlink() or not target.is_dir() or tree_hash(target) != staged_hash:
                    raise ReleaseBlocked("versions/v1 đã tồn tại với nội dung khác")
            else:
                partial = registry / ".v1.partial"
                shutil.rmtree(partial, ignore_errors=True)
                shutil.copytree(staged, partial, symlinks=True)
                partial.rename(target)
                created = True
            write_json(registry / "v1.sha256.json", {"snapshot_hash": staged_hash})
            atomic_text(registry / "ACTIVE", "v1\n")
        except OSError as exc:
            if created:
                shutil.rmtree(target, ignore_errors=True)
            raise ReleaseBlocked(f"Không ghi được registry: {exc}") from exc
    return {"active": "v1", "smoke": smoke_label(result), "snapshot_hash": staged_hash}


def rollback(to: str, registry_dir: Path) -> dict:
    """Nhận phiên bản đích và thư mục registry, trả biên bản khôi phục.

    snapshot(registry_dir, to) kiểm snapshot và state trước, sau đó
    smoke(đường dẫn snapshot) phải đạt, cuối cùng mới đổi ACTIVE nguyên tử bằng
    atomic_text. registry_dir có thể là bản nháp ngoài versions/, smoke mặc
    định lấy tác vụ từ workspace của lab. Trả active, smoke (chuỗi "3/3"),
    state_restored, state_sha256 (file_hash của state.json), memory_sha256
    (giá trị trong state). Nếu ACTIVE đã đúng đích, không ghi lại con trỏ và
    trả cùng biên bản. Snapshot thiếu, lỗi schema hoặc smoke trượt gây
    ReleaseBlocked. Ví dụ v1 về v0 cho active="v0", state_restored=True.

    Xem docs/GUIDE.md § CP5, docs/CONTRACTS.md § Registry.
    """
    registry_dir = Path(registry_dir)
    path, state = snapshot(registry_dir, to)
    result = _smoke_passed(path)
    pointer = registry_dir / "ACTIVE"
    current = pointer.read_text(encoding="utf-8").strip() if pointer.is_file() else None
    if current != to:
        try:
            atomic_text(pointer, to + "\n")
        except OSError as exc:
            raise ReleaseBlocked(f"Không đổi được ACTIVE: {exc}") from exc
    restored = (pointer.read_text(encoding="utf-8").strip() == to
                and state["memory_sha256"] == file_hash(path / "memory.jsonl"))
    return {"active": to, "smoke": smoke_label(result), "state_restored": restored,
            "state_sha256": file_hash(path / "state.json"), "memory_sha256": state["memory_sha256"]}
