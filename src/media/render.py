from __future__ import annotations

import json
import re
import subprocess
import textwrap
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from src.config import DATA_DIR, load_channel_config
from src.media.providers import (
    generate_fal_i2v,
    generate_flux_image,
    generate_flux_kontext_image,
    normalize_audio_to_wav,
    probe_duration_sec,
    synthesize_viettel_tts,
)
from src.media.storyboard import VideoStoryboard, save_storyboard, video_output_dir
from src.skills.runner import generate_caption


WIDTH = 1080
HEIGHT = 1920
FONT_BOLD_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Georgia Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]
FONT_TEXT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/System/Library/Fonts/Helvetica.ttc",
]
I2V_EST_COST_USD = 0.04
KONTEXT_EST_COST_USD = 0.04


def _load_font(size: int, bold_display: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = FONT_BOLD_CANDIDATES if bold_display else FONT_TEXT_CANDIDATES
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except Exception:
                continue
    return ImageFont.load_default()


def _draw_tracked_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    tracking: int,
    y: int,
    fill: tuple[int, int, int, int],
) -> tuple[int, int, int]:
    """Center-draw text with extra letter-spacing. Returns (x_start, total_w, height)."""
    chars = list(text)
    widths = []
    max_h = 0
    for ch in chars:
        bb = draw.textbbox((0, 0), ch, font=font)
        widths.append(max(1, bb[2] - bb[0]))
        max_h = max(max_h, bb[3] - bb[1])
    total_w = sum(widths) + tracking * max(0, len(chars) - 1)
    x = (WIDTH - total_w) // 2
    cx = x
    for ch, cw in zip(chars, widths):
        draw.text((cx, y), ch, font=font, fill=fill)
        cx += cw + tracking
    return x, total_w, max_h


