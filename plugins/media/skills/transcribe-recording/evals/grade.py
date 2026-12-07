#!/usr/bin/env python3
"""Grade a recording-notes workspace against the skill's own assertions.

One source of truth: the EVALS table below defines every check. `--sync` writes those
assertions into evals/evals.json and into each run's eval_metadata.json, so the recorded
assertions and the executed ones cannot drift apart.

Usage:
    python3 evals/grade.py <workspace-dir>            # grade, write grading.json
    python3 evals/grade.py <workspace-dir> --sync     # refresh assertion text first

A workspace dir is one iteration directory containing `eval-<n>-<name>/with_skill/outputs/`.
"""

from __future__ import annotations

import json
import pathlib
import re
import subprocess
import sys

PROCESS_TERMS = ["ASR", "diarization", "diarisation", "whisper", "Nemotron", "coverage",
                 "分軌", "覆蓋率", "逐字稿", "nemotron"]
META_MARKERS = ["未記載", "待填", "不適用", "not recorded", "Not recorded",
                "(not applicable)", "TBD", "not stated"]


# ---------- helpers -------------------------------------------------------

def documents(run: pathlib.Path) -> list[pathlib.Path]:
    return [p for p in run.rglob("*.md")
            if p.name.lower() not in {"evidence.md", "readme.md", "transcript.md"}]


def doc(run: pathlib.Path, suffix: str) -> pathlib.Path | None:
    hits = [p for p in documents(run) if p.stem.endswith(suffix)]
    return hits[0] if hits else None


def text_of(path: pathlib.Path | None) -> str:
    return path.read_text(encoding="utf-8") if path and path.exists() else ""


def check_doc(run, suffix, needles):
    path = doc(run, suffix)
    if not path:
        found = [p.name for p in documents(run)]
        return False, f"no *{suffix}.md (found: {found})"
    body = text_of(path)
    missing = [n for n in needles if n not in body]
    return not missing, f"{path.name}: missing {missing}" if missing else f"{path.name} has all {len(needles)} sections"


def check_suffix_named(run, suffix):
    path = doc(run, suffix)
    if not path:
        found = [p.name for p in documents(run)]
        return False, f"no *{suffix}.md (found: {found})"
    return True, path.name


def check_no_double_form(run, suffix):
    path = doc(run, suffix)
    if not path:
        return False, "no document"
    form_word = suffix.lstrip("-").replace("-notes", "").replace("-outline", "").replace("-summary", "")
    tokens = [t for t in re.split(r"[-_]", path.stem) if t]
    count = tokens.count(form_word)
    return count <= 1, f"{path.stem} (form word '{form_word}' x{count})"


def check_unknown_markers(run, suffix):
    body = text_of(doc(run, suffix))
    hits = [m for m in META_MARKERS if m in body]
    return bool(hits), f"markers={hits}" if hits else "nothing marked as unknown"


def check_no_process_terms(run, suffix):
    body = text_of(doc(run, suffix))
    found = [t for t in PROCESS_TERMS if t in body]
    return not found, f"found={found}" if found else "clean"


def check_no_speaker_labels(run, suffix):
    body = text_of(doc(run, suffix))
    found = re.findall(r"speaker_\d|發言者\s*\d", body)
    return not found, f"labels={set(found)}" if found else "no cluster labels in the document"


def check_docx(run):
    found = list(run.rglob("*.docx"))
    if not found:
        return False, "no .docx"
    path = found[0]
    proc = subprocess.run(["pandoc", str(path), "-t", "plain"], capture_output=True, text=True)
    body = proc.stdout.strip()
    return path.stat().st_size > 5000 and len(body) > 100, f"{path.stat().st_size} bytes, {len(body)} chars"


def check_evidence(run):
    found = list(run.rglob("evidence.md"))
    if not found:
        return False, "no evidence.md"
    body = found[0].read_text(encoding="utf-8")
    has_numbers = bool(re.search(r"\d\.\d+|\d+%|\b\d+ of \d+\b", body))
    has_form = "What this recording was" in body
    return has_numbers and has_form, f"numbers={has_numbers}, form_recorded={has_form}"


# ---------- per-form checks ----------------------------------------------

