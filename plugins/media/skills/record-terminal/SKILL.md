---
name: record-terminal
description: "Record terminal sessions and create polished GIF or MP4 demos."
---

# Terminal Demo Skill

Combine `asciinema`, `agg`, and `ffmpeg` to record terminal sessions and produce
polished demo outputs. This skill handles the full pipeline from recording to
polished output, with sensible defaults and quality presets.

## Theme

The examples use `gruvbox-dark` as the theme. Available themes: `asciinema`,
`dracula`, `github-dark`, `github-light`, `kanagawa`, `kanagawa-dragon`,
`kanagawa-light`, `monokai`, `nord`, `solarized-dark`, `solarized-light`,
`gruvbox-dark`. Change `--theme` to match your terminal theme.

## Prerequisites

- `asciinema` (>= 3.0) — terminal session recorder
- `agg` (>= 1.0) — asciicast-to-GIF converter
- `ffmpeg` (>= 6.0) — video processing

## First step: validate tools

BEFORE running any workflow, check that all required tools are installed:

```bash
for tool in asciinema agg ffmpeg; do
  if ! command -v "$tool" &>/dev/null; then
    echo "ERROR: $tool is not installed. Install with: brew install $tool"
    exit 1
  fi
done
echo "All tools found"
```

If any tool is missing, tell the user to install it with `brew install <tool>`
and stop. Do not attempt to proceed without all three.

## Output directory

Default: `~/Demos/`

Files are named `{purpose}-{date}-{sequence}.{ext}`:
- `demo-2025-03-21-001.cast` — raw recording
- `demo-2025-03-21-001.gif` — GIF output
- `demo-2025-03-21-001.mp4` — video output

Intermediate files (`.cast` after conversion, temp frames) are cleaned up unless
`--keep` is passed.

## Workflows

### 1. Record a terminal session

```bash
asciinema rec ~/Demos/{name}-$(date +%Y-%m-%d-%H%M%S).cast
```

Press `Ctrl+D` or `exit` to stop recording. The `.cast` file is the raw input
for all downstream workflows.

**Tips for good recordings:**
- Type slowly and deliberately — pauses can be trimmed later
- Use a large terminal window (at least 100×30) for readability
- Avoid sensitive info — everything is captured
- Use a light or dark theme consistently throughout

### 2. Convert to GIF

Two quality presets:

**Quick** (small file, good for Slack/PR comments):
```bash
agg --theme=gruvbox-dark --speed=1.5 --idle-time-limit=1 --font-size=14 \
  --line-height=1.3 --cols=80 --rows=20 \
  input.cast output.gif
```

**Presentation** (high quality, good for docs/README):
```bash
agg --theme=gruvbox-dark --speed=1.0 --idle-time-limit=0.5 --font-size=16 \
  --line-height=1.4 --cols=100 --rows=30 --renderer=resvg \
  input.cast output.gif
```

### 3. Convert to video (MP4)

Two-step: agg generates a temp GIF, ffmpeg wraps it:

```bash
agg --theme=gruvbox-dark --speed=1.0 --idle-time-limit=0.5 --font-size=16 \
  --line-height=1.4 --cols=100 --rows=30 --renderer=resvg \
  input.cast /tmp/_demo_temp.gif

ffmpeg -i /tmp/_demo_temp.gif -movflags faststart \
  -pix_fmt yuv420p -vf "scale=trunc(iw/2)*2:trunc(ih/2)*2" \
  -c:v libx264 -preset medium -crf 18 \
  output.mp4
```

### 4. Split-screen comparison

Side-by-side of terminal vs result output. Requires two `.cast` files or a
`.cast` and a separate screen recording:

```bash
# Record terminal on left, result on right
# First, record both halves separately
asciinema rec left.cast
# ... do the thing ...
# exit

asciinema rec right.cast
# ... show the result ...
# exit

# Convert both to GIF
agg left.cast left.gif
agg right.cast right.gif

# Combine side-by-side with a border
ffmpeg -i left.gif -i right.gif \
  -filter_complex "[0:v]pad=iw+10:ih:color=black[left]; \
   [left][1:v]hstack=inputs=2" \
  split-comparison.gif
```

### 5. Add captions/overlays

Add text overlays to a demo video:

```bash
ffmpeg -i input.mp4 \
  -vf "drawtext=text='Step 1: Install':fontsize=24:fontcolor=white: \
       x=(w-text_w)/2:y=h-60:box=1:boxcolor=black@0.5:boxborderw=10" \
  -c:a copy captioned.mp4
```

For multi-step captions, create a complex filter with timed drawtext:

```bash
ffmpeg -i input.mp4 \
  -vf "drawtext=text='Installing...':fontsize=24:fontcolor=white: \
       x=(w-text_w)/2:y=h-60:enable='between(t,0,2)':box=1:boxcolor=black@0.5, \
       drawtext=text='Configuring...':fontsize=24:fontcolor=white: \
       x=(w-text_w)/2:y=h-60:enable='between(t,2,5)':box=1:boxcolor=black@0.5" \
  captioned.mp4
```

