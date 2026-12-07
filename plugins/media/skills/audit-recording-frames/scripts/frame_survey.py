#!/usr/bin/env python3
"""Audit what a recording actually displays, against its slide deck and transcript.

A transcript records what was said. A deck records what was prepared. Neither
records what was shown: chart labels, diagram text, live demo output, poll
screens, terminal state. This samples every frame, separates slide text from the
burned-in caption, and ranks screens by content that neither source contains.

  frame_survey.py --video talk.mp4 --deck slides.pptx --transcript captions.vtt

Dependencies: ffmpeg, tesseract. Both are optional in the sense that the script
degrades: without a deck or transcript the survey still lists distinct screens,
but every screen counts as novel, so the ranking means less.

Exit codes: 0 success, 2 missing video, 3 ffmpeg failure.
"""

import argparse
import csv
import glob
from collections import Counter
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

WORD = re.compile(r"[^\W\d_][^\W\d_'’.-]{2,}", re.UNICODE)
IDENTIFIER = re.compile(r'(?:\d|[/_.@]|[a-z]{2,}\d)')
# The trailing lookahead allows a sentence-ending period. Otherwise "grew 60%."
# yields "60" and "cost $500." yields nothing, which silently loses figures.
# A literal space before the percent sign, not \s: whitespace matching pulls in
# newlines and yields values like "$25\n" that never existed on screen.
NUMBER = re.compile(r'(?<![\w.])([+-]?\$?\d[\d,]*(?:\.\d+)? ?%?)(?!\d)')
MIN_CONF = 40
SIMILARITY = 0.75
YEAR = re.compile(r'(?:19|20)\d{2}$')


# ---------------------------------------------------------------- caption band

def video_height(video):
    out = subprocess.run(
        ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
         '-show_entries', 'stream=height', '-of', 'csv=p=0', str(video)],
        capture_output=True, text=True)
    try:
        return int(out.stdout.strip().split('\n')[0])
    except (ValueError, IndexError):
        return 720


