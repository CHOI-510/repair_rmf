"""Generate environment-separated evidence tables and SVG charts."""
import csv
import json
from collections import defaultdict
from html import escape
from pathlib import Path

from benchmark import stats

DIRECTION = {
    "successful_completion_s": -1, "success_rate": 1, "throughput_tasks_s": 1,
    "queue_s": -1, "cancel_to_terminal_s": -1, "cancel_to_stop_s": -1,
    "recovery_s": -1, "fault_detection_s": -1, "request_to_assignment_s": -1,
    "makespan_s": -1, "execution_s": -1, "distribution_stddev": -1,
}
CHARTS = ("successful_completion_s", "success_rate", "throughput_tasks_s", "queue_s",
          "makespan_s", "cancel_to_terminal_s", "cancel_to_stop_s", "recovery_s", "action_execution_s")


def display(value):
    return "N/A" if value is None else f"{value:.6g}"


def compare(group):
    result = []
    metrics = sorted({key for run in group for key in run["metrics"]})
    for key in metrics:
        values = defaultdict(list)
        timebases = set()
        for run in group:
            value = run["metrics"].get(key)
            if isinstance(value, dict):
                if value["mean"] is not None:
                    timebases.add(tuple(value["clock"]))
                value = value["mean"]
            if value is not None:
                values[run["metadata"]["backend"]].append(value)
        fsm, rmf = (stats(values[b] if len(timebases) <= 1 else []) for b in ("fsm", "rmf"))
        a, b = fsm["mean"], rmf["mean"]
        delta = b - a if a is not None and b is not None else None
        percentage = 100 * delta / a if delta is not None and a else None
        verdict = "미검증"
        if delta is not None:
            if key not in DIRECTION:
                verdict = "관측값"
            elif not delta:
                verdict = "동일"
            else:
                verdict = "RMF 지표 개선" if delta * DIRECTION[key] > 0 else "FSM 지표 우세"
        result.append(dict(metric=key, fsm=fsm, rmf=rmf, delta=delta,
                           percent=percentage, verdict=verdict))
    return result


def chart(path, title, rows, scale=None):
    width = 900
    height = 64 + 24 * len(rows)
    scale = scale or max([value for _, value in rows if value is not None] + [0]) or 1
    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">',
           '<rect width="100%" height="100%" fill="white"/>',
           f'<text x="15" y="23" font-family="sans-serif">{escape(title)}</text>']
    for index, (label, value) in enumerate(rows):
        y = 46 + index * 24
        svg.append(f'<text x="15" y="{y}" font-size="12">{escape(label)}</text>')
        if value is not None:
            svg.append(f'<rect x="390" y="{y-11}" width="{420*value/scale:.2f}" height="13" fill="#21768a"/>')
        svg.append(f'<text x="820" y="{y}" font-size="12">{display(value)}</text>')
    svg.append("</svg>")
    path.write_text("\n".join(svg))


