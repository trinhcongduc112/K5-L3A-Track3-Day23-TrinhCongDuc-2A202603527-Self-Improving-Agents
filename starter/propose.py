import json
import re
import shutil
from pathlib import Path

# Cho sẵn trong harness/proposals.py: schema Proposal, bộ đọc JSON nghiêm ngặt và
# hàm ghi diff cùng metadata. Nên đọc trước khi viết hai hàm bên dưới.
from harness.proposals import Proposal, parse_proposal, write_candidate_record


SYSTEM_MESSAGE = (
    "You improve a bug-fixing agent by changing exactly one of its instruction files. "
    "The user message is a JSON object with split (always dev), cards (summaries of recurring failure clusters "
    "seen on dev tasks) and config (the current system_prompt.md, skills/*.md and memory.jsonl). "
    "Answer with exactly one JSON object and nothing else. It has exactly these keys: "
    "change_type (edit_prompt, add_skill or add_memory), "
    "target_file (system_prompt.md for edit_prompt, skills/<name>.md for add_skill, memory.jsonl for add_memory), "
    "content (the complete new prompt for edit_prompt, the complete new skill file for add_skill, "
    "or 1 to 5 JSON object lines to append for add_memory), "
    "target_cluster (the key of one card), hypothesis (why the failures happen), "
    "predicted_delta_pp (finite number: expected change of the pass rate in percentage points) and "
    "predicted_token_change_pct (finite number: expected change of tokens per task in percent). "
    "Change one thing only, keep it short, and base every sentence on the evidence in the cards."
)
EVENT_KEYS = ("suite", "passed", "attempt", "failed_tags")


def _card(cluster: dict) -> dict:
    events = []
    for item in cluster.get("evidence") or []:
        if item.get("split", "dev") != "dev":
            raise ValueError("Evidence ngoài dev")
        event = item.get("event") or {}
        events.append({key: event[key] for key in EVENT_KEYS if key in event})
    return {"key": cluster["key"], "count": len(cluster.get("task_ids") or []), "events": events}


def _read_config(config_dir: Path) -> dict:
    config_dir = Path(config_dir)
    names = ["system_prompt.md", *sorted(p.relative_to(config_dir).as_posix() for p in (config_dir / "skills").glob("*.md")),
             "memory.jsonl"]
    return {name: (config_dir / name).read_bytes().decode("utf-8") for name in names if (config_dir / name).is_file()}


def build_reflection_prompt(clusters: list[dict], config_dir: Path, max_cards: int = 3) -> list[dict]:
    """Nhận các cụm dev và snapshot v0, trả messages chứa role và content.

    Message cuối có content là chuỗi JSON với 3 khóa split ("dev"), cards và
    config. Card lấy từ các cụm đầu danh sách theo đúng thứ tự nhận vào, tối
    đa min(3, max_cards) và không âm. Mỗi card có key, count (len task_ids) và
    events tóm tắt từ dev (chỉ giữ suite, passed, attempt, failed_tags).
    config ánh xạ đường dẫn tương đối (system_prompt.md, skills/*.md,
    memory.jsonl) sang nội dung của snapshot. Không gửi nội dung test hoặc
    metadata riêng của evaluator. Từ chối cụm ngoài dev
    bằng ValueError. Ví dụ 5 cụm dev với max_cards=9 cho tối đa 3 card.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    if any(cluster.get("split") != "dev" for cluster in clusters):
        raise ValueError("Chỉ nhận cụm từ dev")
    cards = [_card(cluster) for cluster in clusters[:max(0, min(3, max_cards))]]
    payload = {"split": "dev", "cards": cards, "config": _read_config(config_dir)}
    return [{"role": "system", "content": SYSTEM_MESSAGE},
            {"role": "user", "content": json.dumps(payload, ensure_ascii=False, sort_keys=True)}]


def make_candidate(proposal: Proposal, base_dir: Path, out_dir: Path) -> Path:
    """Áp Proposal lên bản sao snapshot base_dir và trả đường dẫn out_dir.

    Tạo đúng 1 thay đổi cấu hình, rồi gọi write_candidate_record(out_dir,
    proposal, before, after) với nội dung trước và sau của target_file để ghi
    diff cạnh out_dir và results/candidate.json. edit_prompt và add_skill thay
    hoặc tạo cả tệp, add_memory nối vào cuối memory.jsonl. Không sửa
    state.json: checksum memory do bước release tính lại, sửa ở đây sẽ thành
    tệp đổi thứ hai và bị guard từ chối. Giữ nguyên các tệp khác. Từ chối ghi đè thư mục
    ứng viên, skill trùng và thay đổi rỗng bằng ValueError. Lỗi đọc hoặc ghi
    có thể gây OSError. Ví dụ nối 3 dòng memory chỉ đổi 1 tệp và sinh 1 diff.

    Xem docs/GUIDE.md § CP3, docs/CONTRACTS.md § Proposer.
    """
    base_dir, out_dir = Path(base_dir), Path(out_dir)
    kind, target = proposal.change_type, proposal.target_file
    allowed = {"edit_prompt": target == "system_prompt.md", "add_memory": target == "memory.jsonl",
               "add_skill": re.fullmatch(r"skills/[\w-]+\.md", target) is not None}
    if not allowed.get(kind):
        raise ValueError("Loại thay đổi hoặc tệp đích không hợp lệ")
    if out_dir.exists() or out_dir.is_symlink():
        raise ValueError("Thư mục ứng viên đã tồn tại")
    source = base_dir / target
    before = source.read_bytes().decode("utf-8") if source.is_file() else ""
    if kind == "add_skill":
        if source.exists():
            raise ValueError("Skill đã tồn tại")
        after = proposal.content
    elif kind == "add_memory":
        addition = proposal.content.strip()
        if not addition:
            raise ValueError("Memory rỗng")
        after = before + ("\n" if before and not before.endswith("\n") else "") + addition + "\n"
    else:
        after = proposal.content
    if after == before or not after.strip():
        raise ValueError("Thay đổi rỗng")
    try:
        shutil.copytree(base_dir, out_dir, symlinks=True)
        destination = out_dir / target
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(after.encode("utf-8"))
        write_candidate_record(out_dir, proposal, before, after)
    except OSError:
        shutil.rmtree(out_dir, ignore_errors=True)
        raise
    return out_dir