### 6. Trim a recording

Cut the beginning or end of a `.cast` file (asciinema native format):

```bash
# Trim first 5 seconds
asciinema rec trimmed.cast
# Or edit the .cast file directly — it's JSON:
# Remove entries from the `output` array where `time` < threshold
```

For GIF/MP4 trimming, use ffmpeg:

```bash
# Trim GIF: keep from 2s to 10s
ffmpeg -i input.gif -ss 2 -t 8 -vf "fps=10,scale=800:-1:flags=lanczos" \
  trimmed.gif

# Trim MP4: keep from 2s to 10s
ffmpeg -i input.mp4 -ss 2 -t 8 -c copy trimmed.mp4
```

### 7. Speed adjustment

Speed up or slow down a recording:

```bash
# 2x speed via agg
agg --speed=2.0 input.cast output.gif

# 2x speed via ffmpeg (for MP4)
ffmpeg -i input.mp4 -filter:v "setpts=PTS/2" -filter:a "atempo=2.0" \
  fast.mp4
```

## Quality presets reference

| Preset | agg flags | Use case |
|--------|-----------|----------|
| quick | `--speed=1.5 --idle-time-limit=1 --font-size=14 --cols=80 --rows=20` | Slack, PR comments |
| presentation | `--speed=1.0 --idle-time-limit=0.5 --font-size=16 --cols=100 --rows=30 --renderer=resvg` | Docs, README |
| video | agg + ffmpeg libx264 CRF 18 | YouTube, presentations |

## Troubleshooting

### "asciicast parse error" / "invalid escape"
The `.cast` file is malformed JSON. This usually happens when escape sequences
like `\033` are used instead of proper JSON ``. Fix by regenerating the
.cast file with `asciinema rec` (it produces valid JSON natively), or use a
Python script to write the file with `json.dumps()`.

### agg "invalid value for '--theme'"
`--theme=auto` is not valid. Use one of: `asciinema`, `dracula`, `github-dark`,
`github-light`, `kanagawa`, `kanagawa-dragon`, `kanagawa-light`, `monokai`,
`nord`, `solarized-dark`, `solarized-light`, `gruvbox-dark`.

### agg "renderer=resvg" fails
The `resvg` renderer requires the resvg library. Fall back to the default
renderer by omitting `--renderer`. The default renderer works fine for most
cases — resvg only matters for sharp text at large sizes.

### GIF file is too large
Reduce size with: smaller `--cols`/`--rows`, higher `--speed`, higher
`--idle-time-limit` (skips idle gaps), or lower `--font-size`.

### GIF file is too small / unreadable
Increase with: larger `--cols`/`--rows`, lower `--speed`, lower
`--idle-time-limit`, or larger `--font-size`.

### ffmpeg "pixel format" errors
Add `-pix_fmt yuv420p` to the ffmpeg command. This is required for broad
compatibility with video players and browsers.

### ffmpeg "filter_complex" syntax errors
The filter graph is whitespace-sensitive. Put the entire filter in one
argument: `-filter_complex "[0:v]pad=iw+10:ih:color=black[left];[left][1:v]hstack=inputs=2"`
— no line breaks or extra spaces inside the brackets.

### Recording looks wrong (wrong colors, missing characters)
The terminal theme in agg doesn't match your terminal. Change `--theme` to
match. If using a custom terminal theme, try `--theme=asciinema` which uses
the terminal's own color scheme.

### Recording is too long with dead air
Use `--speed=2.0` or higher to speed up the whole recording, or
`--idle-time-limit=0.2` to cut long pauses to 0.2s each.

### "command not found: asciinema/agg/ffmpeg"
Run the validation step at the top of this skill. Install missing tools with
`brew install <tool>`.

## Cleanup

Intermediate `.cast` files and temp GIFs are removed after successful conversion
unless the user passes `--keep`. The final output file is always kept.

## Common patterns

**Full pipeline (record → GIF):**
```bash
asciinema rec ~/Demos/demo-$(date +%Y-%m-%d-%H%M%S).cast
# ... record ...
agg --theme=gruvbox-dark --speed=1.5 --idle-time-limit=1 \
  ~/Demos/demo-*.cast ~/Demos/demo-$(date +%Y-%m-%d).gif
```

**Full pipeline (record → MP4):**
```bash
asciinema rec ~/Demos/demo-$(date +%Y-%m-%d-%H%M%S).cast
# ... record ...
agg --theme=gruvbox-dark --speed=1.0 --idle-time-limit=0.5 --renderer=resvg \
  ~/Demos/demo-*.cast /tmp/_temp.gif
ffmpeg -i /tmp/_temp.gif -movflags faststart -pix_fmt yuv420p \
  -vf "scale=trunc(iw/2)*2:trunc(ih/2)*2" -c:v libx264 -crf 18 \
  ~/Demos/demo-$(date +%Y-%m-%d).mp4
rm /tmp/_temp.gif
```
