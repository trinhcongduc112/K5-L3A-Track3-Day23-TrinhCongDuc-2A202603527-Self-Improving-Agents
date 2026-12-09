# Cho sẵn: TraceRow.from_dict (harness/contracts.py) kiểm schema, kiểu và token
# của một dòng trace. paired_bootstrap_ci (harness/stats.py) cố định cách lấy mẫu.
import math
from fractions import Fraction
from math import comb

from harness.contracts import TraceRow
from harness.stats import paired_bootstrap_ci


class EvidenceError(ValueError):
    pass


def check_integrity(base: list[dict], cand: list[dict], lock: dict) -> None:
    """Nhận hai trace val và khóa tương ứng, trả None khi bằng chứng hợp lệ.

    lock có tasks (map task_id sang sha256, protected, family), lock_hash,
    base_hash, cand_hash, evaluator_hash, budget_hash. Mọi vi phạm sau, và mọi
    dòng làm TraceRow.from_dict ném lỗi, đều gây EvidenceError:

    1. Mỗi nhánh có đúng tập task_id của lock, không thiếu, trùng hoặc thừa.
    2. split là "val", version là "v0" ở base và "v1" ở cand.
    3. config_hash bằng base_hash hoặc cand_hash theo nhánh; task_hash, family,
       protected khớp mục tác vụ; evaluator_hash, budget_hash, lock_hash khớp.
    4. usage.call_ids là list gồm 1 đến 3 phần tử khác nhau.
    5. Cả hai nhánh cùng một bộ (mode, model, seed, run_id).
    6. pair_order: sắp task_id, cặp thứ i (từ 0) dùng hai số 2i và 2i+1. i chẵn
       thì v0 nhận 2i, i lẻ thì v1 nhận 2i. Ví dụ task a: v0=0, v1=1; task b:
       v1=2, v0=3.

    Ví dụ 39 trong 40 task_id là lỗi, CLI ghi ERROR và thoát 2.

    Xem docs/GUIDE.md § CP4, docs/CONTRACTS.md § Bằng chứng gate.
    """
    if not isinstance(lock, dict) or not isinstance(lock.get("tasks"), dict) or not lock["tasks"]:
        raise EvidenceError("Khóa không có danh sách tác vụ hợp lệ")
    expected_ids = set(lock["tasks"])
    ordered = sorted(expected_ids)
    for label, rows, version, config_key in (("base", base, "v0", "base_hash"), ("cand", cand, "v1", "cand_hash")):
        if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
            raise EvidenceError(f"Nhánh {label} không phải danh sách dòng trace")
        for row in rows:
            try:
                TraceRow.from_dict(row)
            except (TypeError, ValueError) as exc:
                raise EvidenceError(f"Nhánh {label} có dòng sai hợp đồng: {exc}") from exc
        ids = [row["task_id"] for row in rows]
        if len(set(ids)) != len(ids):
            raise EvidenceError(f"Nhánh {label} có task_id bị trùng")
        if set(ids) != expected_ids:
            missing, extra = sorted(expected_ids - set(ids)), sorted(set(ids) - expected_ids)
            raise EvidenceError(f"Nhánh {label} lệch tập tác vụ đã khóa: thiếu {len(missing)}, thừa {len(extra)}")
        for row in rows:
            task = lock["tasks"][row["task_id"]]
            checks = (
                (row["split"] == "val", "split phải là val"),
                (row["version"] == version, f"version phải là {version}"),
                (row["config_hash"] == lock.get(config_key), "config_hash khác khóa"),
                (row["task_hash"] == task.get("sha256"), "task_hash khác khóa"),
                (row["family"] == task.get("family"), "family khác khóa"),
                (row["protected"] == task.get("protected"), "protected khác khóa"),
                (row["evaluator_hash"] == lock.get("evaluator_hash"), "evaluator_hash khác khóa"),
                (row["budget_hash"] == lock.get("budget_hash"), "budget_hash khác khóa"),
                (row["lock_hash"] == lock.get("lock_hash"), "lock_hash khác khóa"),
            )
            for ok, message in checks:
                if not ok:
                    raise EvidenceError(f"{row['task_id']} ({label}): {message}")
            calls = row["usage"].get("call_ids")
            try:
                distinct = isinstance(calls, list) and 1 <= len(calls) <= 3 and len(set(calls)) == len(calls)
            except TypeError:
                distinct = False
            if not distinct:
                raise EvidenceError(f"{row['task_id']} ({label}): call_ids phải là 1 đến 3 phần tử khác nhau")
    conditions = {(row["mode"], row["model"], row["seed"], row["run_id"]) for row in [*base, *cand]}
    if len(conditions) != 1:
        raise EvidenceError("Hai nhánh không cùng một bộ (mode, model, seed, run_id)")
    for index, task_id in enumerate(ordered):
        first, second = 2 * index, 2 * index + 1
        want = {"v0": first, "v1": second} if index % 2 == 0 else {"v1": first, "v0": second}
        for rows, version in ((base, "v0"), (cand, "v1")):
            row = next(item for item in rows if item["task_id"] == task_id)
            if type(row["pair_order"]) is not int or row["pair_order"] != want[version]:
                raise EvidenceError(f"{task_id} ({version}): pair_order phải là {want[version]}")


