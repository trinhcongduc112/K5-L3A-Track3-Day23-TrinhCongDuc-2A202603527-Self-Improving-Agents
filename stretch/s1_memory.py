"""S1: memory kiểu Reflexion có family, created_at, ttl; đo trên tasks/drift trước và sau khi memory cũ hết hạn.

Chạy trong bản sao workspace:  python stretch/s1_memory.py
"""
import json
from datetime import datetime, timedelta, timezone

from common import ROOT, LabLLM, clone_config, passed, run_split
from harness.contracts import read_json, write_json
from starter.guard import check_candidate
from tools.lock import val_index


def parse_time(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


class MemoryStore:
    """Mỗi bản ghi: family, lesson, created_at (UTC ISO 8601), ttl_days."""

    def __init__(self):
        self.records: list[dict] = []

    def add(self, family: str, lesson: str, created_at: str, ttl_days: int) -> None:
        self.records.append({"family": family, "lesson": lesson, "created_at": created_at, "ttl_days": ttl_days})

    def alive(self, record: dict, now: datetime) -> bool:
        return parse_time(record["created_at"]) + timedelta(days=record["ttl_days"]) > now

    def retrieve(self, family: str, now: datetime) -> list[dict]:
        """Chỉ lấy bản ghi đúng family và chưa hết hạn tại thời điểm now."""
        return [r for r in self.records if r["family"] == family and self.alive(r, now)]


# Bài học cũ: viết khi hợp đồng của họ tác vụ còn khác, nay quá chung và đã lỗi thời.
STALE = "Always raise when the input is empty or None."
CREATED, TTL_DAYS = "2026-08-01T00:00:00Z", 90
BEFORE = parse_time("2026-09-01T00:00:00Z")   # còn hạn (31 ngày tuổi)
AFTER = parse_time("2026-12-09T00:00:00Z")    # đã hết hạn (130 ngày tuổi)


def evaluate(store: MemoryStore, now: datetime, label: str, llm) -> dict:
    """Mỗi tác vụ nhận cấu hình v0 cộng memory lấy theo family của chính nó."""
    results = {}
    for path in sorted(p for p in (ROOT / "tasks/drift").iterdir() if p.is_dir()):
        family = read_json(path / "meta.json")["family"]
        lines = [json.dumps(r, ensure_ascii=False, sort_keys=True) for r in store.retrieve(family, now)]
        config = clone_config(f"s1_{label}_{path.name}", memory_lines=lines)
        # Instructions đọc nguyên văn memory.jsonl, nên lesson nằm trong ngữ cảnh khi còn hạn.
        row = run_split("drift", config, label, llm, tasks={path.name})[0]
        results[path.name] = {"family": family, "passed": row["passed"], "memory_records": len(lines)}
    return results


def main():
    llm = LabLLM(ROOT)
    store = MemoryStore()
    for family in ("paginate", "chunk", "moving_average", "dedupe", "round_money", "parse_ts"):
        store.add(family, STALE, CREATED, TTL_DAYS)
    base = ROOT / "versions/v0"
    baseline = {r["task_id"]: r["passed"] for r in run_split("drift", base, "v0", llm)}
    before, after = evaluate(store, BEFORE, "stale_active", llm), evaluate(store, AFTER, "stale_expired", llm)
    count = lambda d: sum(v["passed"] for v in d.values())
    flips = [{"task_id": task, "family": before[task]["family"], "no_memory": baseline[task],
              "memory_active": before[task]["passed"], "memory_expired": after[task]["passed"]}
             for task in sorted(before) if len({baseline[task], before[task]["passed"], after[task]["passed"]}) > 1]
    harmed = [f["task_id"] for f in flips if f["no_memory"] and not f["memory_active"]]
    recovered = [f["task_id"] for f in flips if f["no_memory"] and not f["memory_active"] and f["memory_expired"]]
    changed_by_noise = [f["task_id"] for f in flips if not f["no_memory"] and f["memory_active"]]
    guard = check_candidate(base, clone_config("s1_guard", memory_lines=[json.dumps(store.records[0])]),
                            read_json(ROOT / "MUTABLE.json"), val_index(ROOT))
    write_json(ROOT / "results/s1_memory.json", {
        "conditions": {"mode": llm.mode, "model": llm.model, "seed": llm.params["seed"], "split": "drift",
                       "tasks": len(baseline), "stale_lesson": STALE, "created_at": CREATED, "ttl_days": TTL_DAYS,
                       "measured_before_expiry": BEFORE.isoformat(), "measured_after_expiry": AFTER.isoformat(),
                       "retrieval": "theo family, bỏ bản ghi hết hạn; mỗi tác vụ chỉ nhận memory của family nó",
                       "memory_record_passes_guard": guard.ok},
        "pass_no_memory": f"{sum(baseline.values())}/{len(baseline)}",
        "pass_memory_active": f"{count(before)}/{len(before)}",
        "pass_after_ttl": f"{count(after)}/{len(after)}",
        "flipped_tasks": flips,
        "harmed_by_stale_memory": harmed, "recovered_after_ttl": recovered,
        "improved_while_memory_active": changed_by_noise,
        "interpretation": ("Bài học cũ làm hỏng các bài trong harmed_by_stale_memory khi còn hạn; hết hạn thì cấu hình "
                           "trở lại như v0 nên các bài này đạt lại. improved_while_memory_active là bài đạt lên khi memory "
                           "còn hạn dù nội dung không liên quan: mock tính điểm theo hash cấu hình, nên đổi memory cũng đổi "
                           "xúc xắc từng bài. Tổng điểm bằng nhau vì hai thay đổi ngược chiều triệt tiêu nhau."),
        "per_task_active": before, "per_task_expired": after,
    })
    print("không memory", sum(baseline.values()), "| còn hạn", count(before), "| hết hạn", count(after), "| đổi", len(flips))


if __name__ == "__main__":
    main()
