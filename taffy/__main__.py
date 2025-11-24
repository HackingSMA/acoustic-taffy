#!/usr/bin/env python3
"""
Acoustic Taffy - Iterative audio transformation through physical space.
"""

import argparse
import logging
import os
import sys
from typing import Any, Optional

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import sounddevice as sd
import soundfile as sf
import yaml
from scipy import signal

matplotlib.use("Agg")  # Non-interactive backend for saving figures

PARAMS_FILENAME = "params.yaml"

# Parameters that are stored in params.yaml
CAPTURE_PARAMS = [
    "input",
    "output_dir",
    "iterations",
    "sample_rate",
    "channels",
    "normalize",
    "tail",
    "max_delay",
    "buffer_size",
    "device",
    "debug",
]

# Computed parameters stored in params.yaml
COMPUTED_PARAMS = [
    "original_length",
    "delay",
]


def load_params(output_dir: str) -> Optional[dict[str, Any]]:
    """Load parameters from params.yaml in the output directory."""
    params_path = os.path.join(output_dir, PARAMS_FILENAME)
    if not os.path.exists(params_path):
        return None
    with open(params_path, "r") as f:
        return yaml.safe_load(f)


def save_params(output_dir: str, params: dict[str, Any]) -> None:
    """Save parameters to params.yaml in the output directory."""
    params_path = os.path.join(output_dir, PARAMS_FILENAME)
    with open(params_path, "w") as f:
        yaml.dump(params, f, default_flow_style=False, sort_keys=False)


def check_conflicting_params(
    args: argparse.Namespace,
    saved_params: dict[str, Any],
    logger: logging.Logger,
) -> None:
    """Warn if any CLI arguments conflict with saved parameters."""
    # Get the default values from argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", default="input.wav")
    parser.add_argument("--output-dir", default="output/")
    parser.add_argument("--iterations", type=int, default=1000)
    parser.add_argument("--sample-rate", type=int, default=44100)
    parser.add_argument("--channels", type=int, default=2)
    parser.add_argument("--normalize", type=float, default=-6.0)
    parser.add_argument("--tail", type=float, default=0.25)
    parser.add_argument("--max-delay", type=float, default=1.0)
    parser.add_argument("--buffer-size", type=int, default=512)
    parser.add_argument("--device", default=None)
    parser.add_argument("--debug", action="store_true")
    defaults = vars(parser.parse_args([]))

    # Check each parameter
    for param in CAPTURE_PARAMS:
        arg_key = param.replace("_", "-")
        arg_value = getattr(args, param.replace("-", "_"), None)
        saved_value = saved_params.get(param)

        # Skip if not in saved params
        if saved_value is None:
            continue

        # Check if CLI value differs from default AND differs from saved
        default_value = defaults.get(param.replace("-", "_"))
        if arg_value != default_value and arg_value != saved_value:
            logger.warning(
                f"Ignoring --{arg_key}={arg_value} (using saved value: {saved_value})"
            )


