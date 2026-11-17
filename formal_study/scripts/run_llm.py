"""Formal-study LLM annotation runner (one Messages API call per sampled event).

* Fixed settings: model, adaptive thinking, effort, structured JSON output (schema v2),
  frozen instructions v2 as the system prompt, the per-event input as the user message.
* Every attempt is logged (request settings, input/instruction hashes, request id, usage,
  stop reason, raw output text, error). Valid records go to outputs/<input_name>.json.
* Resume: inputs with a valid output are skipped. Invalid output or a refusal is retried
  once with the same request; then the event goes to the failure list. Outputs are never
  edited by hand.
* Blind: the console shows counts only, never labels.
* The API key is read from a file and never written anywhere.

Usage (from SOEN6221/):
  formal_study/.venv/Scripts/python.exe -I formal_study/scripts/run_llm.py --key-file <path> [--workers 4] [--limit N]
"""
import argparse
import csv
import hashlib
import json
import os
import platform
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone

import anthropic

FS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # SOEN6221/formal_study
ANCHOR = os.path.join(os.path.dirname(FS), "anchor_study")          # archived evidence and freeze_v1
SCRIPT = os.path.abspath(__file__)
os.chdir(ANCHOR)  # evidence paths in the Anchor manifests are relative to anchor_study/

MODEL = "claude-haiku-5-5"
EFFORT = "high"
MAX_TOKENS = 32000
INSTRUCTIONS = "freeze_v1/prompts/annotation_instructions_v2.md"
SCHEMA = "freeze_v1/prompts/output_schema_v2.json"
INPUTS = os.path.join(FS, "inputs")
TYPES = {"TOOL", "WORKFLOW", "RUNTIME_PROMPT"}
LOCK = threading.Lock()


def now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def sha(b):
    return hashlib.sha256(b).hexdigest()


def api_schema(schema):
    """Schema sent to the API: drop annotations and 'pattern' (checked locally instead)."""
    s = json.loads(json.dumps(schema))
    s.pop("$schema", None)
    s.pop("title", None)
    for p in s["properties"].values():
        p.pop("pattern", None)
    return s


def validate(rec, event_id, cand, schema):
    errs = []
    if not isinstance(rec, dict):
        return ["not an object"]
    for k in schema["required"]:
        if k not in rec:
            errs.append(f"missing {k}")
    for k in rec:
        if k not in schema["properties"]:
            errs.append(f"extra field {k}")
    if errs:
        return errs
    for k, p in schema["properties"].items():
        v = rec[k]
        if not isinstance(v, str):
            errs.append(f"{k} not a string")
        elif "enum" in p and v not in p["enum"]:
            errs.append(f"{k} value not allowed")
    if errs:
        return errs
    if rec["event_id"] != event_id:
        errs.append("event_id not echoed")
    if rec["candidate_harness_type"] != cand:
        errs.append("candidate type not echoed")
    others = [t for t in rec["other_harness_types"].split(";") if t]
    if any(t not in TYPES for t in others) or len(others) != len(set(others)):
        errs.append("other_harness_types malformed")
    if cand in others:
        errs.append("candidate listed in other types")
    bc, c = rec["behavior_changed"], rec["test_correspondence"]
    ops = [rec["test_added"], rec["test_modified"], rec["test_removed"]]
    if bc in ("NO", "AMBIGUOUS") and (rec["reviewed_harness_type"] or c != "NA" or any(ops) or rec["test_evidence"]):
        errs.append("behavior NO/AMBIGUOUS dependency rule")
    if bc == "YES" and (rec["reviewed_harness_type"] != cand or c == "NA"):
        errs.append("behavior YES dependency rule")
    if c == "YES" and ("YES" not in ops or "" in ops):
        errs.append("correspondence YES needs operations")
    if c in ("NO", "AMBIGUOUS") and any(ops):
        errs.append("operations with correspondence NO/AMBIGUOUS")
    return errs