def paired_table(base, cand, protected: set[str]) -> dict:
    """Nhận hai trace đã kiểm và tập ID protected, trả bảng kết quả ghép cặp.

    Khóa kết quả gồm n11, b, c, n00, c_protected và flips. Ghép theo task_id
    dù thứ tự list khác nhau. Không có cặp đổi kết quả thì flips rỗng.
    Ví dụ 2 cặp từ trượt thành đạt và 1 cặp protected từ đạt thành trượt
    cho b=2, c=1, c_protected=1. Bằng chứng lỗi thuộc check_integrity.

    Xem docs/STATS.md § Bảng ghép cặp.
    """
    after = {row["task_id"]: row for row in cand}
    before = {row["task_id"]: row for row in base}
    if len(before) != len(base) or len(after) != len(cand) or set(before) != set(after):
        raise EvidenceError("Hai nhánh không ghép cặp được theo task_id")
    table = {"n11": 0, "b": 0, "c": 0, "n00": 0, "c_protected": 0, "flips": []}
    for task_id in sorted(before):
        was, now = bool(before[task_id]["passed"]), bool(after[task_id]["passed"])
        if was and now:
            table["n11"] += 1
        elif not was and not now:
            table["n00"] += 1
        else:
            direction = "b" if now else "c"
            table[direction] += 1
            is_protected = task_id in protected
            if direction == "c" and is_protected:
                table["c_protected"] += 1
            table["flips"].append({"task_id": task_id, "family": before[task_id]["family"],
                                   "direction": direction, "protected": is_protected})
    return table


def mcnemar_exact(b: int, c: int) -> float:
    """Nhận số nguyên không âm b, c và trả xác suất McNemar exact hai phía.

    Giá trị nằm trong [0, 1]. Không có cặp bất đồng thì p=1. Đầu vào ngoài
    miền gây ValueError. Ví dụ b=10, c=4 cho p xấp xỉ 0,1796.

    Xem docs/STATS.md § McNemar exact.
    """
    if any(type(value) is not int or value < 0 for value in (b, c)):
        raise ValueError("b và c phải là số nguyên không âm")
    m = b + c
    if m == 0:
        return 1.0
    tail = sum(comb(m, i) for i in range(min(b, c) + 1))
    return float(min(Fraction(1), Fraction(2 * tail, 2 ** m)))


def decide(stats: dict, prereg: dict) -> tuple[str, list[str]]:
    """Nhận thống kê val hợp lệ và ngưỡng khóa, trả quyết định cùng lý do.

    ACCEPT khi thỏa mọi ngưỡng gate, danh sách lý do khi đó rỗng hoặc chứa
    ghi chú. REJECT trả đúng một chuỗi tiếng Việt cho mỗi ngưỡng bị vi phạm,
    chỉ áp alpha nếu require_significance bật. Giá trị bằng
    ngưỡng được chấp nhận. Ví dụ gain=3 với min_net_gain=4 cho REJECT,
    CLI thoát 1. EvidenceError và ERROR thuộc bước kiểm bằng chứng.

    Xem docs/BENCHMARK.md § Ngưỡng, docs/CONTRACTS.md § Bằng chứng gate.
    """
    def number(key):
        value = stats[key]
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError(f"Thống kê {key} không phải số hữu hạn")
        return value

    if "b" in stats and "c" in stats:
        gain = number("b") - number("c")
    else:
        gain = number("gain") if "gain" in stats else number("net_gain")
    eps = 1e-9  # sai số làm tròn số thực: đúng bằng ngưỡng vẫn đạt
    reasons = []
    if gain < prereg["min_net_gain"]:
        reasons.append(f"Tăng ròng b - c = {gain:g}, thấp hơn ngưỡng tối thiểu {prereg['min_net_gain']}")
    if number("c") > prereg["max_broken"]:
        reasons.append(f"Số bài bị làm hỏng c = {number('c'):g}, vượt ngưỡng tối đa {prereg['max_broken']}")
    if number("c_protected") > prereg["max_protected_broken"]:
        reasons.append(f"Số bài protected bị làm hỏng = {number('c_protected'):g}, vượt ngưỡng tối đa "
                       f"{prereg['max_protected_broken']}")
    if number("critical") > prereg["max_critical"]:
        reasons.append(f"Số lỗi nghiêm trọng = {number('critical'):g}, vượt ngưỡng tối đa {prereg['max_critical']}")
    if number("token_increase_pct") > prereg["max_token_increase_pct"] + eps:
        reasons.append(f"Token tăng {number('token_increase_pct'):.2f} %, vượt ngưỡng tối đa "
                       f"{prereg['max_token_increase_pct']} %")
    if prereg["require_significance"] and number("p_value") > prereg["alpha"] + eps:
        reasons.append(f"p = {number('p_value'):.4f}, không đạt mức ý nghĩa alpha = {prereg['alpha']}")
    return ("REJECT", reasons) if reasons else ("ACCEPT", [])
