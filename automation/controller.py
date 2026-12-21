#!/usr/bin/env python3
"""8 / 8 / 8 GitHub Actions arrival controller (stdlib-only).

Runs one isolated artist arrival for the current open slot, validates and
applies the returned JSON action through engine.py, and prints a JSON result
manifest for the workflow's atomic Git commit step.
"""
from __future__ import annotations
import argparse
import base64
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request


class BlockerError(RuntimeError):
    """Operational/auth blocker that should fail the run without committing."""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def run_engine(repo_root: Path, *args: str) -> dict:
    proc = subprocess.run(
        [sys.executable, str(repo_root / "engine.py"), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip() or f"exit {proc.returncode}"
        raise RuntimeError(f"engine.py {' '.join(args[:1])} failed: {detail}")
    return json.loads(proc.stdout)


def strip_schema_identifiers(schema_text: str) -> str:
    data = json.loads(schema_text)
    data.pop("$id", None)
    return json.dumps(data, indent=2)


def build_artist_prompt(channel: str, charter_text: str, stripped_schema: str, image_ref: str | None = None) -> str:
    parts = []
    if image_ref is not None:
        parts.append(f"Inspect {image_ref} as the current canvas image. Use no other files or tools.")
    parts.append(f"Assigned channel: {channel}")
    parts.append("---\n" + charter_text.strip() + "\n---")
    parts.append("Action schema:\n" + stripped_schema.strip())
    parts.append("Return ONLY one raw JSON object matching the schema, with no prose and no markdown fences.")
    return "\n\n".join(parts)


def parse_artist_json(raw_text: str) -> dict:
    text = raw_text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if len(lines) >= 3 and lines[0].startswith("```") and lines[-1].strip() == "```":
            text = "\n".join(lines[1:-1]).strip()
    parsed = json.loads(text)
    if not isinstance(parsed, dict):
        raise ValueError("artist response must be a JSON object")
    return parsed


def invoke_openai_compatible(image_path: Path, prompt: str, api_url: str, api_key: str, model: str) -> tuple[str, str]:
    image_b64 = base64.b64encode(image_path.read_bytes()).decode("ascii")
    payload = {
        "model": model,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a single visual arrival. View the supplied image and return ONLY "
                    "one raw JSON object matching the schema, with no explanation or markdown fences."
                ),
            },
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{image_b64}",
                            "detail": "high",
                        },
                    },
                ],
            },
        ],
        "temperature": 1.0,
        "max_tokens": 512,
    }
    req = urllib.request.Request(
        api_url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=180) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:500]
        if exc.code in (401, 403, 404):
            raise BlockerError(f"Vision API HTTP {exc.code}: {err_body}") from exc
        raise RuntimeError(f"Vision API HTTP {exc.code}: {err_body}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"Vision API network error: {exc.reason}") from exc

    choices = body.get("choices") or []
    if not choices:
        raise RuntimeError("Vision API returned no choices")
    content = choices[0].get("message", {}).get("content", "")
    if isinstance(content, list):
        content = "".join(part.get("text", "") for part in content if isinstance(part, dict))
    if not isinstance(content, str) or not content.strip():
        raise RuntimeError("Vision API returned empty content")
    response_model = body.get("model") or model
    return content.strip(), f"vision-api ({response_model})"


def invoke_copilot_cli(artist_dir: Path, prompt: str, model: str | None) -> tuple[str, str]:
    copilot_bin = shutil.which("copilot")
    if not copilot_bin:
        raise BlockerError("copilot CLI is not installed on PATH")

    cmd = [copilot_bin, "-p", prompt, "-s", "--no-ask-user", "--deny-tool=shell", "--deny-tool=write"]
    if model:
        cmd.extend(["--model", model])

    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(artist_dir / "home"),
        "TMPDIR": str(artist_dir),
    }
    Path(env["HOME"]).mkdir(parents=True, exist_ok=True)

    # Prefer explicit COPILOT_GITHUB_TOKEN if provided, else use built-in GITHUB_TOKEN.
    if os.environ.get("COPILOT_GITHUB_TOKEN"):
        env["COPILOT_GITHUB_TOKEN"] = os.environ["COPILOT_GITHUB_TOKEN"]
        auth_label = "COPILOT_GITHUB_TOKEN"
    elif os.environ.get("GITHUB_TOKEN"):
        env["GITHUB_TOKEN"] = os.environ["GITHUB_TOKEN"]
        auth_label = "GITHUB_TOKEN"
    else:
        raise BlockerError("Neither COPILOT_GITHUB_TOKEN nor GITHUB_TOKEN is set")

    proc = subprocess.run(
        cmd,
        cwd=str(artist_dir),
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )
    if proc.returncode != 0:
        stderr = (proc.stderr or proc.stdout or "").strip()[:800]
        lower = stderr.lower()
        if any(tok in lower for tok in ("unauthorized", "401", "403", "forbidden", "authentication", "not logged in", "token", "copilot-requests", "subscription", "permission")):
            raise BlockerError(f"Copilot CLI auth/permission error ({auth_label}): {stderr}")
        raise RuntimeError(f"Copilot CLI exited {proc.returncode}: {stderr}")

    output = proc.stdout.strip()
    if not output:
        raise RuntimeError("Copilot CLI returned empty output")
    model_note = f", model={model}" if model else ""
    return output, f"GitHub Copilot CLI ({auth_label}{model_note})"


