# Acoustic Taffy

## Overview

Acoustic Taffy is an iterative audio transformation process that uses physical space as a transformation function. The system plays an audio file through speakers, records it back through a microphone, and repeats this process hundreds or thousands of times. Like folding taffy, each iteration applies the same simple transformation, but the cumulative effect creates something unrecognizable from the original.

The physical round-trip through digital-to-analog conversion, speakers, air, room acoustics, microphone, and analog-to-digital conversion acts as a filter that subtly colors the audio. Repeated iteration amplifies room resonances, introduces artifacts, and gradually transforms the source material into something entirely new.

## How It Works

1. **Play** audio through speakers while **recording** with a microphone
2. **Normalize** the recorded audio to a consistent level
3. **Repeat** using the recorded audio as input

Each iteration imprints the characteristics of your physical space (room resonances, speaker coloration, microphone response) onto the audio. Over hundreds of iterations, these subtle colorations compound into dramatic transformations.

## Installation

Run the setup script to create a virtual environment and install dependencies:

```bash
./setup_venv.sh
source venv/bin/activate
```

## Usage

### List Available Audio Devices

```bash
python taffy.py --list-devices
```

### Setup Mode (Calibration)

Before running iterations, use setup mode to calibrate your hardware gain levels:

```bash
python taffy.py --setup --input your_audio.wav
```

This repeatedly plays and records your audio, displaying the normalization required each cycle. Adjust your hardware input/output gains until the normalization value approaches 0 dB (unity gain).

Press Ctrl+C to exit setup mode.

### Running Iterations

```bash
# Basic usage with defaults (1000 iterations)
python taffy.py --input your_audio.wav

# Specify number of iterations and output directory
python taffy.py --input your_audio.wav --iterations 500 --output-dir my_output/

# Use a specific audio device
python taffy.py --input your_audio.wav --device "USB Audio"
```

The script can be interrupted with Ctrl+C and resumed later—it will continue from the last completed iteration.

### Export Mode

After running iterations, create a single audio file that documents the transformation:

```bash
# Export all iterations
python taffy.py --export

# Export every 10th iteration
python taffy.py --export --export-skip 10

# Export in reverse order with 0.5s pause between files
python taffy.py --export --export-order reverse --export-pause 0.5

# Custom output filename
python taffy.py --export --export-output transformation.wav
```

### Reset and Start Fresh

```bash
python taffy.py --reset --input your_audio.wav
```

## Command Line Options

| Option | Default | Description |
|--------|---------|-------------|
| `--input` | `input.wav` | Input audio file |
| `--output-dir` | `output/` | Output directory for iteration files |
| `--iterations` | `1000` | Number of iterations to perform |
| `--sample-rate` | `44100` | Sample rate in Hz |
| `--normalize` | `-6` | Normalization level in dBFS |
| `--tail` | `1.0` | Tail duration in seconds (for reverb decay) |
| `--max-delay` | `1.0` | Maximum expected system delay in seconds |
| `--buffer-size` | `512` | Audio buffer size in samples |
| `--device` | system default | Audio device index or name |
| `--list-devices` | | List available audio devices and exit |
| `--setup` | | Run in setup mode for gain calibration |
| `--reset` | | Clear output directory before starting |
| `--export` | | Run in export mode |
| `--export-output` | `export.wav` | Output filename for export |
| `--export-order` | `forward` | Order: `forward` or `reverse` |
| `--export-pause` | `0.1` | Silence between files in seconds |
| `--export-skip` | `1` | Use every nth file |

## Hardware Recommendations

- **Use the same device for input and output** — this ensures a shared clock for sample-accurate synchronization
- **USB audio interfaces** are recommended, especially for Raspberry Pi deployments
- Built-in audio is acceptable for testing but may have lower quality
- The device must support **duplex mode** (simultaneous input and output)

For Raspberry Pi or unattended operation:
- Raspberry Pi 3B+ or newer
- Dedicated USB audio interface
- Adequate power supply to prevent USB audio dropouts
- Consider increasing `--buffer-size` for stability

## Output Files

- All iteration files are 32-bit floating point stereo WAV
- Files are sequentially numbered: `0.wav`, `1.wav`, `2.wav`, etc.
- All files have identical length for sample-accurate alignment
- Logs are written to both stdout and `log.txt`
