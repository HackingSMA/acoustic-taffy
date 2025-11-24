# Acoustic Taffy

## Overview

Acoustic Taffy is an audio process that uses physical space as a transformation function. The system plays an audio file through speakers, records it through a microphone, and feeds that recording into the next pass. Like folding taffy, the same simple operation is repeated until the result is completely transformed.

The entire playback chain (digital to analog conversion, speakers, air, room acoustics, microphone, and analog to digital conversion) acts as a filter that subtly colors the sound. Over many iterations, these small changes accumulate, amplifying resonances and artifacts and gradually reshaping the source into something new.

This iterative transformation process is conceptually related to Alvin Lucier's 1969 composition [*I Am Sitting in a Room*](https://en.wikipedia.org/wiki/I_Am_Sitting_in_a_Room), which similarly reveals how a room's acoustics imprint themselves onto sound through repeated playback and re-recording.

## How It Works

1. **Play** audio through speakers while **recording** with a microphone
2. **Normalize** the recorded audio to a consistent level
3. **Repeat** using the recorded audio as input

Each iteration imprints the characteristics of your physical space (room resonances, speaker coloration, microphone response) onto the audio. Over many iterations, these subtle colorations compound into dramatic transformations.

## Installation

Run the setup script to create a virtual environment and install dependencies:

```bash
./setup_venv.sh
source venv/bin/activate
```

## Usage

### Commands

```bash
taffy list-devices   # List available audio devices
taffy setup          # Calibrate hardware gain levels
taffy capture        # Run the main iteration loop
taffy export         # Concatenate iteration files
taffy waterfall      # Generate frequency evolution visualization
```

### List Available Audio Devices

```bash
taffy list-devices
```

### Setup Mode (Calibration)

Before running iterations, use setup mode to calibrate your hardware gain levels:

```bash
taffy setup --input your_audio.wav
```

This repeatedly plays and records your audio, displaying the normalization required each cycle. Adjust your hardware input/output gains until the normalization value approaches 0 dB (unity gain).

Press Ctrl+C to exit setup mode.

### Running Iterations

```bash
# Basic usage with defaults (1000 iterations)
taffy capture --input your_audio.wav

# Specify number of iterations and output directory
taffy capture --input your_audio.wav --iterations 500 --output-dir my_output/

# Use a specific audio device
taffy capture --input your_audio.wav --device "USB Audio"

# Reset and start fresh
taffy capture --reset --input your_audio.wav
```

The script can be interrupted with Ctrl+C and resumed later. It will continue from the last completed iteration using the saved parameters.

#### Session Persistence

Capture sessions are persisted in `params.yaml` in the output directory. This file stores all capture parameters and computed values (like the measured system delay).

- **Resume**: When resuming, parameters are loaded from `params.yaml`. CLI arguments are ignored (with a warning if they conflict).
- **Reset**: The `--reset` flag clears all wav files and `params.yaml`, then starts fresh. Saved parameters are used as defaults, which can be overridden by CLI arguments.

### Export Mode

After running iterations, create a single audio file that documents the transformation. Files are placed at intervals of `original_length + pause`, with overlapping tails summed together:

```bash
# Export all iterations
taffy export

# Export every 10th iteration
taffy export --skip 10

# Export in reverse order with 0.5s spacing between file starts
taffy export --order reverse --pause 0.5

# Custom output filename
taffy export --output transformation.wav
```

### Waterfall Mode

Generate a spectrogram showing how the frequency content evolves across iterations:

```bash
# Generate waterfall from all iterations
taffy waterfall

# Use every 5th iteration
taffy waterfall --skip 5

# Adjust frequency range and dynamic range
taffy waterfall --min-freq 20 --db-range 60

# Custom output filename
taffy waterfall --output spectrum.png
```

## Command Reference

### `taffy setup`

| Option | Default | Description |
|--------|---------|-------------|
| `--input` | `input.wav` | Input audio file |
| `--sample-rate` | `44100` | Sample rate in Hz |
| `--normalize` | `-6` | Normalization level in dBFS |
| `--tail` | `0.25` | Tail duration in seconds |
| `--max-delay` | `1.0` | Maximum expected system delay in seconds |
| `--buffer-size` | `512` | Audio buffer size in samples |
| `--device` | system default | Audio device index or name |
| `--channels` | `2` | Number of audio channels |

### `taffy capture`

| Option | Default | Description |
|--------|---------|-------------|
| `--input` | `input.wav` | Input audio file |
| `--output-dir` | `output/` | Output directory for iteration files |
| `--iterations` | `1000` | Number of iterations to perform |
| `--sample-rate` | `44100` | Sample rate in Hz |
| `--normalize` | `-6` | Normalization level in dBFS |
| `--tail` | `0.25` | Tail duration in seconds (for reverb decay) |
| `--max-delay` | `1.0` | Maximum expected system delay in seconds |
| `--buffer-size` | `512` | Audio buffer size in samples |
| `--device` | system default | Audio device index or name |
| `--channels` | `2` | Number of audio channels |
| `--reset` | | Clear output directory before starting |
| `--debug` | | Enable debug mode (writes diagnostic files) |

### `taffy export`

| Option | Default | Description |
|--------|---------|-------------|
| `--output-dir` | `output/` | Output directory containing iteration files |
| `--output` | `export.wav` | Output filename for concatenated audio |
| `--order` | `forward` | Order: `forward` or `reverse` |
| `--pause` | `0.1` | Additional spacing between file starts in seconds |
| `--skip` | `1` | Use every nth file |

### `taffy waterfall`

| Option | Default | Description |
|--------|---------|-------------|
| `--output-dir` | `output/` | Output directory containing iteration files |
| `--output` | `waterfall.png` | Output filename for waterfall image |
| `--skip` | `1` | Use every nth file |
| `--min-freq` | `10` | Minimum frequency in Hz |
| `--db-range` | `80` | Dynamic range in dB (from peak) |

## Output Files

- All iteration files are 32-bit floating point WAV (channel count set by `--channels`)
- Files are sequentially numbered: `0.wav`, `1.wav`, `2.wav`, etc.
- Each iteration grows by `--tail` seconds (accumulating reverb tails)
- `params.yaml` stores session parameters and computed values
- Logs are written to both stdout and `log.txt`