def setup_logging(output_dir: str) -> logging.Logger:
    """Configure logging to both stdout and log.txt in the output directory."""
    logger = logging.getLogger("taffy")
    logger.setLevel(logging.INFO)
    logger.handlers.clear()

    formatter = logging.Formatter("%(asctime)s - %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # File handler (in current directory, not output_dir, per README)
    file_handler = logging.FileHandler("log.txt", mode="a")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


def parse_args() -> argparse.Namespace:
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Acoustic Taffy - Iterative audio transformation through physical space.",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    subparsers = parser.add_subparsers(dest="command", help="Available commands")

    # list-devices command
    list_devices_parser = subparsers.add_parser(
        "list-devices",
        help="List available audio devices",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )

    # setup command
    setup_parser = subparsers.add_parser(
        "setup",
        help="Run in setup mode to test and adjust gain levels",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    setup_parser.add_argument("--input", default="input.wav", help="Input audio file")
    setup_parser.add_argument("--sample-rate", type=int, default=44100, help="Sample rate in Hz")
    setup_parser.add_argument("--channels", type=int, default=2, help="Number of audio channels")
    setup_parser.add_argument("--normalize", type=float, default=-6.0, help="Normalization level in dBFS")
    setup_parser.add_argument("--tail", type=float, default=0.25, help="Tail duration in seconds")
    setup_parser.add_argument("--max-delay", type=float, default=1.0, help="Maximum expected system delay in seconds")
    setup_parser.add_argument("--buffer-size", type=int, default=512, help="Audio buffer size in samples")
    setup_parser.add_argument("--device", default=None, help="Audio device index or name")

    # capture command
    capture_parser = subparsers.add_parser(
        "capture",
        help="Run the main iteration loop",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    capture_parser.add_argument("--input", default="input.wav", help="Input audio file")
    capture_parser.add_argument("--output-dir", default="output/", help="Output directory")
    capture_parser.add_argument("--iterations", type=int, default=1000, help="Number of iterations to perform")
    capture_parser.add_argument("--sample-rate", type=int, default=44100, help="Sample rate in Hz")
    capture_parser.add_argument("--channels", type=int, default=2, help="Number of audio channels")
    capture_parser.add_argument("--normalize", type=float, default=-6.0, help="Normalization level in dBFS")
    capture_parser.add_argument("--tail", type=float, default=0.25, help="Tail duration in seconds")
    capture_parser.add_argument("--max-delay", type=float, default=1.0, help="Maximum expected system delay in seconds")
    capture_parser.add_argument("--buffer-size", type=int, default=512, help="Audio buffer size in samples")
    capture_parser.add_argument("--device", default=None, help="Audio device index or name")
    capture_parser.add_argument("--reset", action="store_true", help="Clear output directory and start fresh")
    capture_parser.add_argument("--debug", action="store_true", help="Enable debug mode (writes diagnostic files to debug/)")

    # export command
    export_parser = subparsers.add_parser(
        "export",
        help="Concatenate iteration files into a single audio file",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    export_parser.add_argument("--output-dir", default="output/", help="Output directory containing iteration files")
    export_parser.add_argument("--output", default="export.wav", help="Output filename for concatenated audio")
    export_parser.add_argument("--order", choices=["forward", "reverse"], default="forward", help="Order of concatenation")
    export_parser.add_argument("--pause", type=float, default=0.1, help="Silent interval between files in seconds")
    export_parser.add_argument("--skip", type=int, default=1, help="Use every nth file")

    # waterfall command
    waterfall_parser = subparsers.add_parser(
        "waterfall",
        help="Generate a waterfall spectrogram from iteration files",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    waterfall_parser.add_argument("--output-dir", default="output/", help="Output directory containing iteration files")
    waterfall_parser.add_argument("--output", default="waterfall.png", help="Output filename for waterfall image")
    waterfall_parser.add_argument("--skip", type=int, default=1, help="Use every nth file")
    waterfall_parser.add_argument("--min-freq", type=float, default=10.0, help="Minimum frequency in Hz")
    waterfall_parser.add_argument("--db-range", type=float, default=80.0, help="Dynamic range in dB (from peak)")

    args = parser.parse_args()

    # Show help if no command provided
    if args.command is None:
        parser.print_help()
        sys.exit(0)

    return args


def ensure_output_dir(path: str, logger: logging.Logger) -> None:
    """Create output directory if it doesn't exist."""
    if not os.path.exists(path):
        os.makedirs(path)
        logger.info(f"Created output directory: {path}")


def find_wav_files(output_dir: str) -> list[int]:
    """Find all numbered .wav files in the output directory and return their numbers sorted."""
    numbers = []
    if not os.path.exists(output_dir):
        return numbers

    for filename in os.listdir(output_dir):
        if filename.endswith(".wav"):
            try:
                num = int(filename[:-4])
                numbers.append(num)
            except ValueError:
                continue

    return sorted(numbers)


def resolve_device(device_arg: Optional[str], logger: logging.Logger) -> Optional[int]:
    """
    Resolve device argument to a device index.

    Args:
        device_arg: Device index (as string), device name substring, or None for default
        logger: Logger instance

    Returns:
        Device index or None for system default
    """
    if device_arg is None:
        default_device = sd.default.device
        if isinstance(default_device, tuple):
            # default.device returns (input, output) tuple
            default_device = default_device[0]
        logger.info(f"Using default audio device: {default_device}")
        return None

    # Try to parse as integer index
    try:
        device_index = int(device_arg)
        devices = sd.query_devices()
        if device_index < 0 or device_index >= len(devices):
            logger.error(f"Device index {device_index} out of range (0-{len(devices) - 1})")
            sys.exit(1)
        logger.info(f"Using device index {device_index}: {devices[device_index]['name']}")
        return device_index
    except ValueError:
        pass

    # Try to find by name substring
    devices = sd.query_devices()
    matches = []
    for i, dev in enumerate(devices):
        if device_arg.lower() in dev["name"].lower():
            matches.append((i, dev))

    if len(matches) == 0:
        logger.error(f"No device found matching '{device_arg}'")
        logger.error("Available devices:")
        for i, dev in enumerate(devices):
            logger.error(f"  {i}: {dev['name']}")
        sys.exit(1)
    elif len(matches) > 1:
        logger.error(f"Multiple devices match '{device_arg}':")
        for i, dev in matches:
            logger.error(f"  {i}: {dev['name']}")
        logger.error("Please be more specific or use the device index")
        sys.exit(1)

    device_index, device_info = matches[0]
    logger.info(f"Using device {device_index}: {device_info['name']}")
    return device_index


def validate_device(
    device_index: Optional[int],
    channels: int,
    logger: logging.Logger,
) -> tuple[int, int]:
    """
    Validate that the device supports duplex mode with the requested channels.

    Args:
        device_index: Device index or None for default
        channels: Number of channels required for processing
        logger: Logger instance

    Returns:
        Tuple of (max_input_channels, max_output_channels) for the device
    """
    if device_index is None:
        # Check default input and output devices
        # sd.default.device can be a tuple, list, or single value
        default_device = sd.default.device
        if isinstance(default_device, (tuple, list)):
            default_input = default_device[0]
            default_output = default_device[1]
        else:
            default_input = default_output = default_device

        if default_input != default_output:
            logger.error(
                f"Default input device ({default_input}) differs from output device ({default_output}). "
                "Use --device to specify a single duplex device."
            )
            sys.exit(1)

        device_info = sd.query_devices(default_input)
        max_in = device_info["max_input_channels"]
        max_out = device_info["max_output_channels"]

        if max_in < channels:
            logger.error(f"Default device has only {max_in} input channel(s), need {channels}")
            sys.exit(1)
        if max_out < channels:
            logger.error(f"Default device has only {max_out} output channel(s), need {channels}")
            sys.exit(1)

        logger.info(
            f"Device validated: {max_in} in, {max_out} out, "
            f"default sr: {device_info['default_samplerate']} Hz"
        )
        return (max_in, max_out)
    else:
        device_info = sd.query_devices(device_index)
        max_in = device_info["max_input_channels"]
        max_out = device_info["max_output_channels"]

        if max_in < channels:
            logger.error(f"Device has only {max_in} input channel(s), need {channels}")
            sys.exit(1)
        if max_out < channels:
            logger.error(f"Device has only {max_out} output channel(s), need {channels}")
            sys.exit(1)

        logger.info(
            f"Device validated: {max_in} in, {max_out} out, "
            f"default sr: {device_info['default_samplerate']} Hz"
        )
        return (max_in, max_out)


def load_audio(
    filepath: str,
    target_sample_rate: int,
    target_channels: int,
    logger: logging.Logger,
) -> np.ndarray:
    """
    Load an audio file and convert to 32-bit float at the target sample rate and channel count.

    Returns a numpy array of shape (samples, channels) with dtype float32.
    Errors if the input file has fewer channels than requested.
    """
    logger.info(f"Loading audio file: {filepath}")

    # Read the file
    data, sample_rate = sf.read(filepath, dtype="float32")

    # Handle mono files (1D array)
    if data.ndim == 1:
        file_channels = 1
        data = data.reshape(-1, 1)
    else:
        file_channels = data.shape[1]

    logger.info(f"  Original: {sample_rate} Hz, {file_channels} channels, {len(data)} samples")

    # Check channel count
    if file_channels < target_channels:
        raise ValueError(
            f"Input file has {file_channels} channel(s) but {target_channels} required"
        )

    # Truncate to target channels if needed
    if file_channels > target_channels:
        data = data[:, :target_channels]
        logger.info(f"  Reduced to {target_channels} channels")

    # Resample if needed
    if sample_rate != target_sample_rate:
        num_samples = int(len(data) * target_sample_rate / sample_rate)
        data = signal.resample(data, num_samples)
        data = data.astype(np.float32)
        logger.info(f"  Resampled from {sample_rate} Hz to {target_sample_rate} Hz")

    logger.info(f"  Final: {target_sample_rate} Hz, {data.shape[0]} samples ({data.shape[0] / target_sample_rate:.3f}s)")

    return data


def compute_normalization_db(audio: np.ndarray, target_dbfs: float) -> float:
    """
    Compute the gain in dB needed to normalize audio to target dBFS.

    Args:
        audio: Audio data as numpy array
        target_dbfs: Target level in dBFS (e.g., -6.0)

    Returns:
        Gain in dB (positive = boost, negative = attenuate)
    """
    peak = np.max(np.abs(audio))
    if peak == 0:
        return 0.0

    current_dbfs = 20 * np.log10(peak)
    return target_dbfs - current_dbfs


def normalize_audio(audio: np.ndarray, target_dbfs: float, logger: logging.Logger) -> np.ndarray:
    """
    Normalize audio to target dBFS level.

    Args:
        audio: Audio data as numpy array (samples, 2)
        target_dbfs: Target level in dBFS (e.g., -6.0)
        logger: Logger instance

    Returns:
        Normalized audio as numpy array
    """
    gain_db = compute_normalization_db(audio, target_dbfs)
    gain_linear = 10 ** (gain_db / 20)

    normalized = audio * gain_linear
    logger.info(f"  Applied normalization: {gain_db:+.2f} dB (target: {target_dbfs} dBFS)")

    return normalized.astype(np.float32)


def write_wav(filepath: str, audio: np.ndarray, sample_rate: int, logger: logging.Logger) -> None:
    """
    Write audio to a WAV file (32-bit float stereo).

    Args:
        filepath: Output file path
        audio: Audio data as numpy array (samples, 2)
        sample_rate: Sample rate in Hz
        logger: Logger instance
    """
    sf.write(filepath, audio, sample_rate, subtype="FLOAT")
    logger.info(f"  Wrote: {filepath} ({len(audio)} samples, {len(audio) / sample_rate:.3f}s)")


def mono_sum(audio: np.ndarray) -> np.ndarray:
    """
    Convert stereo audio to mono by summing channels.

    Args:
        audio: Stereo audio (samples, 2)

    Returns:
        Mono audio (samples,)
    """
    if audio.ndim == 1:
        return audio
    return np.sum(audio, axis=1)


def measure_delay(
    reference: np.ndarray,
    recorded: np.ndarray,
    max_delay_samples: int,
    sample_rate: int,
    logger: logging.Logger,
    debug: bool = False,
    debug_label: str = "correlation",
) -> int:
    """
    Measure the delay between reference and recorded audio using cross-correlation.

    Args:
        reference: Original audio (samples, 2)
        recorded: Recorded audio (samples, 2)
        max_delay_samples: Maximum delay to search within
        sample_rate: Sample rate in Hz
        logger: Logger instance
        debug: If True, save cross-correlation graph to debug/
        debug_label: Label for the debug output file

    Returns:
        Delay in samples
    """
    # Convert to mono
    ref_mono = mono_sum(reference)
    rec_mono = mono_sum(recorded)

    # Only search within max_delay window of the recording
    # This prevents false matches from repeating patterns
    search_window = rec_mono[: max_delay_samples + len(ref_mono)]

    # Cross-correlate
    correlation = signal.correlate(search_window, ref_mono, mode="valid")

    # Find peak (convert to Python int for YAML serialization)
    delay = int(np.argmax(correlation))

    logger.info(f"  Measured delay: {delay} samples ({delay / sample_rate:.4f}s)")

    # Save debug graph if requested
    if debug:
        # Ensure debug directory exists
        debug_dir = "debug"
        if not os.path.exists(debug_dir):
            os.makedirs(debug_dir)

        # Create time axis in milliseconds
        time_ms = np.arange(len(correlation)) / sample_rate * 1000

        fig, ax = plt.subplots(figsize=(12, 6))
        ax.plot(time_ms, correlation, linewidth=0.5)
        ax.axvline(x=delay / sample_rate * 1000, color="r", linestyle="--", linewidth=0.5, label=f"Peak: {delay} samples ({delay / sample_rate * 1000:.2f} ms)")
        ax.set_xlabel("Delay (ms)")
        ax.set_ylabel("Cross-correlation")
        ax.set_title(f"Cross-correlation: {debug_label}")
        ax.legend()
        ax.grid(True, alpha=0.3)

        output_path = os.path.join(debug_dir, f"{debug_label}.png")
        fig.savefig(output_path, dpi=150, bbox_inches="tight")
        plt.close(fig)
        logger.info(f"  Debug: saved cross-correlation graph to {output_path}")

    return delay


def play_and_record(
    audio: np.ndarray,
    record_duration_samples: int,
    sample_rate: int,
    channels: int,
    device_channels: tuple[int, int],
    buffer_size: int,
    device_index: Optional[int],
    logger: logging.Logger,
) -> np.ndarray:
    """
    Play audio while simultaneously recording.

    Opens the stream with the device's full channel count to ensure proper
    channel isolation (avoiding mono-to-stereo duplication). Only the first
    `channels` channels are used for audio data; remaining channels get silence.

    Args:
        audio: Audio to play (samples, channels)
        record_duration_samples: Number of samples to record
        sample_rate: Sample rate in Hz
        channels: Number of audio channels to process/save
        device_channels: Tuple of (max_input_channels, max_output_channels) for the device
        buffer_size: Buffer size in samples
        device_index: Audio device index or None for default
        logger: Logger instance

    Returns:
        Recorded audio as numpy array (samples, channels)
    """
    device_in_channels, device_out_channels = device_channels

    # Prepare output buffer with device's full output channel count
    # Audio goes in first `channels` channels, rest is silence
    output_samples = max(len(audio), record_duration_samples)
    output_buffer = np.zeros((output_samples, device_out_channels), dtype=np.float32)
    output_buffer[: len(audio), :channels] = audio

    # Prepare input buffer for our channels only (we'll extract from device input)
    recorded = np.zeros((record_duration_samples, channels), dtype=np.float32)

    # Track position for callback
    state = {"play_pos": 0, "rec_pos": 0}

    def callback(indata, outdata, frames, time_info, status):
        if status:
            logger.warning(f"Audio callback status: {status}")

        # Play - output buffer already has zeros in unused channels
        play_end = min(state["play_pos"] + frames, len(output_buffer))
        frames_to_play = play_end - state["play_pos"]
        outdata[:frames_to_play] = output_buffer[state["play_pos"] : play_end]
        outdata[frames_to_play:] = 0  # Silence after audio ends
        state["play_pos"] = play_end

        # Record - only keep first `channels` channels
        rec_end = min(state["rec_pos"] + frames, len(recorded))
        frames_to_record = rec_end - state["rec_pos"]
        recorded[state["rec_pos"] : rec_end] = indata[:frames_to_record, :channels]
        state["rec_pos"] = rec_end

    # Run duplex stream with device's full channel counts
    with sd.Stream(
        samplerate=sample_rate,
        blocksize=buffer_size,
        device=device_index,
        channels=(device_in_channels, device_out_channels),
        dtype="float32",
        callback=callback,
    ):
        # Calculate duration and wait
        duration_seconds = record_duration_samples / sample_rate
        sd.sleep(int(duration_seconds * 1000) + 100)  # Add small buffer

    return recorded


def cmd_list_devices(args: argparse.Namespace) -> None:
    """Handle the list-devices command."""
    print(sd.query_devices())


def cmd_setup(args: argparse.Namespace) -> None:
    """Handle the setup command."""
    logger = setup_logging(".")
    logger.info("=" * 60)
    logger.info("Acoustic Taffy - Setup Mode")

    # Resolve and validate audio device
    device_index = resolve_device(args.device, logger)
    device_channels = validate_device(device_index, args.channels, logger)

    # Load input file
    if not os.path.exists(args.input):
        logger.error(f"Input file not found: {args.input}")
        sys.exit(1)

    audio = load_audio(args.input, args.sample_rate, args.channels, logger)
    input_length = len(audio)

    # Normalize the input audio (same as capture mode)
    audio = normalize_audio(audio, args.normalize, logger)

    # Calculate recording duration: max_delay + input_length + tail
    max_delay_samples = int(args.max_delay * args.sample_rate)
    tail_samples = int(args.tail * args.sample_rate)
    record_duration = max_delay_samples + input_length + tail_samples

    logger.info(f"Setup mode: Press Ctrl+C to exit")
    logger.info(f"  Input length: {input_length} samples ({input_length / args.sample_rate:.3f}s)")
    logger.info(f"  Recording duration: {record_duration} samples ({record_duration / args.sample_rate:.3f}s)")
    logger.info(f"  Target level: {args.normalize} dBFS")
    logger.info("")

    iteration = 0
    try:
        while True:
            iteration += 1
            logger.info(f"Setup iteration {iteration}...")

            # Play and record
            recorded = play_and_record(
                audio,
                record_duration,
                args.sample_rate,
                args.channels,
                device_channels,
                args.buffer_size,
                device_index,
                logger,
            )

            # Compute normalization needed
            norm_db = compute_normalization_db(recorded, args.normalize)
            peak = np.max(np.abs(recorded))
            peak_dbfs = 20 * np.log10(peak) if peak > 0 else float("-inf")

            logger.info(f"  Recorded peak: {peak_dbfs:.1f} dBFS")
            logger.info(f"  Normalization needed: {norm_db:+.1f} dB to reach {args.normalize} dBFS")

            if abs(norm_db) < 1.0:
                logger.info("  Status: GOOD - gain is near unity")
            elif norm_db > 0:
                logger.info(f"  Status: Recording is quiet - increase input gain or decrease output gain")
            else:
                logger.info(f"  Status: Recording is loud - decrease input gain or increase output gain")

            logger.info("")

            # Brief pause before next iteration
            sd.sleep(500)

    except KeyboardInterrupt:
        logger.info("")
        logger.info("Setup mode ended by user")


def cmd_capture(args: argparse.Namespace) -> None:
    """Handle the capture command."""
    # Ensure output directory exists first (needed for logging and params)
    if not os.path.exists(args.output_dir):
        os.makedirs(args.output_dir)

    logger = setup_logging(args.output_dir)
    logger.info("=" * 60)
    logger.info("Acoustic Taffy - Capture Mode")

    # Check for existing params.yaml
    saved_params = load_params(args.output_dir)
    params_path = os.path.join(args.output_dir, PARAMS_FILENAME)

    # Determine mode: fresh start, resume, or reset
    if args.reset:
        # Reset mode: use saved params as defaults, CLI overrides
        logger.info("Reset mode requested")

        # Delete existing wav files
        existing = find_wav_files(args.output_dir)
        if existing:
            logger.info(f"  Removing {len(existing)} wav files...")
            for num in existing:
                filepath = os.path.join(args.output_dir, f"{num}.wav")
                os.remove(filepath)

        # Delete existing params.yaml
        if os.path.exists(params_path):
            os.remove(params_path)
            logger.info(f"  Removed {PARAMS_FILENAME}")

        # Build new params: saved values as defaults, CLI overrides
        params = {}
        for param in CAPTURE_PARAMS:
            cli_value = getattr(args, param.replace("-", "_"), None)
            saved_value = saved_params.get(param) if saved_params else None
            # Use CLI value (it will be the default if not specified)
            params[param] = cli_value
        saved_params = None  # Treat as fresh start from here

    elif saved_params is not None:
        # Resume mode: use saved params, warn about conflicts
        logger.info("Resuming from existing session")
        check_conflicting_params(args, saved_params, logger)
        params = saved_params
        logger.info(f"  Loaded parameters from {PARAMS_FILENAME}")

    else:
        # Fresh start: use CLI args
        logger.info("Starting new capture session")

        # Defensively delete any stray wav files
        existing = find_wav_files(args.output_dir)
        if existing:
            logger.info(f"  Cleaning up {len(existing)} stray wav files...")
            for num in existing:
                filepath = os.path.join(args.output_dir, f"{num}.wav")
                os.remove(filepath)

        # Build params from CLI
        params = {}
        for param in CAPTURE_PARAMS:
            params[param] = getattr(args, param.replace("-", "_"), None)

    # Log effective parameters
    logger.info(f"  Parameters: {params}")

    # Extract parameters for use
    input_file = params["input"]
    output_dir = params["output_dir"]
    iterations = params["iterations"]
    sample_rate = params["sample_rate"]
    channels = params["channels"]
    normalize_level = params["normalize"]
    tail = params["tail"]
    max_delay = params["max_delay"]
    buffer_size = params["buffer_size"]
    device = params["device"]
    debug = params["debug"]

    # Computed params (may be loaded from saved)
    original_length = params.get("original_length")
    delay = params.get("delay")

    # Resolve and validate audio device
    device_index = resolve_device(device, logger)
    device_channels = validate_device(device_index, channels, logger)

    # Calculate timing values
    tail_samples = int(tail * sample_rate)
    max_delay_samples = int(max_delay * sample_rate)

    # Find existing files
    existing_files = find_wav_files(output_dir)

    # Initialize or continue
    if not existing_files:
        # Need to create 0.wav from input
        if not os.path.exists(input_file):
            logger.error(f"Input file not found: {input_file}")
            sys.exit(1)

        audio = load_audio(input_file, sample_rate, channels, logger)
        original_length = len(audio)
        logger.info(f"Original length: {original_length} samples ({original_length / sample_rate:.3f}s)")

        # Normalize
        audio = normalize_audio(audio, normalize_level, logger)

        # Append tail silence so 0.wav has same length as other files
        tail_silence = np.zeros((tail_samples, channels), dtype=np.float32)
        audio = np.vstack([audio, tail_silence])
        logger.info(f"  Added {tail_samples} samples ({tail}s) tail silence")

        # Write as 0.wav
        zero_path = os.path.join(output_dir, "0.wav")
        write_wav(zero_path, audio, sample_rate, logger)

        current_file = 0

        # Save original_length to params
        params["original_length"] = original_length

        # Measure delay upfront
        logger.info("Measuring system delay...")
        test_record_duration = max_delay_samples + original_length + tail_samples
        test_recorded = play_and_record(
            audio,
            test_record_duration,
            sample_rate,
            channels,
            device_channels,
            buffer_size,
            device_index,
            logger,
        )
        delay = measure_delay(
            audio,
            test_recorded,
            max_delay_samples,
            sample_rate,
            logger,
            debug=debug,
            debug_label="System Delay",
        )
        if delay > max_delay_samples:
            logger.error(
                f"Measured delay ({delay} samples, {delay / sample_rate:.4f}s) "
                f"exceeds max_delay ({max_delay_samples} samples, {max_delay}s)"
            )
            sys.exit(1)

        params["delay"] = delay
        save_params(output_dir, params)
        logger.info(f"  Saved parameters to {PARAMS_FILENAME}")
    else:
        # Resume from existing files
        current_file = existing_files[-1]
        logger.info(f"Found {len(existing_files)} existing files (0-{current_file})")

        # original_length should be in saved params
        if original_length is None:
            logger.error(f"Cannot resume: original_length not found in {PARAMS_FILENAME}")
            sys.exit(1)

        logger.info(f"Original length: {original_length} samples ({original_length / sample_rate:.3f}s)")

    # Handle delay (should always be set by now, but handle edge case)
    if delay is not None:
        logger.info(f"Using saved delay: {delay} samples ({delay / sample_rate:.4f}s)")
    else:
        # Shouldn't happen with current flow, but handle it by re-measuring
        logger.warning("Delay not found in params, measuring...")
        zero_path = os.path.join(output_dir, "0.wav")
        zero_audio, _ = sf.read(zero_path, dtype="float32")

        test_record_duration = max_delay_samples + original_length + tail_samples
        test_recorded = play_and_record(
            zero_audio,
            test_record_duration,
            sample_rate,
            channels,
            device_channels,
            buffer_size,
            device_index,
            logger,
        )
        delay = measure_delay(
            zero_audio,
            test_recorded,
            max_delay_samples,
            sample_rate,
            logger,
            debug=debug,
            debug_label="System Delay",
        )
        if delay > max_delay_samples:
            logger.error(
                f"Measured delay ({delay} samples, {delay / sample_rate:.4f}s) "
                f"exceeds max_delay ({max_delay_samples} samples, {max_delay}s)"
            )
            sys.exit(1)

        params["delay"] = delay
        save_params(output_dir, params)

    # Check if we've already reached the target
    if current_file >= iterations:
        logger.info(f"Already at iteration {current_file}, target is {iterations}")
        logger.info("Acoustic Taffy finished")
        return

    # Main iteration loop
    logger.info(f"Starting iteration loop: {current_file + 1} to {iterations}")

    try:
        for iteration in range(current_file + 1, iterations + 1):
            logger.info(f"Iteration {iteration}/{iterations}")

            # Load the most recent file (already normalized from previous iteration)
            prev_path = os.path.join(output_dir, f"{iteration - 1}.wav")
            audio = load_audio(prev_path, sample_rate, channels, logger)

            # Record duration = delay + length of previous file
            record_duration = delay + len(audio)

            # Play and record
            logger.info(f"  Recording {record_duration} samples ({record_duration / sample_rate:.3f}s)...")
            recorded = play_and_record(
                audio,
                record_duration,
                sample_rate,
                channels,
                device_channels,
                buffer_size,
                device_index,
                logger,
            )

            # Trim the delay from the beginning
            trimmed = recorded[delay:]

            # Append tail silence
            tail_silence = np.zeros((tail_samples, channels), dtype=np.float32)
            output_audio = np.vstack([trimmed, tail_silence])

            # Normalize before writing
            output_audio = normalize_audio(output_audio, normalize_level, logger)

            # Write the output file
            out_path = os.path.join(output_dir, f"{iteration}.wav")
            write_wav(out_path, output_audio, sample_rate, logger)

            logger.info("")

    except KeyboardInterrupt:
        logger.info("")
        logger.info("Interrupted by user")

    logger.info("Acoustic Taffy finished")


def cmd_export(args: argparse.Namespace) -> None:
    """Handle the export command."""
    logger = setup_logging(args.output_dir)
    logger.info("=" * 60)
    logger.info("Acoustic Taffy - Export Mode")

    # Load params.yaml to get original_length and channels
    params = load_params(args.output_dir)
    if params is None:
        logger.error(f"{PARAMS_FILENAME} not found in output directory")
        sys.exit(1)

    original_length = params.get("original_length")
    if original_length is None:
        logger.error(f"original_length not found in {PARAMS_FILENAME}")
        sys.exit(1)

    channels = params.get("channels", 2)  # Default to 2 for backwards compatibility

    # Find existing files
    existing_files = find_wav_files(args.output_dir)
    if not existing_files:
        logger.error("No files found in output directory")
        sys.exit(1)

    # Determine which files to use based on skip parameter
    skip = args.skip
    if skip < 1:
        logger.error("--skip must be >= 1")
        sys.exit(1)

    # Build list of file numbers to use
    max_file = existing_files[-1]
    selected_numbers = [n for n in range(0, max_file + 1, skip) if n in existing_files]

    if not selected_numbers:
        logger.error("No files match the skip criteria")
        sys.exit(1)

    # Apply ordering
    if args.order == "reverse":
        selected_numbers = list(reversed(selected_numbers))

    # Load first file to get sample rate
    first_path = os.path.join(args.output_dir, f"{selected_numbers[0]}.wav")
    _, file_sample_rate = sf.read(first_path, dtype="float32")

    # Calculate spacing between file starts
    pause_samples = int(args.pause * file_sample_rate)
    step = original_length + pause_samples

    logger.info(f"Export mode:")
    logger.info(f"  Files found: {len(existing_files)} (0 to {max_file})")
    logger.info(f"  Skip: {skip} (using every {skip}th file)")
    logger.info(f"  Order: {args.order}")
    logger.info(f"  Files to export: {len(selected_numbers)}")
    logger.info(f"  Original length: {original_length} samples ({original_length / file_sample_rate:.3f}s)")
    logger.info(f"  Pause between files: {args.pause}s ({pause_samples} samples)")
    logger.info(f"  Step size: {step} samples ({step / file_sample_rate:.3f}s)")
    logger.info(f"  Sample rate: {file_sample_rate} Hz")

    # Load the last file to determine total output length
    last_path = os.path.join(args.output_dir, f"{selected_numbers[-1]}.wav")
    last_audio, _ = sf.read(last_path, dtype="float32")
    if last_audio.ndim == 1:
        last_audio = last_audio.reshape(-1, 1)

    # Total length: (num_files - 1) * step + len(last_file)
    num_files = len(selected_numbers)
    total_length = (num_files - 1) * step + len(last_audio)

    logger.info(f"  Output length: {total_length} samples ({total_length / file_sample_rate:.2f}s)")

    # Create output buffer
    output_audio = np.zeros((total_length, channels), dtype=np.float32)

    # Add each file at its position with overlap-add
    for i, file_num in enumerate(selected_numbers):
        file_path = os.path.join(args.output_dir, f"{file_num}.wav")
        audio, _ = sf.read(file_path, dtype="float32")
        if audio.ndim == 1:
            audio = audio.reshape(-1, 1)

        # Calculate start position for this file
        start_pos = i * step

        # Add (sum) the audio at this position
        end_pos = start_pos + len(audio)
        output_audio[start_pos:end_pos] += audio

        if (i + 1) % 100 == 0:
            logger.info(f"  Processed {i + 1}/{num_files} files...")

    logger.info(f"  Processed {num_files}/{num_files} files...")

    # Write output file
    output_path = args.output
    sf.write(output_path, output_audio, file_sample_rate, subtype="FLOAT")

    total_duration = len(output_audio) / file_sample_rate
    logger.info(f"  Wrote: {output_path}")
    logger.info(f"  Total duration: {total_duration:.2f}s ({total_duration / 60:.2f} minutes)")
    logger.info(f"  Files used: {num_files}")


def cmd_waterfall(args: argparse.Namespace) -> None:
    """Handle the waterfall command."""
    logger = setup_logging(args.output_dir)
    logger.info("=" * 60)
    logger.info("Acoustic Taffy - Waterfall Mode")

    # Find existing files
    existing_files = find_wav_files(args.output_dir)
    if not existing_files:
        logger.error("No files found in output directory")
        sys.exit(1)

    # Determine which files to use based on skip parameter
    skip = args.skip
    if skip < 1:
        logger.error("--skip must be >= 1")
        sys.exit(1)

    # Build list of file numbers to use (always forward order)
    max_file = existing_files[-1]
    selected_numbers = [n for n in range(0, max_file + 1, skip) if n in existing_files]

    if not selected_numbers:
        logger.error("No files match the skip criteria")
        sys.exit(1)

    # Load first file to get sample rate
    first_path = os.path.join(args.output_dir, f"{selected_numbers[0]}.wav")
    _, sample_rate = sf.read(first_path, dtype="float32")

    nyquist = sample_rate / 2
    min_freq = args.min_freq

    logger.info(f"Waterfall mode:")
    logger.info(f"  Files found: {len(existing_files)} (0 to {max_file})")
    logger.info(f"  Skip: {skip} (using every {skip}th file)")
    logger.info(f"  Files to process: {len(selected_numbers)}")
    logger.info(f"  Sample rate: {sample_rate} Hz")
    logger.info(f"  Frequency range: {min_freq} Hz to {nyquist} Hz")
    logger.info(f"  Dynamic range: {args.db_range} dB")

    # Create a common log-spaced frequency grid for interpolation
    # Use enough bins for good resolution on the log scale
    num_freq_bins = 2048
    common_freqs = np.logspace(np.log10(min_freq), np.log10(nyquist), num_freq_bins)

    # Compute FFT for each file and interpolate to common frequency grid
    spectra = []
    global_peak = 0.0

    for i, file_num in enumerate(selected_numbers):
        file_path = os.path.join(args.output_dir, f"{file_num}.wav")
        audio, _ = sf.read(file_path, dtype="float32")

        # Convert to mono if needed
        if audio.ndim > 1:
            audio = np.mean(audio, axis=1)

        # Compute FFT (no windowing as files start/end with silence)
        n_samples = len(audio)
        fft_result = np.fft.rfft(audio)
        magnitude = np.abs(fft_result)
        freq_bins = np.fft.rfftfreq(n_samples, 1.0 / sample_rate)

        # Interpolate to common frequency grid
        magnitude_interp = np.interp(common_freqs, freq_bins, magnitude)
        spectra.append(magnitude_interp)

        # Track global peak
        peak = np.max(magnitude_interp)
        if peak > global_peak:
            global_peak = peak

        if (i + 1) % 100 == 0:
            logger.info(f"  Processed {i + 1}/{len(selected_numbers)} files...")

    logger.info(f"  Processed {len(selected_numbers)}/{len(selected_numbers)} files...")

    if global_peak == 0:
        logger.error("All files are silent")
        sys.exit(1)

    # Convert to dB with global peak as 0 dB reference
    spectra_db = []
    for magnitude in spectra:
        # Avoid log(0) by using a small floor
        magnitude_safe = np.maximum(magnitude, 1e-10)
        db = 20 * np.log10(magnitude_safe / global_peak)
        spectra_db.append(db)

    # Stack into 2D array: rows = files (iterations), columns = frequency bins
    spectra_2d = np.array(spectra_db)

    # Clamp to dynamic range
    db_floor = -args.db_range
    spectra_clamped = np.clip(spectra_2d, db_floor, 0)

    # Create the waterfall plot
    fig, ax = plt.subplots(figsize=(1920 / 150, 1080 / 150), dpi=150)

    # Use imshow for the waterfall display
    # The data is already on a log-spaced frequency grid, so we display linearly
    # but label the axis with log-spaced tick marks
    im = ax.imshow(
        spectra_clamped,
        aspect="auto",
        origin="lower",
        cmap="inferno",
        vmin=db_floor,
        vmax=0,
        extent=[0, num_freq_bins, 0, len(selected_numbers)],
    )

    # Set up frequency axis with log-spaced tick labels
    # Choose nice frequency values for ticks
    freq_ticks = [10, 20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]
    freq_ticks = [f for f in freq_ticks if min_freq <= f <= nyquist]

    # Convert frequency values to x positions (index into common_freqs)
    tick_positions = []
    tick_labels = []
    for f in freq_ticks:
        # Find the index in common_freqs closest to this frequency
        idx = np.searchsorted(common_freqs, f)
        if idx < num_freq_bins:
            tick_positions.append(idx)
            if f >= 1000:
                tick_labels.append(f"{f // 1000}k")
            else:
                tick_labels.append(str(f))

    ax.set_xticks(tick_positions)
    ax.set_xticklabels(tick_labels)
    ax.set_xlabel("Frequency (Hz)")
    ax.set_ylabel("Iteration")
    ax.set_title("Acoustic Taffy - Frequency Evolution")

    # Add colorbar
    fig.colorbar(im, ax=ax, label="Magnitude (dB)")

    # Set y-axis ticks to show iteration numbers
    num_ticks = min(10, len(selected_numbers))
    tick_indices = np.linspace(0, len(selected_numbers) - 1, num_ticks, dtype=int)
    ax.set_yticks(tick_indices + 0.5)  # Center ticks in cells
    ax.set_yticklabels([str(selected_numbers[i]) for i in tick_indices])

    # Save the figure
    output_path = args.output
    fig.savefig(output_path, dpi=150, bbox_inches="tight")
    plt.close(fig)

    logger.info(f"  Wrote: {output_path}")
    logger.info(f"  Image size: 1920x1080 @ 150 DPI")


def main() -> None:
    args = parse_args()

    if args.command == "list-devices":
        cmd_list_devices(args)
    elif args.command == "setup":
        cmd_setup(args)
    elif args.command == "capture":
        cmd_capture(args)
    elif args.command == "export":
        cmd_export(args)
    elif args.command == "waterfall":
        cmd_waterfall(args)


if __name__ == "__main__":
    main()
