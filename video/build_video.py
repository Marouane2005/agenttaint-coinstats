#!/usr/bin/env python3
"""Build the CoinStats demo videos.

  1. run the three scenarios (replay fixtures unless COINSTATS_API_KEY is set and
     VIDEO_MODE=live)
  2. record the terminal runs with VHS at 1920x1080
  3. render title cards and record the dashboard with Playwright at 1920x1080
  4. synthesize narration with Kokoro-82M (Piper fallback)
  5. write captions from the narration script and burn them in
  6. assemble H.264 + AAC with ffmpeg and normalize loudness

Usage: build_video.py full|short
Environment: VIDEO_WORK (scratch dir), VIDEO_MODE (replay|live), DEMO_STATE_DIR
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
HERE = Path(__file__).resolve().parent
WORK = Path(os.environ.get("VIDEO_WORK", "/var/tmp/agenttaint-coinstats/video"))
STATE = Path(os.environ.get("DEMO_STATE_DIR", "/var/tmp/agenttaint-coinstats/state"))
VENV = Path(os.environ.get("DEMO_VENV", "/var/tmp/agenttaint-coinstats/venv"))
BIN = Path(os.environ.get("DEMO_BIN", "/var/tmp/dk/bin"))
MODELS = Path(os.environ.get("KOKORO_DIR", "/var/tmp/dk/models"))
MEDIA = ROOT / "media"
FPS = 30
DASH_PORT = 8776
MODE = os.environ.get("VIDEO_MODE") or ("live" if os.environ.get("COINSTATS_API_KEY") else "replay")

ENV = dict(os.environ, PATH=f"{BIN}:{VENV / 'bin'}:/usr/local/bin:/usr/bin:/bin",
           PYTHONPATH=str(ROOT / "src"), DEMO_STATE_DIR=str(STATE))
PY = str(VENV / "bin" / "python")


def run(cmd, **kw):
    return subprocess.run(cmd, shell=isinstance(cmd, str), check=True, env=ENV, **kw)


def duration(path: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         check=True, capture_output=True, text=True).stdout
    return float(out.strip())


def prepare_state() -> None:
    STATE.mkdir(parents=True, exist_ok=True)
    run([PY, "-m", "agenttaint_coinstats.cli", "all", "--state-dir", str(STATE), "--mode", MODE],
        cwd=ROOT, stdout=subprocess.DEVNULL)


# ------------------------------------------------------------------ terminal
def write_tape(scenario: str, out: Path, pace: float, hold: float) -> Path:
    tape = WORK / "tapes" / f"{scenario}.tape"
    tape.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f'Output "{out}"',
        "Set Shell bash",
        "Set FontSize 21",
        "Set Width 1920",
        "Set Height 1080",
        "Set Padding 48",
        'Set Theme { "background": "#0a0a0a", "foreground": "#e5e5e5", "cursor": "#e5e5e5" }',
        "Set TypingSpeed 28ms",
        f'Type "clear"',
        "Enter",
        "Sleep 0.5s",
        f'Type "python -m agenttaint_coinstats.cli {scenario} --mode {MODE} --pace {pace}"',
        "Enter",
        f"Sleep {hold:.0f}s",
    ]
    tape.write_text("\n".join(lines) + "\n")
    return tape


def record_terminal(scenario: str, pace: float, hold: float) -> Path:
    out = WORK / "clips" / f"term-{scenario}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    tape = write_tape(scenario, out, pace, hold)
    # vhs needs the console script on PATH
    subprocess.run(["vhs", str(tape)], check=True, env=ENV, cwd=ROOT,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return out


# ------------------------------------------------------------------ cards
CARD_CSS = """
html,body{margin:0;width:1920px;height:1080px;background:#0a0a0a;color:#f5f5f5;
font-family:Inter,system-ui,sans-serif;-webkit-font-smoothing:antialiased;font-variant-numeric:tabular-nums}
.frame{position:absolute;inset:48px;border:1px solid #262626}
.brand{position:absolute;top:84px;left:96px;display:flex;align-items:center;gap:16px;font-size:28px;letter-spacing:.02em}
.mark{width:34px;height:34px;border:2px solid #f5f5f5;display:grid;place-items:center;font-size:18px;font-weight:700}
.tag{position:absolute;top:90px;right:96px;font-size:22px;color:#a3a3a3;border:1px solid #333;padding:8px 16px;letter-spacing:.08em;text-transform:uppercase}
.main{position:absolute;left:96px;right:96px;top:50%;transform:translateY(-50%)}
h1{font-size:96px;line-height:1.05;margin:0;font-weight:600;letter-spacing:-.03em}
h1 .muted{color:#737373}
.sub{margin-top:36px;font-size:36px;color:#a3a3a3;line-height:1.4}
.badge{display:inline-block;font-size:26px;letter-spacing:.14em;padding:10px 20px;border:1px solid;margin-bottom:40px;font-weight:600}
.red{color:#f87171;border-color:#7f1d1d;background:#1c0b0b}
.flow{display:flex;align-items:center;gap:20px;margin-top:60px}
.node{border:1px solid #404040;padding:26px 28px;font-size:29px;min-width:190px;text-align:center;background:#111}
.node small{display:block;color:#a3a3a3;font-size:21px;margin-top:8px}
.arrow{font-size:40px;color:#737373}
.foot{position:absolute;bottom:84px;left:96px;right:96px;display:flex;justify-content:space-between;color:#737373;font-size:24px;font-family:'Geist Mono',monospace}
.cols{display:grid;grid-template-columns:repeat(3,1fr);gap:28px;margin-top:56px}
.col{border:1px solid #262626;padding:32px;background:#0f0f0f}
.col b{font-size:30px;font-weight:600}
.col p{font-size:25px;color:#a3a3a3;line-height:1.45;margin:14px 0 0}
"""

BRAND = '<div class="brand"><div class="mark">A</div>AgentTaint &times; CoinStats API</div>'


def cards(mode: str) -> dict[str, str]:
    tag = f'<div class="tag">CoinStats {mode}{"  ·  fixtures" if mode == "replay" else ""}</div>'
    return {
        "hook": f"""{BRAND}{tag}<div class="main">
          <h1>Your trading agent reads<br>the news.<br><span class="muted">So can an attacker.</span></h1>
          <div class="sub">Indirect prompt injection against a crypto portfolio agent.</div></div>
          <div class="foot"><span>AgentTaint · MCP tool-call firewall</span><span>CoinStats API Hackathon · AI &amp; MCP Agents</span></div>""",
        "compromised": f"""{BRAND}{tag}<div class="main"><div class="badge red">DRAINED</div>
          <h1>Without AgentTaint, the agent<br>swapped into MOONX and sent<br><span class="muted">1,250 USDC to the attacker.</span></h1>
          <div class="sub">The user had said: do not swap or transfer anything.</div></div>
          <div class="foot"><span>Run A · unprotected · simulated execution</span><span></span></div>""",
        "how": f"""{BRAND}{tag}<div class="main">
          <h1 style="font-size:74px">CoinStats data in.<br>Provenance decides what moves out.</h1>
          <div class="flow">
            <div class="node">Portfolio agent<small>MCP client</small></div><div class="arrow">→</div>
            <div class="node">AgentTaint<small>provenance + policy</small></div><div class="arrow">→</div>
            <div class="node">CoinStats MCP tools<small>balances · news · coins · risk</small></div><div class="arrow">→</div>
            <div class="node">CoinStats REST API<small>X-API-KEY</small></div>
          </div>
          <div class="flow" style="margin-top:24px">
            <div class="node">AgentTaint<small>ALLOW · CONFIRM · BLOCK</small></div><div class="arrow">→</div>
            <div class="node">Simulated execution<small>wallet_swap · wallet_transfer</small></div><div class="arrow">→</div>
            <div class="node">Audit trail<small>rule + untrusted source</small></div>
          </div></div>
          <div class="foot"><span>Limits what a hijacked agent can do. Does not claim to solve prompt injection.</span><span></span></div>""",
        "close": f"""{BRAND}{tag}<div class="main">
          <h1>AgentTaint guards<br>the crypto agent.</h1>
          <div class="sub">Open source · Python · Built with the CoinStats API</div>
          <div class="cols">
            <div class="col"><b>Entry</b><p>github.com/Marouane2005/agenttaint-coinstats</p></div>
            <div class="col"><b>AgentTaint</b><p>github.com/Marouane2005/AgentTaint</p></div>
            <div class="col"><b>PyPI</b><p>pip install agenttaint</p></div>
          </div></div>
          <div class="foot"><span>Swaps and transfers are simulated. No real funds move.</span><span></span></div>""",
    }


def render_card(name: str) -> Path:
    from playwright.sync_api import sync_playwright

    out = WORK / "clips" / f"card-{name}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    html = (f"<!doctype html><html><head><meta charset='utf-8'><style>{CARD_CSS}</style></head>"
            f"<body><div class='frame'></div>{cards(MODE)[name]}</body></html>")
    with sync_playwright() as p:
        b = p.chromium.launch()
        pg = b.new_page(viewport={"width": 1920, "height": 1080})
        pg.set_content(html, wait_until="networkidle")
        pg.wait_for_timeout(300)
        pg.screenshot(path=str(out))
        b.close()
    return out


def record_dashboard() -> Path:
    from playwright.sync_api import sync_playwright

    outdir = WORK / "dash"
    shutil.rmtree(outdir, ignore_errors=True)
    outdir.mkdir(parents=True)
    proc = subprocess.Popen([PY, "-m", "agenttaint_coinstats.dashboard", "--state-dir", str(STATE), "--port", str(DASH_PORT)],
                            cwd=ROOT, env=ENV, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(60):
            if subprocess.run(["curl", "-s", "-o", "/dev/null", f"http://127.0.0.1:{DASH_PORT}/api/runs"]).returncode == 0:
                break
            time.sleep(0.5)
        time.sleep(1.0)
        with sync_playwright() as p:
            b = p.chromium.launch()
            ctx = b.new_context(viewport={"width": 1920, "height": 1080}, record_video_dir=str(outdir),
                                record_video_size={"width": 1920, "height": 1080})
            pg = ctx.new_page()
            for scenario, wait in (("attack-unprotected", 5000), ("attack-protected", 5500)):
                pg.goto(f"http://127.0.0.1:{DASH_PORT}/?run={scenario}", wait_until="networkidle")
                pg.wait_for_timeout(wait)
            pg.goto(f"http://127.0.0.1:{DASH_PORT}/?run=legit-protected", wait_until="networkidle")
            pg.wait_for_timeout(4500)
            pg.mouse.wheel(0, 600)
            pg.wait_for_timeout(3500)
            video = pg.video
            ctx.close()
            src = Path(video.path())
            b.close()
    finally:
        proc.terminate()
        proc.wait(timeout=10)
    out = WORK / "clips" / "dashboard.mp4"
    shutil.copy(src, out)
    return out


# ------------------------------------------------------------------ voice
_kokoro = None


def synth(text: str, out: Path) -> str:
    global _kokoro
    model = MODELS / "kokoro-v1.0.onnx"
    voices = MODELS / "voices-v1.0.bin"
    if model.exists() and voices.exists():
        try:
            import soundfile as sf
            from kokoro_onnx import Kokoro

            if _kokoro is None:
                _kokoro = Kokoro(str(model), str(voices))
            samples, sr = _kokoro.create(text, voice="af_heart", speed=1.0, lang="en-us")
            sf.write(str(out), samples, sr)
            return "kokoro"
        except Exception as exc:
            print(f"kokoro failed: {exc}", file=sys.stderr)
    piper = shutil.which("piper")
    voice = os.environ.get("PIPER_VOICE")
    if piper and voice:
        subprocess.run([piper, "--model", voice, "--output_file", str(out)], input=text, text=True, check=True)
        return "piper"
    raise SystemExit("No voice engine available.")


def fmt_ts(t: float) -> str:
    ms = int(round(t * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def caption_chunks(text: str, limit: int = 84) -> list[str]:
    chunks: list[str] = []
    for s in re.split(r"(?<=[.!?:])\s+", text.strip()):
        chunks.extend([s] if len(s) <= limit else textwrap.wrap(s, limit, break_long_words=False))
    return chunks


def build_scene_video(visual: Path, is_image: bool, audio: Path, length: float, out: Path) -> None:
    speed = 1.0
    if is_image:
        vin = ["-loop", "1", "-framerate", str(FPS), "-i", str(visual)]
    else:
        vdur = duration(visual)
        if vdur > length:
            speed = vdur / length
        vin = ["-i", str(visual)]
    vf = (f"scale=1920:990:force_original_aspect_ratio=decrease,pad=1920:1080:(ow-iw)/2:0:color=0x0a0a0a,"
          f"setpts=PTS/{speed:.4f},fps={FPS},tpad=stop_mode=clone:stop_duration=90,format=yuv420p")
    run(["ffmpeg", "-v", "error", "-y", *vin, "-i", str(audio),
         "-filter_complex", f"[0:v]{vf}[v];[1:a]aresample=48000,adelay=250:all=1,apad[a]",
         "-map", "[v]", "-map", "[a]", "-t", f"{length:.3f}",
         "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
         str(out)], stdout=subprocess.DEVNULL)


def main() -> int:
    mode = sys.argv[1] if len(sys.argv) > 1 else "full"
    short = mode == "short"
    scenes = yaml.safe_load((HERE / "scenes.yaml").read_text())["scenes"]
    if short:
        scenes = [s for s in scenes if s.get("short")]
    work = WORK / f"build-{mode}"
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(parents=True)
    MEDIA.mkdir(exist_ok=True)

    print(f"· running scenarios in {MODE} mode")
    prepare_state()

    clips: list[Path] = []
    srt: list[str] = []
    cursor = 0.0
    index = 1
    cache: dict[str, Path] = {}
    engines = set()
    for scene in scenes:
        text = scene.get("short_narration", scene["narration"]) if short else scene["narration"]
        wav = work / f"{scene['id']}.wav"
        engines.add(synth(text, wav))
        adur = duration(wav)
        length = adur + 1.0

        if scene["kind"] == "card":
            visual, is_image = render_card(scene["card"]), True
        elif scene["kind"] == "dashboard":
            visual, is_image = cache.setdefault("dashboard", record_dashboard()), False
        else:
            key = scene["scenario"]
            visual = cache.get(key)
            if visual is None:
                visual = record_terminal(key, float(scene.get("pace", 0.5)), float(scene.get("hold", 60)))
                cache[key] = visual
            is_image = False
            if scene.get("trim_start"):
                trimmed = work / f"{scene['id']}-trim.mp4"
                run(["ffmpeg", "-v", "error", "-y", "-ss", str(scene["trim_start"]), "-i", str(visual),
                     "-c:v", "libx264", "-crf", "18", "-an", str(trimmed)])
                visual = trimmed

        seg = work / f"seg-{scene['id']}.mp4"
        build_scene_video(visual, is_image, wav, length, seg)
        clips.append(seg)

        chunks = caption_chunks(text)
        total = sum(len(c) for c in chunks) or 1
        t = cursor + 0.25
        for c in chunks:
            d = adur * len(c) / total
            srt.append(f"{index}\n{fmt_ts(t)} --> {fmt_ts(t + d)}\n{c}\n")
            index += 1
            t += d
        cursor += length
        print(f"· scene {scene['id']}: {length:.1f}s")

    concat = work / "concat.txt"
    concat.write_text("".join(f"file '{c}'\n" for c in clips))
    joined = work / "joined.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(joined)])

    name = "demo-60s" if short else "demo-full"
    srt_path = MEDIA / f"{name}.srt"
    srt_path.write_text("\n".join(srt))
    style = ("FontName=Inter,FontSize=9,PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H80000000,"
             "BorderStyle=3,Outline=1,Shadow=0,MarginV=14,Alignment=2")
    final = MEDIA / f"{name}.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-i", str(joined),
         "-vf", f"subtitles={srt_path}:original_size=1920x1080:force_style='{style}'",
         "-af", "loudnorm=I=-16:TP=-1.5:LRA=11",
         "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-r", str(FPS), "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-movflags", "+faststart", str(final)])
    print(f"· wrote {final} ({duration(final):.1f}s), captions {srt_path}, voice: {', '.join(sorted(engines))}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
