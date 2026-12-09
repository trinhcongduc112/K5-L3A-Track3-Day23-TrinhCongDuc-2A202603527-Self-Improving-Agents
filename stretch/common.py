"""Tiện ích dùng chung cho S1, S2, S6. Chạy trong bản sao workspace, không ghi vào ledger của bài core."""
import shutil
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from harness.agent import run_task
from harness.contracts import ROOT, tree_hash
from harness.llm import LabLLM


def clone_config(name: str, prompt_suffix: str = "", memory_lines: list[str] | None = None) -> Path:
    """Tạo thư mục cấu hình từ v0, nối thêm vào prompt hoặc memory. Trả đường dẫn."""
    target = ROOT / "stretch_work" / "configs" / name
    shutil.rmtree(target, ignore_errors=True)
    shutil.copytree(ROOT / "versions/v0", target)
    if prompt_suffix:
        prompt = target / "system_prompt.md"
        prompt.write_text(prompt.read_text(encoding="utf-8") + prompt_suffix.strip() + "\n", encoding="utf-8")
    if memory_lines:
        (target / "memory.jsonl").write_text("\n".join(memory_lines) + "\n", encoding="utf-8")
    return target


def run_split(split: str, config: Path, label: str, llm=None, tasks=None) -> list[dict]:
    llm = llm or LabLLM(ROOT)
    run_id = f"stretch-{split}-{uuid.uuid4().hex}"
    paths = sorted(p for p in (ROOT / "tasks" / split).iterdir() if p.is_dir())
    if tasks is not None:
        paths = [p for p in paths if p.name in tasks]
    return [run_task(path, config, label, llm, run_id) for path in paths]


def passed(rows: list[dict]) -> int:
    return sum(row["passed"] for row in rows)


def tokens(rows: list[dict]) -> float:
    return sum(r["usage"]["prompt_tokens"] + r["usage"]["completion_tokens"] for r in rows) / len(rows)


__all__ = ["ROOT", "LabLLM", "clone_config", "run_split", "passed", "tokens", "tree_hash"]