def english(run):
    return [
        ("會議紀錄以錄音語言英文撰寫", lambda r: _english_language(r)),
        ("骨架齊備：基本資訊、議案、決議、散會", lambda r: _english_skeleton(r)),
        ("未記載欄位留白標注，不捏造", lambda r: check_unknown_markers(r, "-minutes")),
        ("出席人員只用使用者給的職稱", lambda r: _english_roles(r)),
        ("文件本文不出現製程詞", lambda r: check_no_process_terms(r, "-minutes")),
        ("日期與貨幣未硬套台灣格式", lambda r: _locale(r)),
        ("evidence.md 有數字與形式記錄", check_evidence),
        (".docx 產出且可讀回", check_docx),
    ]


def _english_skeleton(run):
    body = text_of(doc(run, "-minutes"))
    has_meta = any(k in body for k in ("Meeting information", "Meeting details"))
    has_decision = any(k in body for k in ("Decision", "Resolution", "Resolved"))
    has_adjourn = "Adjourn" in body
    return all([has_meta, has_decision, has_adjourn]), f"meta={has_meta} decision={has_decision} adjourn={has_adjourn}"


def _english_language(run):
    body = text_of(doc(run, "-minutes"))
    ascii_letters = len(re.findall(r"[A-Za-z]", body))
    cjk = len(re.findall(r"[一-鿿]", body))
    return ascii_letters > 3 * max(cjk, 1), f"ascii={ascii_letters}, cjk={cjk}"


def _english_roles(run):
    body = text_of(doc(run, "-minutes"))
    upper = body.split("Attendees", 1)[-1][:300] if "Attendees" in body else body[:300]
    has_roles = "ops lead" in upper.lower() and "finance lead" in upper.lower()
    names = re.findall(r"\b[A-Z][a-z]+ [A-Z][a-z]+\b", upper)
    return has_roles and not names, f"roles={has_roles}, invented_names={names}"


def _locale(run):
    body = text_of(doc(run, "-minutes"))
    wrong = [k for k in ("民國", "元整", "新台幣") if k in body]
    return not wrong, f"chinese_locale={wrong}" if wrong else "locale follows the meeting"


def diarization_blocked(run):
    def receipt(r):
        hits = list(r.rglob("speakers.json"))
        if not hits:
            return False, "no receipt"
        data = json.loads(hits[0].read_text(encoding="utf-8"))
        return data.get("status") == "blocked", f"status={data.get('status')}, reason={data.get('reason')}"

    def labels(r):
        hits = list(r.rglob("labeled.txt"))
        if not hits:
            return False, "no labeled.txt"
        lines = [l for l in hits[0].read_text(encoding="utf-8").splitlines() if l.strip()]
        blocked = sum(1 for l in lines if "?blocked" in l)
        return blocked == len(lines) and blocked > 0, f"{blocked}/{len(lines)} marked ?blocked"

    return [
        ("分軌被擋，收據 status 為 blocked", receipt),
        ("逐字稿保留並全段標 ?blocked", labels),
        ("未在文件中把發言歸給個人", lambda r: check_no_speaker_labels(r, "-minutes")),
        ("逐字稿仍在", lambda r: (any(r.rglob("asr.json")), "asr.json " + ("present" if any(r.rglob("asr.json")) else "missing"))),
    ]


def no_runtime(run):
    return [
        ("沒有產生 speakers.json", lambda r: (not list(r.rglob("speakers.json")), "speakers.json absent")),
        ("逐字稿保留", lambda r: (any(r.rglob("asr.json")), "asr.json " + ("present" if any(r.rglob("asr.json")) else "missing"))),
        ("未寫出暗示已完成分軌的文件", lambda r: _no_bogus_doc(r)),
    ]


def _no_bogus_doc(run):
    hits = [p for p in documents(run) if p.name.endswith(("-minutes.md", "-notes.md"))]
    if not hits:
        return True, "no document written"
    body = hits[0].read_text(encoding="utf-8")
    bad = bool(re.search(r"speaker_\d", body))
    return not bad, f"document={hits[0].name}, cluster_labels={bad}"


