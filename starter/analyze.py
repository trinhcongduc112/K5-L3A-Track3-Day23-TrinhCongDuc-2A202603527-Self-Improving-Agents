import json
from dataclasses import dataclass


class SplitError(ValueError):
    pass


@dataclass
class Cluster:
    key: str
    task_ids: list[str]
    evidence: list[dict]
    hypothesis: str = ""
    split: str = "dev"


def load_dev_trace(path: str) -> list[dict]:
    """Đọc tệp UTF-8 JSONL tại path, trả danh sách object theo thứ tự tệp.

    Bỏ dòng trắng, tệp rỗng cho danh sách rỗng. Một dòng thiếu split hoặc
    có split khác dev làm hỏng cả lượt đọc và gây SplitError. Tệp thiếu gây
    OSError, JSON lỗi gây ValueError. Ví dụ 2 dòng dev và 1 dòng trắng cho 2 row.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Tác vụ và trace.
    """
    rows = []
    with open(path, encoding="utf-8") as handle:
        for number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Dòng {number} không phải JSON hợp lệ: {exc}") from exc
            if not isinstance(row, dict):
                raise ValueError(f"Dòng {number} không phải object JSON")
            if row.get("split") != "dev":
                raise SplitError(f"Dòng {number} có split {row.get('split')!r}, chỉ chấp nhận 'dev'")
            rows.append(row)
    return rows


def cluster_failures(rows: list[dict], min_size: int = 3) -> list[Cluster]:
    """Nhận trace dev và kích thước cụm tối thiểu, trả các Cluster tất định.

    Cụm dùng khóa family:tag đầu tiên, chỉ gồm tác vụ trượt, tính task_id
    duy nhất. Evidence lưu tối thiểu 2 event test_result thật dưới dạng
    {task_id, split, event}. hypothesis ban đầu rỗng. Loại cụm nhỏ hoặc
    thiếu evidence. Từ chối split khác dev bằng SplitError và min_size < 1
    bằng ValueError. Ví dụ 3 tác vụ cùng họ và tag đủ evidence tạo 1 cụm
    với min_size=3, còn 2 tác vụ tạo 0 cụm.

    Xem docs/GUIDE.md § CP1, docs/CONTRACTS.md § Hàm học viên.
    """
    if isinstance(min_size, bool) or not isinstance(min_size, int) or min_size < 1:
        raise ValueError("min_size phải là số nguyên >= 1")
    for row in rows:
        if row.get("split") != "dev":
            raise SplitError(f"Tác vụ {row.get('task_id')!r} có split {row.get('split')!r}, chỉ chấp nhận 'dev'")
    groups: dict[str, dict] = {}
    for row in rows:
        tags = row.get("failed_tags")
        if row.get("passed") or not tags:
            continue
        group = groups.setdefault(f"{row.get('family')}:{tags[0]}", {"ids": set(), "evidence": []})
        task_id = row["task_id"]
        if task_id in group["ids"]:
            continue  # một tác vụ chỉ được tính một lần
        group["ids"].add(task_id)
        for event in row.get("events") or []:
            if isinstance(event, dict) and event.get("type") == "test_result":
                group["evidence"].append({"task_id": task_id, "split": "dev", "event": event})
    clusters = [Cluster(key=key, task_ids=sorted(group["ids"]), evidence=group["evidence"])
                for key, group in groups.items() if len(group["ids"]) >= min_size and len(group["evidence"]) >= 2]
    return sorted(clusters, key=lambda cluster: (-len(cluster.task_ids), cluster.key))