def generate(runs, mode, out):
    allowed = {"fake_e2e", "isaac"} if mode == "measured" else {mode}
    excluded = sum(run["metadata"]["evidence_type"] not in allowed for run in runs)
    runs = [run for run in runs if run["metadata"]["evidence_type"] in allowed]
    groups = defaultdict(list)
    axes = ("evidence_type", "environment", "scenario_id", "source_sha", "config_id", "robot_count")
    for run in runs:
        key = tuple(run["metadata"][k] for k in axes) + (tuple(map(tuple, run["clocks"])), run["metadata"].get("measurement_stage", "preliminary"))
        groups[key].append(run)
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise ValueError(f"report output must be empty: {out}")
    comparisons = []
    lines = [f"# FSM/RMF Level 3 평가 · {mode.upper()}", "",
             f"포함 실행 {len(runs)}건. 현재 보고서 모드에서 제외된 실행 {excluded}건.",
             "표본은 지표가 측정된 실행 수이며 편차는 표본 표준편차다. 유의성 검정은 수행하지 않았다.",
             "", "## 구조, 기능 지원 및 검증 상태", "",
             (Path(__file__).parent / "ASSESSMENT.md").read_text(),
             "## 실행별 검증 상태", "",
             "| 실행 ID | 환경 | backend | 요청 | 성공 | 실패 | 취소 | timeout | 미종결 |",
             "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for run in sorted(runs, key=lambda item: item["metadata"]["run_id"]):
        meta = run["metadata"]
        values = (display(run["metrics"][field]) for field in
                  ("requests", "success", "failure", "canceled", "timeout", "unfinished"))
        lines.append(f'| {meta["run_id"]} | {meta["environment"]} | {meta["backend"]} | '
                     + " | ".join(values) + " |")
    lines += ["", "## 정량 평가", ""]
    if not groups:
        lines += ["선택한 증거 유형에서 사용할 실행 없음.", ""]
    scaling = defaultdict(list)
    for index, (key, group) in enumerate(sorted(groups.items()), 1):
        evidence, environment, scenario, source, config, robots, clocks, stage = key
        label = f"{evidence.upper()} {environment} {scenario} {robots} robots · {stage.upper()}"
        applicability = [run["metadata"]["run_id"] for run in group]
        lines += [f"### {label}", "", f"기준 {source} · 조건 {config} · 시계 {clocks}",
                  f"실행 ID {' / '.join(applicability)}", "",
                  "| 평가 항목 | FSM | RMF | 변화량 | 변화율 % | 표본 수 FSM/RMF | 검증 환경 | 판정 |",
                  "| --- | ---: | ---: | ---: | ---: | --- | --- | --- |"]
        compared = compare(group)
        for row in compared:
            metric, fsm, rmf = row["metric"], row["fsm"], row["rmf"]
            verdict = row["verdict"] if mode == "measured" else "파이프라인 예시" if mode != "historical" else "과거 기록"
            lines.append(f'| {metric} | {display(fsm["mean"])} | {display(rmf["mean"])} | '
                         f'{display(row["delta"])} | {display(row["percent"])} | {fsm["n"]}/{rmf["n"]} | '
                         f'{environment} | {verdict} |')
            comparisons.append(dict(group=index, **dict(zip(axes, key)), clocks=clocks, measurement_stage=stage,
                                    **{**row, "verdict": verdict}))
            if metric in CHARTS:
                chart(out / f"{index}-{metric}.svg", f"{label} {metric}",
                      [(b.upper(), row[b]["mean"]) for b in ("fsm", "rmf")],
                      1 if metric == "success_rate" else None)
            if metric in ("makespan_s", "throughput_tasks_s"):
                scaling[(evidence, environment, scenario, source, config, clocks, stage, metric)].extend(
                    (robots, b, row[b]["mean"], row[b]["n"]) for b in ("fsm", "rmf"))
        lines.append("")
        for run in group:
            for event in run["verifications"]:
                lines.append(f'- {event["backend"].upper()} · {event["check"]} · {event["status"]}')
        lines.append("")
        robot_rows = [(run["metadata"]["backend"], sequence, robot, metrics["tasks"])
                      for sequence, run in enumerate(group, 1) for robot, metrics in run["robots"].items()]
        chart(out / f"{index}-robots.svg", f"{label} assigned tasks",
              [(f"{b.upper()} run {i} {robot}", value) for b, i, robot, value in robot_rows])
        chart(out / f"{index}-traffic-wait.svg", f"{label} observed traffic wait (s)",
              [(f"{run['metadata']['backend'].upper()} run {i} {robot}", metrics["wait_duration"])
               for i, run in enumerate(group, 1) for robot, metrics in run["robots"].items()])
    for index, (key, points) in enumerate(sorted(scaling.items()), 1):
        evidence, environment, scenario, _, _, _, stage, metric = key
        if len({point[0] for point in points}) > 1:
            chart(out / f"scaling-{index}.svg", f"{evidence.upper()} {environment} {scenario} {metric} {stage.upper()}",
                  [(f"{robots} robots / {b.upper()} (n={n})", value)
                   for robots, b, value, n in sorted(points)])
    lines += ["## 시연 근거", "", "이 보고서와 동일 폴더의 CSV, JSON, SVG를 실행 ID와 함께 사용한다.",
              "실행별 JSON의 diagnostics, 작업 상태 집계와 관측 범위를 함께 확인한다.", ""]
    (out / "REPORT.md").write_text("\n".join(lines))
    (out / "metrics.json").write_text(json.dumps(dict(mode=mode, excluded=excluded, runs=runs,
                                                     comparisons=comparisons), indent=2))
    flat = []
    for row in comparisons:
        entry = {key: value for key, value in row.items() if key not in ("fsm", "rmf")}
        entry.update({f"{backend}_{key}": value for backend in ("fsm", "rmf") for key, value in row[backend].items()})
        flat.append(entry)
    with (out / "comparison.csv").open("w") as stream:
        fields = list(flat[0]) if flat else ["group", *axes, "metric", "delta", "percent", "verdict"]
        writer = csv.DictWriter(stream, fieldnames=fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(flat)