def call_once(client, system, schema_api, user_text):
    with client.messages.stream(
        model=MODEL,
        max_tokens=MAX_TOKENS,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        thinking={"type": "adaptive"},
        output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": schema_api}},
        messages=[{"role": "user", "content": user_text}],
    ) as stream:
        return stream.get_final_message()


def process(client, row, ctx):
    name, event_id, cand = row["input_name"], row["event_id"], row["candidate_harness_type"]
    out_path = os.path.join(ctx["run"], "outputs", name + ".json")
    user_bytes = open(os.path.join(INPUTS, name + ".md"), "rb").read()
    if sha(user_bytes) != row["input_sha256"]:
        return name, "FAILED", "input hash mismatch", None
    user_text = user_bytes.decode("utf-8")
    last = None
    for attempt in (1, 2):
        log = {"input_name": name, "event_id": event_id, "attempt": attempt, "started_at_utc": now(),
               "model": MODEL, "effort": EFFORT, "max_tokens": MAX_TOKENS, "thinking": "adaptive",
               "input_sha256": row["input_sha256"], "instructions_sha256": ctx["instr_sha"], "schema_sha256": ctx["schema_sha"]}
        status, rec = None, None
        try:
            msg = call_once(client, ctx["system"], ctx["schema_api"], user_text)
            text = "".join(b.text for b in msg.content if b.type == "text")
            log.update({"request_id": getattr(msg, "_request_id", None), "message_id": msg.id, "model_served": msg.model,
                        "stop_reason": msg.stop_reason, "usage": msg.usage.to_dict() if msg.usage else None, "raw_text": text})
            if msg.stop_reason == "refusal":
                sd = getattr(msg, "stop_details", None)
                log["stop_details"] = sd.to_dict() if sd else None
                status, last = "REFUSAL", "refusal"
            elif msg.stop_reason != "end_turn":
                status, last = "BAD_STOP", f"stop_reason {msg.stop_reason}"
            else:
                try:
                    rec = json.loads(text)
                    errs = validate(rec, event_id, cand, ctx["schema"])
                except json.JSONDecodeError as e:
                    errs = [f"invalid JSON: {e}"]
                if errs:
                    status, last = "INVALID", "; ".join(errs)
                    log["validation_errors"] = errs
                else:
                    status = "OK"
        except anthropic.BadRequestError as e:
            status, last = "BAD_REQUEST", str(e.message)[:500]
        except (anthropic.RateLimitError, anthropic.APIConnectionError, anthropic.InternalServerError, anthropic.APIStatusError) as e:
            status, last = "API_ERROR", f"{type(e).__name__}: {str(e)[:300]}"
        log.update({"finished_at_utc": now(), "status": status, "error": last if status != "OK" else None})
        with open(os.path.join(ctx["run"], "calls", f"{name}.attempt{attempt}.json"), "w", encoding="utf-8") as fh:
            json.dump(log, fh, ensure_ascii=False, indent=1)
        if status == "OK":
            tmp = out_path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(rec, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, out_path)
            return name, "OK", None, log.get("usage")
        if status == "BAD_REQUEST":
            break
        if status == "API_ERROR":
            time.sleep(30)
    return name, "FAILED", last, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--key-file", required=True)
    ap.add_argument("--run-id", default="formal-v1")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    run = os.path.join(FS, "runs", a.run_id)
    os.makedirs(os.path.join(run, "calls"), exist_ok=True)
    os.makedirs(os.path.join(run, "outputs"), exist_ok=True)
    schema = json.load(open(SCHEMA, encoding="utf-8"))
    system = open(INSTRUCTIONS, encoding="utf-8").read()
    ctx = {"run": run, "schema": schema, "schema_api": api_schema(schema), "system": system,
           "instr_sha": sha(open(INSTRUCTIONS, "rb").read()), "schema_sha": sha(open(SCHEMA, "rb").read())}
    rows = list(csv.DictReader(open(os.path.join(INPUTS, "_inputs_manifest.csv"), encoding="utf-8")))

    manifest_path = os.path.join(run, "run_manifest.json")
    settings = {"model": MODEL, "effort": EFFORT, "thinking": "adaptive", "max_tokens": MAX_TOKENS,
                "sampling_parameters": "not settable on this model (API default)", "structured_output": "output_config.format json_schema (schema v2 without 'pattern')",
                "system_prompt_caching": "ephemeral cache_control on system block", "fallbacks": "none (single model)",
                "instructions_file": INSTRUCTIONS, "instructions_sha256": ctx["instr_sha"], "schema_file": SCHEMA, "schema_sha256": ctx["schema_sha"],
                "inputs_manifest_sha256": sha(open(os.path.join(INPUTS, "_inputs_manifest.csv"), "rb").read()),
                "runner_sha256": sha(open(SCRIPT, "rb").read())}
    if os.path.exists(manifest_path):
        old = json.load(open(manifest_path, encoding="utf-8"))
        if old["settings"] != settings:
            sys.exit("Settings differ from the existing run manifest; use a new --run-id.")
        old.setdefault("sessions", []).append(now())
        json.dump(old, open(manifest_path, "w", encoding="utf-8"), indent=2)
    else:
        json.dump({"run_id": a.run_id, "created_at_utc": now(), "settings": settings, "sdk_version": anthropic.__version__,
                   "python": platform.python_version(), "n_inputs": len(rows), "sessions": [now()]},
                  open(manifest_path, "w", encoding="utf-8"), indent=2)

    todo = []
    for r in rows:
        p = os.path.join(run, "outputs", r["input_name"] + ".json")
        if os.path.exists(p):
            try:
                if not validate(json.load(open(p, encoding="utf-8")), r["event_id"], r["candidate_harness_type"], schema):
                    continue
            except json.JSONDecodeError:
                pass
        todo.append(r)
    if a.limit:
        todo = todo[: a.limit]
    print(f"{len(rows)} inputs; {len(rows) - len(todo) if not a.limit else 'n/a'} already done; running {len(todo)} with {a.workers} workers", flush=True)

    key = open(a.key_file, encoding="utf-8").read().strip()
    client = anthropic.Anthropic(api_key=key, max_retries=6, timeout=anthropic.Timeout(900.0, connect=30.0))
    del key
    counts, usage = {"OK": 0, "FAILED": 0}, {"input_tokens": 0, "output_tokens": 0, "cache_read_input_tokens": 0, "cache_creation_input_tokens": 0}
    status_path = os.path.join(run, "status.csv")
    new_file = not os.path.exists(status_path)
    with open(status_path, "a", newline="", encoding="utf-8") as sf:
        w = csv.writer(sf)
        if new_file:
            w.writerow(["finished_at_utc", "input_name", "status", "error"])
        with ThreadPoolExecutor(max_workers=a.workers) as ex:
            futs = [ex.submit(process, client, r, ctx) for r in todo]
            for i, f in enumerate(as_completed(futs), start=1):
                name, st, err, u = f.result()
                with LOCK:
                    counts[st] += 1
                    for k in usage:
                        usage[k] += (u or {}).get(k) or 0
                    w.writerow([now(), name, st, err or ""])
                    sf.flush()
                    if i % 10 == 0 or i == len(futs):
                        print(f"[{now()[:19]}] {i}/{len(futs)} done; ok={counts['OK']} failed={counts['FAILED']}", flush=True)
    done = sum(1 for r in rows if os.path.exists(os.path.join(run, "outputs", r["input_name"] + ".json")))
    summary = {"finished_at_utc": now(), "session_counts": counts, "session_usage": usage, "outputs_present": done, "inputs": len(rows)}
    json.dump(summary, open(os.path.join(run, f"summary_{now()[:19].replace(':', '')}.json"), "w", encoding="utf-8"), indent=2)
    print(json.dumps(summary, indent=1))


if __name__ == "__main__":
    main()