def select_backend() -> tuple[str, dict]:
    forced = (os.environ.get("ARTIST_BACKEND") or "").strip().lower()
    api_key = os.environ.get("ARTIST_API_KEY") or ""
    hf_token = os.environ.get("HF_TOKEN") or ""
    api_url = (os.environ.get("ARTIST_API_URL") or "").strip()
    model = (os.environ.get("ARTIST_MODEL") or "").strip()

    if forced == "copilot":
        return "copilot", {"model": model or None}
    if forced == "openai":
        key = api_key or hf_token
        if not key:
            raise BlockerError("ARTIST_BACKEND=openai requires ARTIST_API_KEY or HF_TOKEN")
        url = api_url or ("https://router.huggingface.co/v1/chat/completions" if hf_token and not api_key else "https://api.openai.com/v1/chat/completions")
        mdl = model or ("Qwen/Qwen2.5-VL-72B-Instruct" if "huggingface.co" in url else "gpt-4.1")
        return "openai", {"api_url": url, "api_key": key, "model": mdl}

    if api_key:
        url = api_url or "https://api.openai.com/v1/chat/completions"
        mdl = model or "gpt-4.1"
        return "openai", {"api_url": url, "api_key": api_key, "model": mdl}
    if hf_token:
        url = api_url or "https://router.huggingface.co/v1/chat/completions"
        mdl = model or "Qwen/Qwen2.5-VL-72B-Instruct"
        return "openai", {"api_url": url, "api_key": hf_token, "model": mdl}
    return "copilot", {"model": model or None}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default=".", help="Repository root containing engine.py and state/canvas.json")
    parser.add_argument("--dry-run", action="store_true", help="Invoke and validate artist in a temp copy without mutating --root")
    parser.add_argument("--run-id", default="", help="Optional workflow run identifier for provenance")
    args = parser.parse_args(argv)

    repo_root = Path(args.root).resolve()
    now_start = utc_now_iso()

    # Work on a clean temp copy during dry-run so repo_root is untouched.
    with tempfile.TemporaryDirectory(prefix="888_ctrl_") as tmp:
        tmp_path = Path(tmp)
        artist_dir = tmp_path / "artist"
        artist_dir.mkdir(parents=True, exist_ok=True)

        if args.dry_run:
            work_root = tmp_path / "repo_copy"
            (work_root / "state").mkdir(parents=True, exist_ok=True)
            shutil.copy2(repo_root / "engine.py", work_root / "engine.py")
            shutil.copy2(repo_root / "state/canvas.json", work_root / "state/canvas.json")
        else:
            work_root = repo_root

        run_engine(work_root, "materialize", "--root", str(work_root))
        info = run_engine(work_root, "inspect", "--root", str(work_root), "--now", now_start)

        if not args.dry_run and not info["eligible"]:
            result = {
                "outcome": "skipped_ineligible",
                "slot": info["slot"],
                "last_slot": info["last_slot"],
                "channel": info["channel"],
                "deadline": info["deadline"],
                "observed_at": now_start,
            }
            print(json.dumps(result, sort_keys=True))
            return 0

        # For dry-run when current slot is already finalized, simulate the next slot's channel
        # without mutating the repository.
        sim_slot = info["slot"] if info["eligible"] else info["last_slot"] + 1
        channels = ("red", "green", "blue")
        channel = channels[(sim_slot % 24) // 8]

        canvas_copy = artist_dir / "canvas.png"
        shutil.copy2(work_root / "state/current.png", canvas_copy)

        charter_text = (repo_root / "artist/CHARTER.md").read_text(encoding="utf-8")
        schema_text = (repo_root / "artist/action.schema.json").read_text(encoding="utf-8")
        stripped_schema = strip_schema_identifiers(schema_text)

        backend, cfg = select_backend()
        image_ref = "@canvas.png" if backend == "copilot" else None
        prompt = build_artist_prompt(channel, charter_text, stripped_schema, image_ref=image_ref)

        run_suffix = f"; run {args.run_id}" if args.run_id else ""
        try:
            if backend == "openai":
                raw_response, backend_label = invoke_openai_compatible(
                    canvas_copy, prompt, cfg["api_url"], cfg["api_key"], cfg["model"]
                )
            else:
                raw_response, backend_label = invoke_copilot_cli(artist_dir, prompt, cfg["model"])
        except BlockerError as exc:
            print(json.dumps({"outcome": "blocked", "error": str(exc)}), file=sys.stderr)
            return 3
        except Exception as exc:
            if args.dry_run:
                print(json.dumps({"outcome": "artist_error", "error": str(exc)}), file=sys.stderr)
                return 2
            now_fault = utc_now_iso()
            provenance = f"GitHub Actions hourly controller{run_suffix}; backend={backend}"
            applied = run_engine(
                work_root,
                "fault",
                "--root", str(work_root),
                "--slot", str(info["slot"]),
                "--base-hash", info["base_hash"],
                "--now", now_fault,
                "--provenance", provenance,
                "--reason", "artist_unavailable",
            )
            result = {
                "outcome": "applied",
                "commit_message": f"turn {info['slot']:06d} / {info['channel']} / fault",
                "deadline": info["deadline"],
                "detail": str(exc)[:300],
                **applied,
            }
            print(json.dumps(result, sort_keys=True))
            return 0

        try:
            action = parse_artist_json(raw_response)
        except Exception as exc:
            if args.dry_run:
                print(json.dumps({"outcome": "invalid_action", "error": str(exc), "raw": raw_response[:400]}), file=sys.stderr)
                return 2
            now_fault = utc_now_iso()
            provenance = f"GitHub Actions hourly controller{run_suffix}; isolated visual artist via {backend_label}"
            applied = run_engine(
                work_root,
                "fault",
                "--root", str(work_root),
                "--slot", str(info["slot"]),
                "--base-hash", info["base_hash"],
                "--now", now_fault,
                "--provenance", provenance,
                "--reason", "invalid_action",
            )
            result = {
                "outcome": "applied",
                "commit_message": f"turn {info['slot']:06d} / {info['channel']} / fault",
                "deadline": info["deadline"],
                "detail": f"invalid_action: {exc}"[:300],
                **applied,
            }
            print(json.dumps(result, sort_keys=True))
            return 0

        if args.dry_run:
            # Validate action against engine.py's validator and renderer without requiring slot eligibility.
            import importlib.util
            spec = importlib.util.spec_from_file_location("engine", work_root / "engine.py")
            eng = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(eng)
            _, pixels = eng.load_state(work_root)
            _, stats = eng.render(pixels, action, channel)
            result = {
                "outcome": "dry_run_valid",
                "simulated_slot": sim_slot,
                "channel": channel,
                "backend": backend_label,
                "action": action,
                **stats,
            }
            print(json.dumps(result, sort_keys=True))
            return 0

        now_apply = utc_now_iso()
        if parse_iso(now_apply) >= parse_iso(info["deadline"]):
            result = {
                "outcome": "expired_before_apply",
                "slot": info["slot"],
                "deadline": info["deadline"],
                "observed_at": now_apply,
            }
            print(json.dumps(result, sort_keys=True))
            return 0

        action_file = tmp_path / "action.json"
        action_file.write_text(json.dumps(action), encoding="utf-8")
        provenance = f"GitHub Actions hourly controller{run_suffix}; isolated visual artist via {backend_label}"

        try:
            applied = run_engine(
                work_root,
                "apply",
                "--root", str(work_root),
                "--slot", str(info["slot"]),
                "--base-hash", info["base_hash"],
                "--action", str(action_file),
                "--now", now_apply,
                "--provenance", provenance,
            )
        except Exception as exc:
            # Mechanical contract violation from artist output -> record invalid_action fault once.
            applied = run_engine(
                work_root,
                "fault",
                "--root", str(work_root),
                "--slot", str(info["slot"]),
                "--base-hash", info["base_hash"],
                "--now", utc_now_iso(),
                "--provenance", provenance,
                "--reason", "invalid_action",
            )
            result = {
                "outcome": "applied",
                "commit_message": f"turn {info['slot']:06d} / {info['channel']} / fault",
                "deadline": info["deadline"],
                "detail": str(exc)[:300],
                **applied,
            }
            print(json.dumps(result, sort_keys=True))
            return 0

        result = {
            "outcome": "applied",
            "commit_message": f"turn {applied['slot']:06d} / {applied['channel']} / {applied['status']}",
            "deadline": info["deadline"],
            "backend": backend_label,
            **applied,
        }
        print(json.dumps(result, sort_keys=True))
        return 0


if __name__ == "__main__":
    sys.exit(main())