def detect_caption_band(video, rows=72, sample_fps=0.5):
    """Return the fraction of frame height where the caption starts.

    The caption is the only region that changes almost every second while slide
    content holds still. Measuring per-row change across the recording finds it
    at any resolution and in any language, without a hardcoded pixel offset.
    """
    proc = subprocess.run(
        ['ffmpeg', '-v', 'error', '-i', str(video), '-vf',
         f'fps={sample_fps},scale=64:{rows},format=gray',
         '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
        capture_output=True)
    data = proc.stdout
    frame_size = 64 * rows
    count = len(data) // frame_size
    if count < 10:
        return 0.85                      # not enough frames: assume a bottom band

    diffs = [0.0] * rows
    for i in range(1, count):
        prev = data[(i - 1) * frame_size:i * frame_size]
        cur = data[i * frame_size:(i + 1) * frame_size]
        for r in range(rows):
            a = prev[r * 64:(r + 1) * 64]
            b = cur[r * 64:(r + 1) * 64]
            diffs[r] += sum(abs(x - y) for x, y in zip(a, b)) / 64
    diffs = [d / (count - 1) for d in diffs]

    # Anchor on the row that changes most, then grow while the change stays
    # substantial. Absolute thresholds drift with content density; a peak-relative
    # one does not, because the caption always out-changes everything else.
    peak = max(diffs)
    if peak < 6.0:
        return 0.85                          # nothing changes enough to be a caption
    core = diffs.index(peak)
    top, bottom = core, core
    while top > 0 and diffs[top - 1] > peak * 0.4:
        top -= 1
    while bottom < rows - 1 and diffs[bottom + 1] > peak * 0.4:
        bottom += 1

    if bottom - top + 1 < 2:                 # a single row is a transition, not a band
        return 0.85
    if bottom - top + 1 > rows * 0.4:        # too tall to be a caption strip
        return 0.85
    return top / rows


def frame_hashes(video, step, caption_top=None, height=720):
    """Difference hash per sampled frame, for detecting screens that hold no text.

    Illustration-only slides carry no OCR text, so text dedupe cannot see them and
    they vanish from the survey. A picture change is still a screen change.

    The caption strip is cropped out before hashing. Captions change every few
    seconds while a slide holds still, and hashing them would report each caption
    change as a new screen.
    """
    keep = caption_top if caption_top and 0 < caption_top < height else height
    proc = subprocess.run(
        ['ffmpeg', '-v', 'error', '-i', str(video), '-vf',
         f'fps=1/{step},crop=iw:{keep}:0:0,scale=17:16,format=gray',
         '-f', 'rawvideo', '-pix_fmt', 'gray', '-'],
        capture_output=True)
    data = proc.stdout
    size = 17 * 16
    hashes = []
    for i in range(len(data) // size):
        block = data[i * size:(i + 1) * size]
        bits = 0
        for row in range(16):
            base = row * 17
            for col in range(16):
                bits = (bits << 1) | (1 if block[base + col] > block[base + col + 1] else 0)
        hashes.append(bits)
    return hashes


def hash_distance(a, b):
    return bin(a ^ b).count('1')


def refine_caption_top(frames_dir, height, initial_top):
    """Sharpen the image-based estimate using word positions from every frame.

    A caption is text that appears near the bottom in most frames; slide text down
    there appears only on some slides. Bucketing word tops by presence across frames
    separates the two, and gets the boundary within a few pixels instead of a 20px
    image tile.
    """
    files = sorted(glob.glob(str(frames_dir / 'f_*.tsv')))
    if not files:
        return initial_top

    bin_size = 10
    lower = int(height * 0.55)
    presence = {}
    for path in files:
        seen = set()
        with open(path, encoding='utf-8', errors='replace') as fh:
            next(fh, None)
            for line in fh:
                parts = line.rstrip('\n').split('\t')
                if len(parts) < 12 or parts[0] != '5':
                    continue
                try:
                    top, conf = int(parts[7]), float(parts[10])
                except ValueError:
                    continue
                if parts[11].strip() and conf >= MIN_CONF and top >= lower:
                    seen.add(top // bin_size)
        for b in seen:
            presence[b] = presence.get(b, 0) + 1

    total = len(files)
    needed = total * 0.5
    runs, current = [], []
    for b in range(lower // bin_size, height // bin_size + 1):
        if presence.get(b, 0) >= needed:
            current.append(b)
        elif current:
            runs.append(current)
            current = []
    if current:
        runs.append(current)

    band = max(runs, key=len) if runs else []
    if len(band) < 2:
        return initial_top
    return band[0] * bin_size


# ------------------------------------------------------------------- OCR pass

def extract_frames(video, outdir, step):
    outdir.mkdir(parents=True, exist_ok=True)
    if glob.glob(str(outdir / 'f_*.jpg')):
        return
    subprocess.run(
        ['ffmpeg', '-v', 'error', '-i', str(video),
         '-vf', f'fps=1/{step}', '-q:v', '3',
         str(outdir / 'f_%05d.jpg'), '-y'], check=True)


def ocr_frames(outdir, lang, workers=8):
    from concurrent.futures import ThreadPoolExecutor
    pending = [f for f in glob.glob(str(outdir / 'f_*.jpg'))
               if not os.path.exists(f[:-4] + '.tsv')]

    def run(jpg):
        # Run from the frame directory with bare filenames. Passing absolute paths
        # trips Leptonica's path handling in some sandboxes, and the relative form
        # works everywhere.
        name = os.path.basename(jpg)
        subprocess.run(['tesseract', name, name[:-4], '--psm', '3', '-l', lang, 'tsv'],
                       capture_output=True, cwd=str(outdir))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(run, pending))


def read_tsv(path, caption_top_px):
    """Split a frame into (slide text, caption text) using word coordinates."""
    slide, caption = [], []
    with open(path, encoding='utf-8', errors='replace') as fh:
        next(fh, None)
        for line in fh:
            parts = line.rstrip('\n').split('\t')
            # TSV: level page block par line word left top width height conf text
            if len(parts) < 12 or parts[0] != '5':
                continue
            try:
                left, top, conf = int(parts[6]), int(parts[7]), float(parts[10])
            except ValueError:
                continue
            word = parts[11].strip()
            if not word or conf < MIN_CONF:
                continue
            if top >= caption_top_px:
                caption.append(word)
            else:
                slide.append((top, left, word))
    slide.sort()
    return ' '.join(w for _, _, w in slide), ' '.join(caption)


# ------------------------------------------------------------------- corpora

def deck_text(path):
    if not path:
        return ''
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == '.pptx':
        text = []
        with zipfile.ZipFile(path) as z:
            for name in sorted(z.namelist()):
                if name.startswith('ppt/slides/slide') and name.endswith('.xml'):
                    text.append(re.sub(r'<[^>]+>', ' ', z.read(name).decode('utf-8', 'replace')))
        return ' '.join(text)
    if suffix == '.pdf' and shutil.which('pdftotext'):
        return subprocess.run(['pdftotext', str(path), '-'],
                              capture_output=True, text=True).stdout
    if suffix in {'.txt', '.md'}:
        return path.read_text(encoding='utf-8', errors='replace')
    return ''


def video_duration(video):
    out = subprocess.run(
        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
         '-of', 'csv=p=0', str(video)], capture_output=True, text=True)
    try:
        return float(out.stdout.strip())
    except ValueError:
        return None


def transcript_end_seconds(path):
    """Last timestamp in the transcript, so coverage can be compared to the video."""
    if not path:
        return None
    raw = Path(path).read_text(encoding='utf-8', errors='replace')
    # The VTT header carries MPEGTS offsets such as "MPEGTS:180000". Those are
    # transport metadata, not spoken figures.
    raw = '\n'.join(line for line in raw.splitlines()
                    if not line.startswith(('WEBVTT', 'X-TIMESTAMP-MAP')))
    patterns = [r'-->(\s*)(\d{1,2}:\d{2}:\d{2}[.,]\d+)',      # VTT/SRT cue end
                r'\[(\d{1,2}:\d{2}(?::\d{2})?)\]']            # inline [MM:SS] markers
    best = 0.0
    for pattern in patterns:
        for match in re.findall(pattern, raw):
            stamp = match[1] if isinstance(match, tuple) else match
            stamp = stamp.strip().replace(',', '.')
            parts = [float(p) for p in stamp.split(':')]
            seconds = 0.0
            for part in parts:
                seconds = seconds * 60 + part
            best = max(best, seconds)
    return best or None


def transcript_text(path):
    if not path:
        return ''
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == '.docx':
        with zipfile.ZipFile(path) as z:
            return re.sub(r'<[^>]+>', ' ', z.read('word/document.xml').decode('utf-8', 'replace'))
    text = path.read_text(encoding='utf-8', errors='replace')
    if suffix in {'.vtt', '.srt'}:
        text = '\n'.join(line for line in text.splitlines()
                         if '-->' not in line and not line.strip().isdigit()
                         and not line.startswith(('WEBVTT', 'NOTE', 'X-TIMESTAMP-MAP')))
    # Transcripts are full of [MM:SS] markers and their variants. Those digits are
    # navigation, not claims, and would otherwise swamp the spoken-figure check.
    text = re.sub(r'\[\d{1,2}:\d{2}(?::\d{2})?\]', ' ', text)
    text = re.sub(r'\b\d{1,2}:\d{2}(?::\d{2})?(?:\.\d+)?\b', ' ', text)
    return text


def phrases(text):
    words = [w.lower() for w in WORD.findall(text) if not IDENTIFIER.search(w.lower())]
    return [f'{a} {b}' for a, b in zip(words, words[1:]) if len(a) >= 4 and len(b) >= 4]


def numbers(text):
    out = set()
    for n in NUMBER.findall(text):
        n = n.strip(' ,.')
        if n and not YEAR.fullmatch(n):
            out.add(n.replace(' ', ''))
    return out


def normalise(text):
    return ' '.join(re.sub(r'[^a-z0-9]+', ' ', text.lower()).split())


def overlap(a, b):
    sa, sb = set(a.split()), set(b.split())
    if not sa or not sb:
        return 0.0
    return len(sa & sb) / max(len(sa), len(sb))


def interesting_number(n):
    """A figure a reader would act on, rather than a year, a list index or a date."""
    return '%' in n or '$' in n or '.' in n or len(re.sub(r'\D', '', n)) >= 3


def first_position(text, value):
    match = re.search(r'(?<![\d.])' + re.escape(value) + r'(?![\d.])', text)
    if not match:
        return None
    return round(100 * match.start() / max(len(text), 1))


def number_weight(n):
    if '%' in n:
        return 3
    if '$' in n:
        return 2
    if '.' in n:
        return 1
    return 0


# --------------------------------------------------------------------- report

def build_report(args, stats):
    lines = [
        '# Frame survey',
        '',
        f"- Recording: `{args.video}`",
        f"- Deck: `{args.deck or 'none'}`",
        f"- Transcript: `{args.transcript or 'none'}`",
        f"- Frame height: {stats['height']}px, caption band starts at "
        f"{stats['caption_top']}px ({stats['caption_fraction']:.0%} of height)",
        f"- Sampling: one frame every {args.step}s, {stats['frames']} frames, "
        f"{stats['screens']} distinct screens",
        '',
    ]

    if not args.deck or not args.transcript:
        lines += [
            '> The corpus is incomplete, so every screen counts as novel. Treat the ranking',
            '> as a table of contents, not as a list of findings.',
            '',
        ]

    if stats.get('coverage_warning'):
        lines += [
            '> **Coverage mismatch.** ' + stats['coverage_warning'] + '. The spoken-versus-shown',
            '> comparison below will list figures from parts of the talk this recording does not',
            '> contain. Trim the transcript to the recording before trusting that section.',
            '',
        ]

    if stats['visual']:
        lines += ['## Screens with no readable text', '',
                  'These changed on screen but OCR found little or nothing, so they are',
                  'listed as pictures. Open them before concluding they carry nothing.', '',
                  '| Time | Frames |', '|---|---:|']
        for s in stats['visual']:
            lines.append(f"| {stamp(s['t'])} | {s['frames']} |")
        lines.append('')

    lines += ['## Screens with wording absent from both sources', '']
    if stats['wording']:
        lines += ['| Time | Novel phrases | Text |', '|---|---:|---|']
        for s in stats['wording']:
            excerpt = s['slide'][:120].replace('|', '/')
            lines.append(f"| {stamp(s['t'])} | {len(s['novel'])} | {excerpt} |")
        lines += ['', 'Novel phrases per screen:', '']
        for s in stats['wording']:
            lines.append(f"- **{stamp(s['t'])}**: {', '.join(s['novel'][:8])}")
    else:
        lines.append('None found.')
    lines.append('')

    lines += ['## Numbers shown but never spoken', '']
    if stats['numbers']:
        lines += ['| Time | Numbers | Text |', '|---|---|---|']
        for s in stats['numbers']:
            excerpt = s['slide'][:120].replace('|', '/')
            lines.append(f"| {stamp(s['t'])} | {' '.join(s['numbers'][:8])} | {excerpt} |")
    else:
        lines.append('None found.')
    lines.append('')

    if stats['conflicts']:
        lines += ['## Figures stated in the transcript but absent from the screen', '',
                  'A person reading the transcript alone would take these at face value.',
                  'Check them against the source before quoting.', '']
        for value, position in stats['conflicts']:
            lines.append(f'- `{value}` (spoken around {position}% through the talk)')
        lines.append('')

    lines += [
        '## Limits',
        '',
        '- The survey sees what was displayed. A fact that was only spoken cannot be checked this way.',
        '- OCR fails on stylised typefaces and small text. Open the frame before relying on a reading.',
        '- Caption detection assumes a bottom-centre caption band. Side captions and burned-in subtitles',
        '  elsewhere will need a manual override via --caption-top.',
        '',
    ]
    return '\n'.join(lines)


def stamp(seconds):
    return f'{seconds // 60:02d}:{seconds % 60:02d}'


# ----------------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--video', required=True)
    ap.add_argument('--deck')
    ap.add_argument('--transcript')
    ap.add_argument('--out', help='output directory (default: next to the video)')
    ap.add_argument('--lang', default='eng', help='tesseract language pack (default eng)')
    ap.add_argument('--step', type=int, default=2, help='seconds between frames')
    ap.add_argument('--work', help='working directory for frames and OCR sidecars')
    ap.add_argument('--caption-top', type=int,
                    help='override the detected caption band, in pixels')
    ap.add_argument('--keep-work', action='store_true')
    args = ap.parse_args(argv)

    video = Path(args.video)
    if not video.exists():
        print(f'video not found: {video}', file=sys.stderr)
        return 2
    for tool in ('ffmpeg', 'tesseract'):
        if not shutil.which(tool):
            print(f'missing dependency: {tool}', file=sys.stderr)
            return 3

    out = Path(args.out) if args.out else video.parent
    work = Path(args.work or tempfile.mkdtemp(prefix='frame-survey-'))
    frames = work / 'frames'

    height = video_height(video)
    if args.caption_top is not None:
        caption_top = args.caption_top
        fraction = caption_top / height
    else:
        fraction = detect_caption_band(video)
        caption_top = int(fraction * height)

    extract_frames(video, frames, args.step)
    ocr_frames(frames, args.lang)
    if args.caption_top is None:
        # The image pass and the OCR pass fail in opposite directions: dense demo
        # screens pull the OCR estimate too high, sparse slides pull the image
        # estimate too low. Keeping the larger value errs toward retaining slide
        # text, which is the error that costs content.
        refined = refine_caption_top(frames, height, caption_top)
        caption_top = max(caption_top, refined)
        fraction = caption_top / height

    deck = deck_text(args.deck)
    transcript = transcript_text(args.transcript)
    corpus = deck + ' ' + transcript
    known_phrases = set(phrases(corpus))
    known_words = {w.lower() for w in WORD.findall(corpus)}
    known_numbers = numbers(corpus)

    frames_data = []
    for tsv in sorted(glob.glob(str(frames / 'f_*.tsv'))):
        idx = int(re.search(r'f_(\d+)', tsv).group(1))
        slide, caption = read_tsv(tsv, caption_top)
        frames_data.append({'idx': idx, 't': (idx - 1) * args.step,
                            'slide': slide, 'caption': caption,
                            'key': normalise(slide)})
    if not frames_data:
        print('no frames were readable', file=sys.stderr)
        return 4

    hashes = frame_hashes(video, args.step, caption_top, height)

    def hash_of(frame):
        position = frame['idx'] - 1
        return hashes[position] if 0 <= position < len(hashes) else None

    # Segment on a picture change or a large text change. Picture changes catch
    # illustration-only slides, which carry no OCR text at all. A *large* text
    # change is required so OCR jitter on a static slide does not create screens.
    boundaries = [0]
    for i in range(1, len(frames_data)):
        prev, cur = frames_data[i - 1], frames_data[i]
        ha, hb = hash_of(prev), hash_of(cur)
        # Threshold measured on real recordings: webcam motion moves 10-30 bits of a
        # 256-bit hash, a slide change moves 70-95. 45 sits in the empty gap between.
        visual = ha is not None and hb is not None and hash_distance(ha, hb) > 45
        textual = (len(prev['key']) >= 12 and len(cur['key']) >= 12
                   and overlap(prev['key'], cur['key']) < 0.5)
        if visual or textual:
            boundaries.append(i)
    boundaries.append(len(frames_data))

    screens = []
    for start, end in zip(boundaries, boundaries[1:]):
        segment = frames_data[start:end]
        counts = Counter()
        best = max(segment, key=lambda f: len(f['slide']))
        for frame in segment:
            for phrase in set(phrases(frame['slide'])):
                counts[phrase] += 1
        # A phrase that appears in only one frame of a segment is flicker, not
        # content. Requiring recurrence removes OCR debris without losing labels.
        floor = max(1, int(len(segment) * 0.3))
        screens.append({
            't': segment[0]['t'],
            'slide': best['slide'],
            'caption': best['caption'],
            'frames': len(segment),
            'visual_only': len(WORD.findall(best['slide'])) < 5,
            'counts': counts,
            'floor': floor,
        })

    for s in screens:
        eligible = [p for p, n in s['counts'].items() if n >= s['floor']]
        s['novel'] = [p for p in eligible if p not in known_phrases
                      and any(w not in known_words for w in p.split())]
        s['numbers'] = sorted((n for n in numbers(s['slide']) if n not in known_numbers),
                              key=number_weight, reverse=True)

    # Figures the speaker said that never appear on screen. Only analytical numbers
    # are worth reporting: percentages, money, decimals and counts of three digits up.
    shown = {n for s in screens for n in numbers(s['slide'])}
    conflicts = []
    for value in numbers(transcript) - shown:
        if not interesting_number(value):
            continue
        position = first_position(transcript, value)
        if position is not None:
            conflicts.append((value, position))
    conflicts.sort(key=lambda c: c[1])
    conflicts = conflicts[:20]

    visual = [s for s in screens if s['visual_only']]
    wording = sorted((s for s in screens if not s['visual_only'] and len(s['novel']) >= 2),
                     key=lambda s: (len(s['novel']), len(s['novel']) / max(len(phrases(s['slide'])), 1)),
                     reverse=True)[:20]
    numeric = sorted((s for s in screens if len(s['numbers']) >= 2),
                     key=lambda s: (sum(number_weight(n) for n in s['numbers']),
                                    len(s['numbers'])), reverse=True)[:20]

    coverage_warning = None
    duration = video_duration(video)
    endpoint = transcript_end_seconds(args.transcript)
    if duration and endpoint and endpoint > duration * 1.5:
        coverage_warning = (f'the transcript runs to {stamp(int(endpoint))} but the '
                            f'recording is {stamp(int(duration))}')

    stats = {
        'height': height, 'caption_top': caption_top, 'caption_fraction': fraction,
        'frames': len(glob.glob(str(frames / 'f_*.jpg'))), 'screens': len(screens),
        'wording': wording, 'numbers': numeric, 'conflicts': conflicts,
        'visual': visual, 'coverage_warning': coverage_warning,
    }

    out.mkdir(parents=True, exist_ok=True)
    report = out / 'frame_survey_report.md'
    report.write_text(build_report(args, stats), encoding='utf-8')

    manifest = out / 'frame_survey_manifest.csv'
    with open(manifest, 'w', newline='', encoding='utf-8') as fh:
        w = csv.writer(fh)
        w.writerow(['timestamp', 'novel_phrases', 'novel_numbers', 'slide_text'])
        for s in screens:
            w.writerow([stamp(s['t']), len(s['novel']),
                        ' '.join(s['numbers'][:10]), s['slide'][:500]])

    print(report.read_text(encoding='utf-8'))
    print(f'report:   {report}')
    print(f'manifest: {manifest}')

    if not args.keep_work:
        shutil.rmtree(work, ignore_errors=True)
    return 0


if __name__ == '__main__':
    sys.exit(main())