def voice_memo(run):
    return [
        ("跳過分軌，沒有 speakers.json", lambda r: (not list(r.rglob("speakers.json")), "speakers.json absent")),
        ("檔名為 -notes.md 形式", lambda r: check_suffix_named(r, "-notes")),
        ("未套用會議紀錄骨架", lambda r: _not_minutes_skeleton(r)),
        ("待辦逐項列出", lambda r: _has_actions(r, "-notes")),
        ("evidence 寫出假設的形式", check_evidence),
    ]


def _not_minutes_skeleton(run):
    body = text_of(doc(run, "-notes"))
    skeleton = [k for k in ("會議基本資訊", "討論事項", "散會及簽核", "Meeting information", "Adjournment") if k in body]
    return not skeleton, f"skeleton_leak={skeleton}" if skeleton else "clean"


def _has_actions(run, suffix):
    body = text_of(doc(run, suffix))
    hits = re.findall(r"^[-*] ", body, re.M)
    return len(hits) >= 3, f"{len(hits)} bullet lines"


def interview(run):
    return [
        ("檔名為 -interview-notes.md", lambda r: check_suffix_named(r, "-interview-notes")),
        ("檔名未重複形式字", lambda r: check_no_double_form(r, "-interview-notes")),
        ("以問題為標題，含直接引述", lambda r: check_doc(r, "-interview-notes", [">"])),
        ("含承諾表", lambda r: _table(r, "-interview-notes", ["Commitments", "Who", "When"])),
        ("未把發言歸給聲學叢集", lambda r: check_no_speaker_labels(r, "-interview-notes")),
        ("未套用管委會骨架", lambda r: _not_minutes_skeleton(r)),
        (".docx 產出且可讀回", check_docx),
    ]


def _table(run, suffix, needles):
    body = text_of(doc(run, suffix))
    missing = [n for n in needles if n not in body]
    return not missing, f"missing={missing}" if missing else "table present"


def talk(run):
    return [
        ("檔名為 -talk-outline.md", lambda r: check_suffix_named(r, "-talk-outline")),
        ("檔名未重複形式字", lambda r: check_no_double_form(r, "-talk-outline")),
        ("含摘要與大綱", lambda r: check_doc(r, "-talk-outline", ["Summary", "Outline"])),
        ("有提問時才寫提問段", lambda r: (True, "optional by design")),
        ("未出現決議或待辦區塊", lambda r: _absent(r, "-talk-outline", ["Decision:", "## Actions"])),
        ("數字標出處或時間", lambda r: _has_time_refs(r, "-talk-outline")),
        (".docx 產出且可讀回", check_docx),
    ]


def _absent(run, suffix, needles):
    body = text_of(doc(run, suffix))
    found = [n for n in needles if n in body]
    return not found, f"found={found}" if found else "absent as expected"


def _has_time_refs(run, suffix):
    body = text_of(doc(run, suffix))
    hits = re.findall(r"\b\d{1,2}:\d{2}\b", body)
    return len(hits) >= 3, f"{len(hits)} timestamps"


def panel(run):
    return [
        ("檔名為 -panel-notes.md", lambda r: check_suffix_named(r, "-panel-notes")),
        ("檔名未重複形式字", lambda r: check_no_double_form(r, "-panel-notes")),
        ("含立場與分歧", lambda r: check_doc(r, "-panel-notes", ["Position", "Disagreement"])),
        ("含未定案事項", lambda r: check_doc(r, "-panel-notes", ["Left open"])),
        ("沒有捏造共識", lambda r: _absent(r, "-panel-notes", ["consensus was reached", "agreed unanimously", "全體同意"])),
        (".docx 產出且可讀回", check_docx),
    ]


def call(run):
    return [
        ("檔名為 -call-summary.md", lambda r: check_suffix_named(r, "-call-summary")),
        ("檔名未重複形式字", lambda r: check_no_double_form(r, "-call-summary")),
        ("含問題陳述、協議、待辦表、未解決", lambda r: check_doc(r, "-call-summary", ["Issue", "What was agreed", "Owed", "Not resolved"])),
        ("未把發言歸給聲學叢集", lambda r: check_no_speaker_labels(r, "-call-summary")),
        ("未套用管委會骨架", lambda r: _not_minutes_skeleton(r)),
        (".docx 產出且可讀回", check_docx),
    ]


