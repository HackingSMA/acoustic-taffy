# Acoustic Taffy

## Overview

Acoustic Taffy is an iterative audio transformation process that uses physical space as a transformation function. The system plays an audio file through speakers, records it back through a microphone, and repeats this process hundreds or thousands of times. Like folding taffy, each iteration applies the same simple transformation, but the cumulative effect creates something unrecognizable from the original.

The physical round-trip through digital-to-analog conversion, speakers, air, room acoustics, microphone, and analog-to-digital conversion acts as a filter that subtly colors the audio. Repeated iteration amplifies room resonances, introduces artifacts, and gradually transforms the source material into something entirely new.

## Project Setup

### Installation

Run the setup script to create a virtual environment and install dependencies:

```bash
./setup_venv.sh
```

This will:

- Create a `venv/` directory (if it doesn't exist)
- Install all required Python packages

### Git Configuration

The following directories and files are excluded from version control:

- `venv/` - Python virtual environment
- `output/` - Default output directory for generated audio files
- `log.txt` - Runtime log file

## Implementation Plan

### Core Script: taffy.py

**Command Line Interface**

- Use argparse for all arguments
- All arguments optional with sensible defaults
- Platform-agnostic implementation where possible

**Arguments**

- `--input`: Input audio file (default: `input.wav`)
- `--output-dir`: Output directory (default: `output/`)
- `--iterations`: Number of iterations to perform (default: `1000`)
- `--sample-rate`: Sample rate in Hz (default: `44100`)
- `--normalize`: Normalization level in dBFS (default: `-6`)
- `--tail`: Tail duration in seconds (default: `1.0`)
- `--max-delay`: Maximum expected system delay in seconds (default: `1.0`)
  - Used for recording 1.wav before delay is measured
  - If measured delay exceeds this value, script will fail
- `--buffer-size`: Audio buffer size in samples (default: `512`)
  - May need adjustment on Raspberry Pi for stability
- `--device`: Audio device index or name for simultaneous input/output (default: system default device)
  - Can list available devices with `--list-devices`
- `--setup`: Run in setup mode to test and adjust gain levels
  - Repeatedly plays input file and records it back
  - Computes and prints normalization required
  - Allows user to adjust hardware gains to approach unity
  - Press Ctrl+C to exit
- `--export`: Run in export mode to concatenate iteration files
  - `--export-output`: Output filename for concatenated audio (default: `export.wav`)
  - `--export-order`: Order of concatenation, `forward` or `reverse` (default: `forward`)
  - `--export-pause`: Silent interval between files in seconds (default: `0.1`)
  - `--export-skip`: Use every nth file (default: `1` - use all files)
    - For reverse order, starts at highest file number that's divisible by n and lands back at 0

**Output Format**

- 32-bit floating point stereo WAV files
- Sequential numbering: `0.wav`, `1.wav`, `2.wav`, etc.
- All files have the same length (`original_length + tail`), aligned sample-accurately

### Process Flow

**Setup Mode (--setup flag)** When running in setup mode:

1. Load input file
2. Play through audio hardware while simultaneously recording
   - Recording duration: `max_delay + input_length + tail`
3. Compute required normalization to reach target dBFS
4. Print normalization value (gain/attenuation in dB)
5. Wait briefly, then repeat from step 2
6. Continue until user presses Ctrl+C

This mode helps users adjust their hardware input/output gains to achieve near-unity normalization, indicating a properly calibrated system.

**Export Mode (--export flag)** When running in export mode:

1. Scan output directory for numbered .wav files
2. Determine file sequence based on `--export-skip` parameter
   - If skip=1: use all files (0, 1, 2, 3, ...)
   - If skip=n: use every nth file (0, n, 2n, 3n, ...)
3. Order files according to `--export-order`:
   - `forward`: 0.wav → highest numbered file
   - `reverse`: highest file (that's divisible by skip and reaches 0) → 0.wav
4. Concatenate selected files with silence between each:
   - Insert `--export-pause` seconds of silence between files
5. Write concatenated result to `--export-output` file
6. Print summary (number of files used, total duration, output filename)

This mode allows users to create a single audio file that documents the transformation process.

**Normal Operation Mode**

**Initialization**

1. Parse command line arguments
2. Create output directory if it doesn't exist
3. Check if output directory is empty
4. If empty or non-existent:
   - Load input file (any format/sample rate/channel count)
   - Convert to 32-bit float stereo at target sample rate if needed
   - Normalize to specified dBFS level (print gain/attenuation applied)
   - Append `tail` seconds of silence
   - Write as `0.wav` (length: `original_length + tail`)
   - Print original file length in samples and seconds
5. If directory contains files:
   - Ignore input file
   - Find the highest numbered .wav file in sequence
   - Load `0.wav` and derive original length (file length minus tail)

**Note on measurements**: All timing parameters (original length, delay) are always measured fresh, never cached. This ensures deterministic behavior across runs.

**Iteration Loop** For each iteration from current_number + 1 to target_iterations:

1. Load the most recent file (highest numbered .wav)
2. Normalize to specified dBFS level (print gain/attenuation applied)
3. Play through audio hardware while simultaneously recording
   - For file `1.wav`: record for `max_delay + original_length + tail`
   - For files `2.wav` and onwards: record for `delay + original_length + tail`
4. Process recorded audio:
   - If this is file `1.wav`:
     - Perform cross-correlation with mono-summed `0.wav` and `1.wav`
     - Measure and print system delay in samples and seconds
     - Verify delay does not exceed `max_delay` (fail if it does)
     - Trim first `delay` samples from recording
   - For files `2.wav` onwards:
     - Trim first `delay` samples from recording
   - Result: all files have length `original_length + tail`
5. Write to output directory with incremented number

**Delay Measurement (occurs once, after recording 1.wav)**

- Mono sum both channels of `0.wav` and raw `1.wav` (before trimming)
- Perform cross-correlation between mono-summed signals
  - Search only within first `max_delay` seconds of recording
  - Prevents false matches from repeating patterns in source material
- Find peak correlation to determine sample-accurate delay
- Print measured delay in both samples and seconds
- Verify delay ≤ max_delay parameter (exit with error if exceeded)
- Trim `delay` samples from beginning of `1.wav`
- Use this delay value for trimming all subsequent recordings

**Resume Capability**

- Script can be interrupted and restarted
- On restart, detects last file number and continues from there
- Can be reinvoked with higher iteration count to extend sequence
- On resume, delay is re-measured via a test play/record cycle

### Technical Components

**Setup and Configuration**

- `setup_venv.sh`: Shell script for environment setup
- `.gitignore`: Excludes `venv/` and `output/`
- Virtual environment management

**Audio I/O**

- Library: **sounddevice** (wrapper around PortAudio)
- Simultaneous duplex playback and recording using callback-based approach
- Single audio device for both input and output (shared clock domain)
- Buffer size: 512 samples (configurable via `--buffer-size`)
  - May require larger values on Raspberry Pi for stability
  - Smaller values reduce latency but increase dropout risk
- Device selection:
  - Command line argument to specify device by index or name
  - Automatic selection of system default device if not specified
  - `--list-devices` flag to enumerate available audio devices
- Sample-accurate synchronization between playback and recording

**Platform Support**

- Linux: ALSA backend
- macOS: CoreAudio backend
- Windows: WASAPI backend
- Raspberry Pi: USB audio interfaces recommended (built-in audio acceptable for testing)

**Sample Accuracy Requirements**

- Same device for input and output ensures shared clock
- Fixed buffer sizes across all iterations
- Consistent sample rate throughout
- Cross-correlation measures constant system delay
- Delay remains identical across iterations (same hardware/settings)

**Signal Processing**

- Input file format conversion:
  - Resample to target sample rate if needed
  - Convert mono to stereo (duplicate channel) if needed
  - Convert to 32-bit float if needed
- Peak normalization to dBFS:
  - Find maximum absolute amplitude across both channels
  - Calculate gain to reach target dBFS level
  - Apply same gain to both channels
  - Print gain/attenuation value applied
- Mono sum for cross-correlation (stereo to mono conversion)
- Cross-correlation for delay measurement (search within max_delay window)
- Sample-accurate trimming and alignment
- File concatenation (export mode):
  - Concatenate multiple WAV files with silent intervals
  - Generate silence at target sample rate and bit depth

**File Management**

- WAV file reading/writing (32-bit float, stereo)
- Sequential file numbering
- Directory creation and file enumeration
- Logging to both stdout and `log.txt`
- All measurements and operations logged with timestamps

### Implementation Phases

**Phase 0: Project Infrastructure**

- Create `setup_venv.sh` script
- Create `.gitignore`
- Identify and document required Python packages

**Phase 1: Basic File I/O and Logging**

- Argument parsing with argparse
- Logging infrastructure (stdout + log.txt)
- WAV file reading (scipy.io.wavfile or soundfile)
- Directory management

**Phase 2: Audio Hardware Interface - Device Selection**

- Implement `--list-devices` flag to enumerate available audio devices
- Device selection logic (by index, name, or default)
- Validate device supports duplex mode and requested sample rate
- Test basic playback and recording separately

**Phase 3: Setup Mode Implementation**

- Load input file
- Implement duplex stream with sounddevice
- Play and record simultaneously
- Compute normalization required (without applying it)
- Print normalization value
- Loop until Ctrl+C
- **This provides immediate feedback for hardware calibration**

**Phase 4: Normalization**

- Peak detection across both channels
- Gain calculation for target dBFS
- Apply gain to both channels
- Log applied normalization

**Phase 5: WAV File Writing**

- Write 32-bit float stereo WAV files
- Sequential file numbering
- Integration with output directory management

**Phase 6: Delay Measurement**

- Mono sum implementation
- Cross-correlation implementation
- Peak finding for delay detection
- Validation against max_delay parameter

**Phase 7: Main Iteration Loop**

- File sequence detection and resume logic
- Special handling for 0.wav, 1.wav, and subsequent files
- Sample-accurate trimming
- Progress reporting

**Phase 8: Testing and Refinement**

- Platform testing (Linux, macOS, Windows, Raspberry Pi)
- Error handling and edge cases
- Performance optimization
- Documentation of typical delay values and buffer sizes

**Phase 9: Export Mode**

- File sequence scanning and selection with skip parameter
- Forward/reverse ordering logic
- Silence generation
- File concatenation
- Summary reporting
- Final integration testing

## Notes and Considerations

### Hardware Recommendations

**Audio Interface**

- Use the same device for both input and output (critical for sample accuracy)
- USB audio interfaces recommended for Raspberry Pi deployments
- Built-in audio acceptable for testing but may have lower quality/reliability
- Ensure device supports duplex mode (simultaneous input/output)

**For Remote/Unattended Operation**

- Raspberry Pi 3B+ or newer recommended
- Dedicated USB audio interface
- Sufficient power supply to prevent USB audio dropouts
- Consider buffer size adjustments for stability vs. latency trade-off

### Technical Details

- The delay measurement ensures that all files remain temporally aligned with the original audio content
- All timing measurements are computed fresh on each run (no caching)
- Normalization uses consistent gain across both channels to preserve stereo image
- The tail allows room reflections and reverb to fully decay before the next iteration
- Normalization prevents gradual volume drift across iterations
- 32-bit float format preserves dynamic range during iterative processing
- Resume capability allows for very long iteration sequences (10,000+)

**Export Mode Examples:**

- `--export --export-skip 10`: Creates a file with every 10th iteration (0, 10, 20, 30, ...)
- `--export --export-order reverse --export-skip 100`: Plays transformation in reverse using every 100th file
- `--export --export-pause 0.5`: Half-second pause between each file in the concatenation
- Export mode is useful for creating demonstration files or analyzing the transformation process

### Error Handling

The script will exit with an error if:

- Measured delay exceeds `max_delay` parameter
- Audio device becomes unavailable during operation
- Output directory contains corrupted or incomplete files

Setup mode allows users to calibrate their hardware gains by observing the normalization values printed during test runs.