def _create_title_overlay(title_word: str, out_path: Path) -> Path:
    """Create a dramatic, cinematic title card overlay for the blurred intro."""
    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))

    vignette = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    vdraw = ImageDraw.Draw(vignette)
    vdraw.ellipse(
        [-220, HEIGHT // 2 - 420, WIDTH + 220, HEIGHT // 2 + 420],
        fill=(12, 10, 8, 120),
    )
    vignette = vignette.filter(ImageFilter.GaussianBlur(radius=90))
    img = Image.alpha_composite(img, vignette)

    display = title_word.strip().upper()
    font_size = 118
    tracking = 12
    tmp_draw = ImageDraw.Draw(img)
    while font_size > 60:
        font = _load_font(font_size, bold_display=True)
        total_w = sum(
            max(1, tmp_draw.textbbox((0, 0), ch, font=font)[2] - tmp_draw.textbbox((0, 0), ch, font=font)[0])
            for ch in display
        ) + tracking * max(0, len(display) - 1)
        if total_w <= WIDTH - 140:
            break
        font_size -= 6

    font = _load_font(font_size, bold_display=True)
    eyebrow_font = _load_font(28, bold_display=False)

    glow = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    gdraw = ImageDraw.Draw(glow)
    center_y = HEIGHT // 2 - font_size // 2
    _, total_w, th = _draw_tracked_text(
        gdraw, display, font, tracking, center_y, fill=(0, 0, 0, 210)
    )
    glow = glow.filter(ImageFilter.GaussianBlur(radius=22))
    img = Image.alpha_composite(img, glow)

    draw = ImageDraw.Draw(img)

    line_half = min(280, max(120, total_w // 2 + 24))
    cx = WIDTH // 2
    top_line_y = center_y - 52
    bot_line_y = center_y + th + 48
    gold = (232, 206, 152, 225)
    draw.line([(cx - line_half, top_line_y), (cx + line_half, top_line_y)], fill=gold, width=3)
    draw.line([(cx - line_half, bot_line_y), (cx + line_half, bot_line_y)], fill=gold, width=3)

    for ly in (top_line_y, bot_line_y):
        draw.polygon(
            [(cx, ly - 7), (cx + 7, ly), (cx, ly + 7), (cx - 7, ly)],
            fill=gold,
        )

    _draw_tracked_text(
        draw,
        "SKETCH  OUT  FEELINGS",
        eyebrow_font,
        tracking=6,
        y=top_line_y - 58,
        fill=(242, 232, 210, 210),
    )

    _draw_tracked_text(draw, display, font, tracking, center_y + 4, fill=(0, 0, 0, 170))
    _draw_tracked_text(draw, display, font, tracking, center_y, fill=(255, 250, 238, 255))

    img.save(out_path)
    return out_path


def _create_subtitle_overlay(text: str, out_path: Path) -> Path:
    img = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    clean = (text or "").strip()
    if not clean:
        img.save(out_path)
        return out_path

    draw = ImageDraw.Draw(img)
    font = _load_font(44)
    wrapped = textwrap.wrap(clean, width=30)[:3]
    line_heights = []
    max_w = 0
    for line in wrapped:
        bb = draw.textbbox((0, 0), line, font=font)
        max_w = max(max_w, bb[2] - bb[0])
        line_heights.append(bb[3] - bb[1])

    pad_x, pad_y = 34, 22
    gap = 12
    total_h = sum(line_heights) + gap * max(0, len(wrapped) - 1)
    box_w = min(WIDTH - 80, max_w + pad_x * 2)
    box_h = total_h + pad_y * 2
    bx0 = (WIDTH - box_w) // 2
    by0 = HEIGHT - 330 - box_h

    draw.rounded_rectangle(
        [bx0, by0, bx0 + box_w, by0 + box_h],
        radius=26,
        fill=(18, 16, 14, 180),
    )

    cy = by0 + pad_y
    for line, lh in zip(wrapped, line_heights):
        bb = draw.textbbox((0, 0), line, font=font)
        lw = bb[2] - bb[0]
        lx = (WIDTH - lw) // 2
        draw.text((lx, cy), line, font=font, fill=(255, 252, 245, 255))
        cy += lh + gap

    img.save(out_path)
    return out_path


def _split_subtitle_chunks(text: str, max_words: int = 11) -> list[str]:
    """Split Vietnamese narration into short natural subtitle phrases."""
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if not clean:
        return []
    # First split on strong punctuation boundaries
    raw_parts = [p.strip() for p in re.split(r"(?<=[.!?…;])\s+", clean) if p.strip()]
    chunks: list[str] = []
    for part in raw_parts:
        words = part.split()
        if len(words) <= max_words:
            chunks.append(part)
            continue
        # Sub-split by commas if long
        sub_parts = [s.strip() for s in re.split(r"(?<=,)\s+", part) if s.strip()]
        buf: list[str] = []
        for sp in sub_parts:
            sp_words = sp.split()
            if buf and len(" ".join(buf).split()) + len(sp_words) > max_words:
                chunks.append(" ".join(buf))
                buf = []
            if len(sp_words) > max_words:
                for i in range(0, len(sp_words), max_words):
                    chunks.append(" ".join(sp_words[i : i + max_words]))
            else:
                buf.append(sp)
        if buf:
            chunks.append(" ".join(buf))
    return chunks or [clean]


def _chunk_timings(
    chunks: list[str],
    start_offset: float,
    speech_dur: float,
) -> list[tuple[float, float, str]]:
    """Assign exact (start, end, text) timings weighted by word length + pause punctuation."""
    if not chunks or speech_dur <= 0:
        return []
    weights: list[float] = []
    for ch in chunks:
        w = max(2.0, float(len(ch.replace(" ", ""))))
        if ch.endswith((".", "!", "?", "…")):
            w += 6.0
        elif ch.endswith((",", ";", ":")):
            w += 3.0
        weights.append(w)
    total_w = sum(weights)
    cursor = start_offset
    result: list[tuple[float, float, str]] = []
    for ch, w in zip(chunks, weights):
        seg = speech_dur * (w / total_w)
        result.append((round(cursor, 3), round(cursor + seg, 3), ch))
        cursor += seg
    return result


def _create_scene_clip(
    image_path: Path,
    duration_sec: float,
    out_mp4: Path,
    audio_wav_path: Path | None = None,
    subtitle_segments: list[tuple[float, float, str]] | None = None,
    burn_subtitles: bool = True,
    blur_strength: int = 0,
    title_overlay_path: Path | None = None,
    motion_video_path: Path | None = None,
    zoom_direction: str = "in",
    fade_in: float = 0.25,
    fade_out: float = 0.25,
) -> Path:
    dur = max(0.8, float(duration_sec))
    fps = 30
    total_frames = max(24, int(round(dur * fps)))

    fade_parts = []
    if fade_in > 0:
        fade_parts.append(f"fade=t=in:st=0:d={min(fade_in, dur / 3):.3f}")
    if fade_out > 0:
        st = max(0.0, dur - min(fade_out, dur / 3))
        fade_parts.append(f"fade=t=out:st={st:.3f}:d={min(fade_out, dur / 3):.3f}")
    fade_chain = ("," + ",".join(fade_parts)) if fade_parts else ""

    if motion_video_path is not None and motion_video_path.exists():
        # Guard: if an AI video provider returns landscape (width > height), reject it to prevent squishing
        try:
            probe = subprocess.run(
                [
                    "ffprobe", "-v", "error", "-select_streams", "v:0",
                    "-show_entries", "stream=width,height",
                    "-of", "csv=p=0:s=x", str(motion_video_path),
                ],
                capture_output=True, text=True, check=True,
            )
            w_str, h_str = (probe.stdout or "").strip().split("x", 1)
            if int(w_str) > int(h_str):
                motion_video_path = None
        except Exception:
            motion_video_path = None

    if motion_video_path is not None and motion_video_path.exists():
        # Force exact 9:16 fill-crop + square pixels (setsar=1) so never stretched!
        base_vf = (
            f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
            f"crop={WIDTH}:{HEIGHT},setsar=1,fps={fps},format=yuv420p"
        )
        if blur_strength > 0:
            base_vf += f",gblur=sigma={blur_strength}"
        cmd = ["ffmpeg", "-y", "-stream_loop", "-1", "-i", str(motion_video_path)]
    else:
        if zoom_direction == "out":
            z_expr = f"if(eq(on,1),1.10,max(1.0,zoom-0.10/{total_frames}))"
        else:
            z_expr = f"min(1.10,zoom+0.10/{total_frames})"
        base_vf = (
            f"scale={WIDTH * 2}:{HEIGHT * 2}:force_original_aspect_ratio=increase,"
            f"crop={WIDTH * 2}:{HEIGHT * 2},setsar=1,"
            f"zoompan=z='{z_expr}':d={total_frames}:x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':s={WIDTH}x{HEIGHT}:fps={fps},"
            f"setsar=1,format=yuv420p"
        )
        if blur_strength > 0:
            base_vf += f",gblur=sigma={blur_strength}"
        cmd = ["ffmpeg", "-y", "-i", str(image_path)]

    next_input = 1
    filter_parts: list[str] = []

    if title_overlay_path is not None:
        cmd += ["-loop", "1", "-t", f"{dur:.3f}", "-i", str(title_overlay_path)]
        ov_fade = f"fade=t=in:st=0.1:d=0.65:alpha=1,fade=t=out:st={max(0.8, dur-0.45):.3f}:d=0.4:alpha=1"
        filter_parts.append(f"[0:v]{base_vf}{fade_chain}[bg]")
        filter_parts.append(f"[{next_input}:v]format=rgba,{ov_fade}[ov]")
        filter_parts.append("[bg][ov]overlay=0:0:shortest=1[vout]")
        next_input += 1
        video_map = "[vout]"
    elif burn_subtitles and subtitle_segments:
        filter_parts.append(f"[0:v]{base_vf}[v0]")
        cur_label = "v0"
        for s_idx, (st, en, text) in enumerate(subtitle_segments):
            sub_png = out_mp4.with_suffix(f".sub_{s_idx}.png")
            _create_subtitle_overlay(text, sub_png)
            cmd += ["-loop", "1", "-t", f"{dur:.3f}", "-i", str(sub_png)]
            out_label = f"v{s_idx + 1}"
            filter_parts.append(
                f"[{cur_label}][{next_input}:v]overlay=0:0:enable='between(t,{st:.3f},{en:.3f})'[{out_label}]"
            )
            cur_label = out_label
            next_input += 1
        if fade_parts:
            filter_parts.append(f"[{cur_label}]{','.join(fade_parts)}[vout]")
            video_map = "[vout]"
        else:
            video_map = f"[{cur_label}]"
    else:
        filter_parts.append(f"[0:v]{base_vf}{fade_chain}[vout]")
        video_map = "[vout]"

    audio_map: str | None = None
    if audio_wav_path is not None and audio_wav_path.exists():
        cmd += ["-i", str(audio_wav_path)]
        audio_map = f"{next_input}:a"
        next_input += 1

    cmd += ["-filter_complex", ";".join(filter_parts), "-map", video_map]
    if audio_map is not None:
        cmd += ["-map", audio_map, "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-ac", "2"]
    cmd += [
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "22",
        "-pix_fmt", "yuv420p",
        "-t", f"{dur:.3f}",
        str(out_mp4),
    ]
    subprocess.run(cmd, capture_output=True, check=True)
    return out_mp4


def _make_silence_wav(duration_sec: float, out_path: Path) -> Path:
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
            "-t", f"{max(0.05, duration_sec):.3f}", "-c:a", "pcm_s16le", str(out_path),
        ],
        capture_output=True, check=True,
    )
    return out_path


def _concat_wavs(wavs: list[Path], out_path: Path) -> Path:
    lst = out_path.with_suffix(".txt")
    lst.write_text("\n".join(f"file '{p.resolve()}'" for p in wavs), encoding="utf-8")
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(out_path)],
        capture_output=True, check=True,
    )
    return out_path