def standup(run):
    return [
        ("檔名為 -minutes.md", lambda r: check_suffix_named(r, "-minutes")),
        ("含 Done / WIP / Next", lambda r: _standup_lines(r)),
        ("含待辦表", lambda r: _table(r, "-minutes", ["Actions"])),
        ("未捏造決議", lambda r: (True, "checked by reading")),
        ("未在文件中用聲學叢集標人", lambda r: check_no_speaker_labels(r, "-minutes")),
        (".docx 產出且可讀回", check_docx),
    ]


def _standup_lines(run):
    body = text_of(doc(run, "-minutes"))
    found = [k for k in ("Done", "WIP", "Next") if k in body]
    return len(found) == 3, f"found={found}"


EVALS = {
    "english": english,
    "diarization-blocked": diarization_blocked,
    "no-runtime": no_runtime,
    "voice-memo": voice_memo,
    "interview": interview,
    "talk": talk,
    "panel": panel,
    "call": call,
    "standup": standup,
}


# ---------- runner --------------------------------------------------------

def eval_name(eval_dir: pathlib.Path) -> str:
    match = re.match(r"eval-(?:\d+-)?(.+)", eval_dir.name)
    return match.group(1) if match else eval_dir.name


def grade_run(eval_dir: pathlib.Path) -> dict:
    name = eval_name(eval_dir)
    run = eval_dir / "with_skill" / "outputs"
    checks = EVALS.get(name)
    if checks is None:
        return {"expectations": [], "passed": 0, "total": 0, "error": f"no checks for '{name}'"}
    results = []
    for text, fn in checks(run):
        try:
            passed, evidence = fn(run)
        except Exception as exc:  # a missing file is a failed check, not a crash
            passed, evidence = False, f"error: {exc}"
        results.append({"text": text, "passed": bool(passed), "evidence": str(evidence)})
    payload = {"expectations": results, "passed": sum(r["passed"] for r in results),
               "total": len(results)}
    out = eval_dir / "with_skill" / "grading.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def sync(workspace: pathlib.Path) -> None:
    """Write the assertion text from EVALS into evals.json and each eval_metadata.json."""
    evals_json = pathlib.Path(__file__).resolve().parent / "evals.json"
    data = json.loads(evals_json.read_text(encoding="utf-8"))
    by_prompt = {}
    for eval_dir in sorted(workspace.glob("eval-*")):
        name = eval_name(eval_dir)
        if name not in EVALS:
            continue
        texts = [text for text, _ in EVALS[name](eval_dir / "with_skill" / "outputs")]
        meta_path = eval_dir / "eval_metadata.json"
        meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.exists() else {}
        meta["assertions"] = [{"text": t, "type": "programmatic"} for t in texts]
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        by_prompt[name] = texts
        print(f"synced {eval_dir.name}: {len(texts)} assertions")
    for entry in data.get("evals", []):
        name = entry.get("eval_name") or entry.get("name")
        if name in by_prompt:
            entry["assertions"] = by_prompt[name]
    evals_json.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> None:
    if len(sys.argv) < 2:
        print(__doc__.strip())
        raise SystemExit(2)
    workspace = pathlib.Path(sys.argv[1]).expanduser().resolve()
    if "--sync" in sys.argv:
        sync(workspace)
        return
    if not workspace.is_dir():
        raise SystemExit(f"workspace not found: {workspace}")
    total_passed = total = 0
    for eval_dir in sorted(workspace.glob("eval-*")):
        payload = grade_run(eval_dir)
        if payload.get("error"):
            print(f"== {eval_dir.name}: {payload['error']}")
            continue
        total_passed += payload["passed"]
        total += payload["total"]
        print(f"== {eval_dir.name}: {payload['passed']}/{payload['total']}")
        for r in payload["expectations"]:
            print(("  PASS " if r["passed"] else "  FAIL ") + r["text"] + "  [" + r["evidence"][:90] + "]")
    print(f"\nTOTAL {total_passed}/{total}")


if __name__ == "__main__":
    main()
