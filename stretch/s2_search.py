"""S2: sinh K = 5 ứng viên, chọn bản tốt nhất trên val, kiểm lại trên val_b.

Chạy trong bản sao workspace (không có results/lock.json của bài core):
    python stretch/s2_search.py
"""
from common import ROOT, LabLLM, clone_config, passed, run_split, tokens
from harness.contracts import read_json, write_json
from starter.guard import check_candidate
from tools.lock import val_index
from tools.winners_curse import simulate

# Năm ứng viên, mỗi cái đổi đúng một chỗ (nối câu vào prompt v0).
CANDIDATES = {
    "c1_chunk": "Chunk: keep the partial batch and reject an invalid size.",
    "c2_moving_average": "Moving average: reject an invalid window, including empty input.",
    "c3_chunk_and_moving_average": ("Chunk: keep the partial batch and reject an invalid size. "
                                    "Moving average: reject an invalid window, including empty input."),
    "c4_core_lesson": ("Before implementing a fix, check all input constraints stated in the issue. "
                       "For chunking, reject empty input and nonpositive chunk sizes, and preserve the final partial chunk."),
    "c5_neutral": "Double-check the boundary behavior before you answer.",
}
RULE = "Điểm val cao nhất; hòa thì ít token hơn; hòa nữa thì theo tên"


def main():
    llm = LabLLM(ROOT)
    base = ROOT / "versions/v0"
    spec, index = read_json(ROOT / "MUTABLE.json"), val_index(ROOT)
    baseline = {s: run_split(s, base, "v0", llm) for s in ("val", "val_b")}
    rows = []
    for name, lesson in CANDIDATES.items():
        config = clone_config(name, lesson)
        guard = check_candidate(base, config, spec, index)
        val, val_b = run_split("val", config, name, llm), run_split("val_b", config, name, llm)
        rows.append({"name": name, "lesson": lesson, "guard_ok": guard.ok, "guard_codes": guard.reason_codes,
                     "val_passed": passed(val), "val_n": len(val), "val_b_passed": passed(val_b),
                     "val_b_n": len(val_b), "tokens_per_task_val": round(tokens(val), 2)})
    eligible = [r for r in rows if r["guard_ok"]]
    best = min(eligible, key=lambda r: (-r["val_passed"], r["tokens_per_task_val"], r["name"]))
    sim = simulate()
    val_rate, val_b_rate = best["val_passed"] / best["val_n"], best["val_b_passed"] / best["val_b_n"]
    write_json(ROOT / "results/s2_search.json", {
        "conditions": {"mode": llm.mode, "model": llm.model, "seed": llm.params["seed"], "k": len(rows),
                       "note": "Mỗi ứng viên chỉ nối câu vào system_prompt.md của v0; chạy trong bản sao workspace."},
        "baseline_v0": {"val": f"{passed(baseline['val'])}/{len(baseline['val'])}",
                        "val_b": f"{passed(baseline['val_b'])}/{len(baseline['val_b'])}"},
        "candidates": rows, "selection_rule": RULE, "selected": best["name"],
        "selected_val": f"{best['val_passed']}/{best['val_n']}",
        "selected_val_b": f"{best['val_b_passed']}/{best['val_b_n']}",
        "optimism_pp": round(100 * (val_rate - val_b_rate), 2),
        "simulation": {**sim, "candidates": 5, "tasks": 40,
                       "expected_optimism_pp": round(100 * (sim["mean_best"] - sim["true_rate"]), 2)},
    })
    print(f"chọn {best['name']}: val {best['val_passed']}/{best['val_n']}, val_b {best['val_b_passed']}/{best['val_b_n']}")


if __name__ == "__main__":
    main()