def _pick_whoosh_files(channel_id: str) -> list[Path]:
    sfx_dir = DATA_DIR / channel_id / "assets" / "sfx"
    if not sfx_dir.exists():
        return []
    return sorted(
        p for p in sfx_dir.iterdir()
        if p.is_file() and p.suffix.lower() in {".wav", ".mp3"}
    )


def render_video(
    sb: VideoStoryboard,
    definition_voice: str = "definition_female",
    music_filename: str = "",
    burn_subtitles: bool = True,
    narrator_mode: str = "upload",
    motion_mode: str = "ken_burns",
    consistent_character: bool = True,
) -> dict[str, Any]:
    cfg = load_channel_config(sb.channel_id)
    out_dir = video_output_dir(sb.channel_id, sb.video_id)
    work_dir = out_dir / "work"
    work_dir.mkdir(parents=True, exist_ok=True)

    narrator_scenes = [s for s in sb.scenes if s.role == "narrator"]
    def_scenes = [s for s in sb.scenes if s.role == "definition"]
    if not narrator_scenes:
        raise RuntimeError("Storyboard không có cảnh narrator nào.")

    # 1. Generate Flux images (hash-cached) — Scene 1 anchors character & style via FLUX Kontext for Scenes 2..N
    new_images = 0
    new_kontext_images = 0
    new_videos = 0
    scene_images: dict[int, Path] = {}
    scene_motion_videos: dict[int, Path | None] = {}
    ref_image_path: Path | None = None
    style_str = sb.visual_style or cfg.video_template.visual_style

    for i, sc in enumerate(sb.scenes):
        if i == 0 or not consistent_character or ref_image_path is None:
            img_path, cached = generate_flux_image(
                prompt=sc.image_prompt,
                visual_style=style_str,
                model=cfg.video_template.image_model,
            )
            if not cached:
                new_images += 1
            if i == 0:
                ref_image_path = img_path
        else:
            try:
                img_path, cached = generate_flux_kontext_image(
                    prompt=sc.image_prompt,
                    visual_style=style_str,
                    reference_image_path=ref_image_path,
                )
                if not cached:
                    new_kontext_images += 1
            except Exception:
                # Safe fallback to base Flux if Kontext request fails
                img_path, cached = generate_flux_image(
                    prompt=sc.image_prompt,
                    visual_style=style_str,
                    model=cfg.video_template.image_model,
                )
                if not cached:
                    new_images += 1

        scene_images[sc.index] = img_path

        if motion_mode == "ai_video":
            try:
                vid_path, v_cached = generate_fal_i2v(
                    image_path=img_path,
                    prompt=sc.image_prompt,
                )
                scene_motion_videos[sc.index] = vid_path
                if not v_cached:
                    new_videos += 1
            except Exception:
                scene_motion_videos[sc.index] = None
        else:
            scene_motion_videos[sc.index] = None

    opening_cfg = cfg.video_template.opening
    intro_dur = float(opening_cfg.duration_sec or 2.5)
    pause_sec = float(cfg.voices.pause_before_definition_sec or 0.6)
    hook_to_story_pause = 0.45

    clip_paths: list[Path] = []
    sfx_events: list[tuple[float, int]] = []
    cursor = 0.0

    # 2. Intro clip (audio + video muxed together -> zero drift!)
    if intro_dur > 0 and opening_cfg.show_title_word:
        intro_sil = _make_silence_wav(intro_dur, work_dir / "sil_intro.wav")
        title_png = _create_title_overlay(sb.title_word, work_dir / "intro_title.png")
        intro_clip = work_dir / "clip_00_intro.mp4"
        _create_scene_clip(
            image_path=scene_images[narrator_scenes[0].index],
            duration_sec=intro_dur,
            out_mp4=intro_clip,
            audio_wav_path=intro_sil,
            burn_subtitles=False,
            blur_strength=opening_cfg.blur_strength if opening_cfg.background_blur else 0,
            title_overlay_path=title_png,
            motion_video_path=scene_motion_videos.get(narrator_scenes[0].index),
            zoom_direction="in",
            fade_in=0.5,
            fade_out=0.35,
        )
        clip_paths.append(intro_clip)
        cursor += intro_dur
        sfx_events.append((max(0.0, cursor - 0.25), 0))

    # 3. Narrator scenes (per-scene audio muxing + phrase-synced subtitles!)
    narrator_dur = 0.0
    if narrator_mode in ("tts_male", "tts_female"):
        n_voice_cfg = (
            cfg.voices.definition_male
            if narrator_mode == "tts_male"
            else cfg.voices.definition_female
        )
        n_voice_id = n_voice_cfg.tts_voice_id or (
            "hn-namkhanh" if narrator_mode == "tts_male" else "hn-phuongtrang"
        )
        for i, sc in enumerate(narrator_scenes):
            mp3_p, _ = synthesize_viettel_tts(
                text=sc.narration,
                voice_id=n_voice_id,
                speed=n_voice_cfg.speed or 0.9,
            )
            sc_wav = normalize_audio_to_wav(mp3_p, work_dir / f"narr_sc_{sc.index:02d}.wav")
            speech_dur = probe_duration_sec(sc_wav)
            extra = hook_to_story_pause if i == 0 and len(narrator_scenes) > 1 else 0.0
            if extra > 0:
                sil_p = _make_silence_wav(extra, work_dir / "sil_after_hook.wav")
                sc_audio = _concat_wavs([sc_wav, sil_p], work_dir / f"narr_sc_{sc.index:02d}_pad.wav")
            else:
                sc_audio = sc_wav

            clip_dur = round(max(1.2, speech_dur + extra), 3)
            narrator_dur += clip_dur

            chunks = _split_subtitle_chunks(sc.on_screen_text or sc.narration, max_words=11)
            sub_segs = _chunk_timings(chunks, start_offset=0.0, speech_dur=speech_dur)

            clip_p = work_dir / f"clip_{sc.index:02d}_narr.mp4"
            _create_scene_clip(
                image_path=scene_images[sc.index],
                duration_sec=clip_dur,
                out_mp4=clip_p,
                audio_wav_path=sc_audio,
                subtitle_segments=sub_segs,
                burn_subtitles=burn_subtitles,
                motion_video_path=scene_motion_videos.get(sc.index),
                zoom_direction="in" if i % 2 == 0 else "out",
                fade_in=0.35 if i in (0, 1) else 0.15,
                fade_out=0.35 if i in (0, len(narrator_scenes) - 1) else 0.15,
            )
            clip_paths.append(clip_p)
            cursor += clip_dur
            if i == 0 and len(narrator_scenes) > 1:
                sfx_events.append((max(0.0, cursor - 0.30), 1))
    else:
        narrator_src = Path(sb.narrator_audio_path) if sb.narrator_audio_path else None
        if not narrator_src or not narrator_src.exists():
            raise RuntimeError(
                "Chưa có file ghi âm giọng đọc (narrator). Hãy ghi âm/tải file lên, hoặc chọn đọc full bằng giọng Nam/Nữ Viettel AI."
            )
        narrator_wav = normalize_audio_to_wav(narrator_src, work_dir / "narrator.wav")
        narrator_dur = probe_duration_sec(narrator_wav)

        manual_sum = sum(float(s.duration_sec) for s in narrator_scenes if s.duration_sec)
        auto_scenes = [s for s in narrator_scenes if not s.duration_sec]
        remaining = max(1.0 * len(auto_scenes), narrator_dur - manual_sum)
        total_words = sum(max(1, len(s.narration.split())) for s in auto_scenes)

        offset = 0.0
        for i, sc in enumerate(narrator_scenes):
            if sc.duration_sec and sc.duration_sec > 0:
                clip_dur = float(sc.duration_sec)
            else:
                share = max(1, len(sc.narration.split())) / max(1, total_words)
                clip_dur = round(max(1.2, remaining * share), 3)

            # Slice exact audio segment matching this scene
            slice_wav = work_dir / f"narr_slice_{sc.index:02d}.wav"
            subprocess.run(
                [
                    "ffmpeg", "-y", "-i", str(narrator_wav),
                    "-ss", f"{offset:.3f}", "-t", f"{clip_dur:.3f}",
                    "-c:a", "pcm_s16le", str(slice_wav),
                ],
                capture_output=True, check=True,
            )
            chunks = _split_subtitle_chunks(sc.on_screen_text or sc.narration, max_words=11)
            sub_segs = _chunk_timings(chunks, start_offset=0.0, speech_dur=clip_dur)

            clip_p = work_dir / f"clip_{sc.index:02d}_narr.mp4"
            _create_scene_clip(
                image_path=scene_images[sc.index],
                duration_sec=clip_dur,
                out_mp4=clip_p,
                audio_wav_path=slice_wav,
                subtitle_segments=sub_segs,
                burn_subtitles=burn_subtitles,
                motion_video_path=scene_motion_videos.get(sc.index),
                zoom_direction="in" if i % 2 == 0 else "out",
                fade_in=0.35 if i in (0, 1) else 0.15,
                fade_out=0.35 if i in (0, len(narrator_scenes) - 1) else 0.15,
            )
            clip_paths.append(clip_p)
            offset += clip_dur
            cursor += clip_dur
            if i == 0 and len(narrator_scenes) > 1:
                sfx_events.append((max(0.0, cursor - 0.30), 1))

    # 4. Definition scene (exact pause + TTS audio muxed into clip -> zero drift!)
    if def_scenes:
        sfx_events.append((max(0.0, cursor - 0.15), 2))
        def_sc = def_scenes[0]
        d_voice_cfg = (
            cfg.voices.definition_male
            if definition_voice == "definition_male"
            else cfg.voices.definition_female
        )
        def_mp3, _ = synthesize_viettel_tts(
            text=def_sc.narration,
            voice_id=d_voice_cfg.tts_voice_id or "hn-phuongtrang",
            speed=d_voice_cfg.speed or 0.9,
        )
        def_wav = normalize_audio_to_wav(def_mp3, work_dir / "definition.wav")
        def_dur = probe_duration_sec(def_wav)
        sil_pause = _make_silence_wav(pause_sec, work_dir / "sil_pause.wav")
        def_audio = _concat_wavs([sil_pause, def_wav], work_dir / "definition_pad.wav")
        def_total_dur = round(max(1.8, pause_sec + def_dur), 3)

        def_chunks = _split_subtitle_chunks(def_sc.on_screen_text or def_sc.narration, max_words=11)
        def_sub_segs = _chunk_timings(def_chunks, start_offset=pause_sec, speech_dur=def_dur)

        def_clip = work_dir / f"clip_{def_sc.index:02d}_def.mp4"
        _create_scene_clip(
            image_path=scene_images[def_sc.index],
            duration_sec=def_total_dur,
            out_mp4=def_clip,
            audio_wav_path=def_audio,
            subtitle_segments=def_sub_segs,
            burn_subtitles=burn_subtitles,
            motion_video_path=scene_motion_videos.get(def_sc.index),
            zoom_direction="out",
            fade_in=0.45,
            fade_out=0.6,
        )
        clip_paths.append(def_clip)

    # 5. Concat pre-muxed video+audio clips (guaranteed 0.000s drift!)
    concat_list = work_dir / "concat.txt"
    concat_list.write_text(
        "\n".join(f"file '{p.resolve()}'" for p in clip_paths),
        encoding="utf-8",
    )
    merged_mp4 = work_dir / "merged_av.mp4"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list), "-c", "copy", str(merged_mp4)],
        capture_output=True, check=True,
    )

    total_dur = probe_duration_sec(merged_mp4)
    output_mp4 = out_dir / "output.mp4"

    # 6. Mix whoosh SFX transitions + optional background music
    whoosh_files = _pick_whoosh_files(sb.channel_id)
    music_path = (
        DATA_DIR / sb.channel_id / "assets" / "music" / music_filename
        if music_filename
        else None
    )

    inputs = ["-i", str(merged_mp4)]
    filter_parts: list[str] = ["[0:a]volume=1.0[voice]"]
    mix_labels: list[str] = ["[voice]"]
    next_idx = 1

    if music_path and music_path.exists():
        inputs += ["-stream_loop", "-1", "-i", str(music_path)]
        fade_start = max(0.0, total_dur - 2.0)
        filter_parts.append(
            f"[{next_idx}:a]volume=0.11,atrim=0:{total_dur:.3f},afade=t=out:st={fade_start:.3f}:d=2.0[bgm]"
        )
        mix_labels.append("[bgm]")
        next_idx += 1

    if whoosh_files:
        for ev_i, (ts, w_idx) in enumerate(sfx_events):
            wf = whoosh_files[w_idx % len(whoosh_files)]
            inputs += ["-i", str(wf)]
            delay_ms = max(0, int(round(ts * 1000)))
            lbl = f"sfx{ev_i}"
            filter_parts.append(f"[{next_idx}:a]volume=0.50,adelay={delay_ms}|{delay_ms}[{lbl}]")
            mix_labels.append(f"[{lbl}]")
            next_idx += 1

    n_mix = len(mix_labels)
    if n_mix > 1:
        filter_parts.append(
            "".join(mix_labels)
            + f"amix=inputs={n_mix}:duration=first:normalize=0:dropout_transition=2[aout]"
        )
        cmd = ["ffmpeg", "-y"] + inputs + [
            "-filter_complex", ";".join(filter_parts),
            "-map", "0:v", "-map", "[aout]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-shortest",
            str(output_mp4),
        ]
    else:
        cmd = ["ffmpeg", "-y", "-i", str(merged_mp4), "-c", "copy", str(output_mp4)]
    subprocess.run(cmd, capture_output=True, check=True)

    img_cost = (
        new_images * float(cfg.video_template.image_cost_usd)
        + new_kontext_images * KONTEXT_EST_COST_USD
    )
    vid_cost = new_videos * I2V_EST_COST_USD
    estimated_cost = round(img_cost + vid_cost, 4)

    sb.definition_voice = definition_voice
    sb.music_filename = music_filename
    sb.burn_subtitles = burn_subtitles
    sb.narrator_duration_sec = round(narrator_dur, 3)
    sb.output_mp4_path = str(output_mp4)
    sb.estimated_cost_usd = round(sb.estimated_cost_usd + estimated_cost, 4)
    save_storyboard(sb)

    story_joined = " ".join(s.narration for s in narrator_scenes)
    caption_data: dict[str, Any] = {}
    try:
        cap = generate_caption(sb.channel_id, sb.title_word, story_joined)
        caption_data = cap.model_dump()
        (out_dir / "caption.json").write_text(
            json.dumps(caption_data, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    except Exception:
        caption_data = {}

    return {
        "output_mp4_path": str(output_mp4),
        "duration_sec": probe_duration_sec(output_mp4),
        "new_images_generated": new_images + new_kontext_images,
        "new_kontext_images_generated": new_kontext_images,
        "new_ai_videos_generated": new_videos,
        "sfx_transitions_added": len(sfx_events) if whoosh_files else 0,
        "estimated_cost_usd": sb.estimated_cost_usd,
        "max_cost_per_video_usd": cfg.max_cost_per_video_usd,
        "caption": caption_data,
    }
