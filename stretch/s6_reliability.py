"""S6: chạy val ba lượt (v0), tính pass@3, pass^3 và cảnh báo drift theo tuần.

Mỗi lượt xóa cache LLM để không nhận lại câu trả lời cũ. Chạy trong bản sao workspace.
"""
import shutil

from common import ROOT, LabLLM, passed, run_split
from harness.contracts import write_json
from tools.drift_series import alerts, reliability


def main():
    base = ROOT / "versions/v0"
    matrix_by_task, runs = {}, []
    for number in range(1, 4):
        shutil.rmtree(ROOT / ".cache/llm", ignore_errors=True)
        llm = LabLLM(ROOT)
        rows = run_split("val", base, "v0", llm)
        runs.append({"run": number, "mode": llm.mode, "model": llm.model, "seed": llm.params["seed"],
                     "passed": f"{passed(rows)}/{len(rows)}", "cache": "xóa trước lượt"})
        for row in rows:
            matrix_by_task.setdefault(row["task_id"], []).append(row["passed"])
    matrix = [matrix_by_task[key] for key in sorted(matrix_by_task)]
    rates = reliability(matrix)
    weekly = alerts()
    write_json(ROOT / "results/s6_reliability.json", {
        "conditions": {"split": "val", "version": "v0", "runs": runs,
                       "note": "Mock luôn ra cùng kết quả nên pass@3 = pass^3; muốn thấy chênh lệch phải chạy live."},
        "pass_at_3": rates["pass_at_k"], "pass_all_3": rates["pass_all_k"],
        "unstable_tasks": [key for key in sorted(matrix_by_task) if len(set(matrix_by_task[key])) > 1],
        "drift_series": weekly, "alert_weeks": [item["week"] for item in weekly if item["alert"]],
    })
    print(f"pass@3 = {rates['pass_at_k']:.3f}, pass^3 = {rates['pass_all_k']:.3f}")


if __name__ == "__main__":
    main()
