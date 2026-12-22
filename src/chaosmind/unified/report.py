"""Standardized report rendering (JSON + Markdown)."""

from __future__ import annotations

import json
import os
import uuid
from pathlib import Path


def _render_markdown(result: dict) -> str:
    lines = []
    lines.append("# INQORIS run report")
    lines.append("")
    lines.append("- Run ID: %s" % result["run_id"])
    lines.append("- Domain: %s" % result["domain"])
    lines.append("- Problem: %s" % result["problem"]["description"])
    lines.append("")
    lines.append("## Variables")
    for v in result["problem"]["variables"]:
        lines.append("- %s: [%s, %s] (%s)" % (v["name"], v["lower"], v["upper"], v["type"]))
    lines.append("")
    lines.append("## Objectives")
    for o in result["problem"]["objectives"]:
        lines.append("- %s (%s)" % (o["name"], o["direction"]))
    lines.append("")
    lines.append("## Constraints")
    for c in result["problem"]["constraints"]:
        lines.append("- %s: %s" % (c["name"], c["description"]))
    lines.append("")
    lines.append("## Assumptions")
    for a in result["problem"]["assumptions"]:
        lines.append("- %s" % a)
    lines.append("")
    lines.append("## Experiments")
    lines.append("- Planned: %d" % result["experiments"]["n_planned"])
    lines.append("- Estimated cost: %s" % result["experiments"]["estimated_cost"])
    lines.append("")
    lines.append("## Evidence")
    lines.append("- Contradictions: %s" % (result["evidence"]["contradictions"] or "none"))
    lines.append("- Uncertainty: %s" % result["evidence"]["uncertainty"])
    lines.append("")
    lines.append("## Final")
    best = result["final"]["best"]
    if best:
        lines.append("- Best: %s (objective=%s, feasible=%s)" %
                     (best["candidate_id"], best["objective"], best["feasible"]))
    lines.append("- Abstain: %s" % result["final"]["abstain"])
    lines.append("- Reason: %s" % result["final"]["reason"])
    lines.append("")
    lines.append("## Limitations")
    for lim in result["limitations"]:
        lines.append("- %s" % lim)
    lines.append("")
    lines.append("Synthetic problems only. No real-world validation claimed.")
    return "\n".join(lines) + "\n"


def write_reports(result: dict, out_dir: str = "out") -> tuple[str, str]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rid = str(result["run_id"])
    json_text = json.dumps(result, indent=2, default=str)
    md_text = _render_markdown(result)

    for _ in range(1000):
        stem = rid
        json_path = out / f"{stem}.json"
        md_path = out / f"{stem}.md"
        if json_path.exists() or md_path.exists():
            stem = rid + "_" + uuid.uuid4().hex[:8]
            json_path = out / f"{stem}.json"
            md_path = out / f"{stem}.md"
            if json_path.exists() or md_path.exists():
                continue

        json_fd = -1
        md_fd = -1
        try:
            try:
                json_fd = os.open(str(json_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            except FileExistsError:
                continue
            try:
                md_fd = os.open(str(md_path), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
            except FileExistsError:
                os.close(json_fd)
                json_fd = -1
                try:
                    json_path.unlink()
                except FileNotFoundError:
                    pass
                continue
            with os.fdopen(json_fd, "w", encoding="utf-8") as stream:
                json_fd = -1
                stream.write(json_text)
                stream.flush()
                os.fsync(stream.fileno())
            with os.fdopen(md_fd, "w", encoding="utf-8") as stream:
                md_fd = -1
                stream.write(md_text)
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            for fd in (json_fd, md_fd):
                if fd != -1:
                    try:
                        os.close(fd)
                    except OSError:
                        pass
            for path in (json_path, md_path):
                try:
                    path.unlink()
                except FileNotFoundError:
                    pass
            raise
        return str(json_path), str(md_path)

    raise RuntimeError("could not find a unique report filename")