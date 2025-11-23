#!/usr/bin/env python3
"""
Acoustic Taffy - Iterative audio transformation through physical space.
"""

import argparse
import logging
import os
import sys
from typing import Optional

import numpy as np
import sounddevice as sd
import soundfile as sf
from scipy import signal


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
    setup_parser.add_argument("--normalize", type=float, default=-6.0, help="Normalization level in dBFS")
    setup_parser.add_argument("--tail", type=float, default=1.0, help="Tail duration in seconds")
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
    capture_parser.add_argument("--normalize", type=float, default=-6.0, help="Normalization level in dBFS")
    capture_parser.add_argument("--tail", type=float, default=1.0, help="Tail duration in seconds")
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


def validate_device(device_index: Optional[int], sample_rate: int, logger: logging.Logger) -> None:
    """
    Validate that the device supports duplex mode at the requested sample rate.

    Args:
        device_index: Device index or None for default
        sample_rate: Requested sample rate
        logger: Logger instance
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
            logger.warning(
                f"Default input device ({default_input}) differs from output device ({default_output}). "
                "For sample-accurate operation, use --device to specify a single duplex device."
            )

        input_info = sd.query_devices(default_input, kind="input")
        output_info = sd.query_devices(default_output, kind="output")

        if input_info["max_input_channels"] < 2:
            logger.warning(f"Default input device has only {input_info['max_input_channels']} input channel(s), need 2")
        if output_info["max_output_channels"] < 2:
            logger.warning(f"Default output device has only {output_info['max_output_channels']} output channel(s), need 2")
    else:
        device_info = sd.query_devices(device_index)

        if device_info["max_input_channels"] < 2:
            logger.error(f"Device has only {device_info['max_input_channels']} input channel(s), need 2")
            sys.exit(1)
        if device_info["max_output_channels"] < 2:
            logger.error(f"Device has only {device_info['max_output_channels']} output channel(s), need 2")
            sys.exit(1)

        logger.info(
            f"Device validated: {device_info['max_input_channels']} in, "
            f"{device_info['max_output_channels']} out, "
            f"default sr: {device_info['default_samplerate']} Hz"
        )


def load_audio(filepath: str, target_sample_rate: int, logger: logging.Logger) -> np.ndarray:
    """
    Load an audio file and convert to 32-bit float stereo at the target sample rate.

    Returns a numpy array of shape (samples, 2) with dtype float32.
    """
    logger.info(f"Loading audio file: {filepath}")

    # Read the file
    data, sample_rate = sf.read(filepath, dtype="float32")

    logger.info(f"  Original: {sample_rate} Hz, {data.shape}")

    # Convert mono to stereo
    if data.ndim == 1:
        data = np.column_stack((data, data))
        logger.info("  Converted mono to stereo")

    # If more than 2 channels, take first two
    if data.ndim == 2 and data.shape[1] > 2:
        data = data[:, :2]
        logger.info("  Reduced to stereo (first 2 channels)")

    # Resample if needed
    if sample_rate != target_sample_rate:
        from scipy import signal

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

    # Find peak
    delay = np.argmax(correlation)

    logger.info(f"  Measured delay: {delay} samples ({delay / sample_rate:.4f}s)")

    # Save debug graph if requested
    if debug:
        try:
            import matplotlib
            matplotlib.use("Agg")  # Non-interactive backend
            import matplotlib.pyplot as plt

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
        except ImportError:
            logger.warning("  Debug: matplotlib not available, skipping graph")

    return delay


def play_and_record(
    audio: np.ndarray,
    record_duration_samples: int,
    sample_rate: int,
    buffer_size: int,
    device_index: Optional[int],
    logger: logging.Logger,
) -> np.ndarray:
    """
    Play audio while simultaneously recording.

    Args:
        audio: Audio to play (samples, 2)
        record_duration_samples: Number of samples to record
        sample_rate: Sample rate in Hz
        buffer_size: Buffer size in samples
        device_index: Audio device index or None for default
        logger: Logger instance

    Returns:
        Recorded audio as numpy array (samples, 2)
    """
    # Prepare output buffer (pad with zeros if recording is longer than playback)
    output_samples = max(len(audio), record_duration_samples)
    output_buffer = np.zeros((output_samples, 2), dtype=np.float32)
    output_buffer[: len(audio)] = audio

    # Prepare input buffer
    recorded = np.zeros((record_duration_samples, 2), dtype=np.float32)

    # Track position for callback
    state = {"play_pos": 0, "rec_pos": 0}

    def callback(indata, outdata, frames, time_info, status):
        if status:
            logger.warning(f"Audio callback status: {status}")

        # Play
        play_end = min(state["play_pos"] + frames, len(output_buffer))
        frames_to_play = play_end - state["play_pos"]
        outdata[:frames_to_play] = output_buffer[state["play_pos"] : play_end]
        outdata[frames_to_play:] = 0  # Silence after audio ends
        state["play_pos"] = play_end

        # Record
        rec_end = min(state["rec_pos"] + frames, len(recorded))
        frames_to_record = rec_end - state["rec_pos"]
        recorded[state["rec_pos"] : rec_end] = indata[:frames_to_record]
        state["rec_pos"] = rec_end

    # Run duplex stream
    with sd.Stream(
        samplerate=sample_rate,
        blocksize=buffer_size,
        device=device_index,
        channels=2,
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
    validate_device(device_index, args.sample_rate, logger)

    # Load input file
    if not os.path.exists(args.input):
        logger.error(f"Input file not found: {args.input}")
        sys.exit(1)

    audio = load_audio(args.input, args.sample_rate, logger)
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
    logger = setup_logging(args.output_dir)
    logger.info("=" * 60)
    logger.info("Acoustic Taffy - Capture Mode")
    logger.info(f"  Arguments: {vars(args)}")

    # Resolve and validate audio device
    device_index = resolve_device(args.device, logger)
    validate_device(device_index, args.sample_rate, logger)

    # Ensure output directory exists
    ensure_output_dir(args.output_dir, logger)

    # Handle --reset: clear output directory
    if args.reset:
        existing = find_wav_files(args.output_dir)
        if existing:
            logger.info(f"Resetting: removing {len(existing)} files from output directory...")
            for num in existing:
                filepath = os.path.join(args.output_dir, f"{num}.wav")
                os.remove(filepath)
            logger.info("Output directory cleared")

    # Find existing files
    existing_files = find_wav_files(args.output_dir)
    if existing_files:
        logger.info(f"Found {len(existing_files)} existing files (0-{existing_files[-1]})")
    else:
        logger.info("Output directory is empty")

    # Calculate tail samples (needed for both fresh start and resume)
    tail_samples = int(args.tail * args.sample_rate)

    # Initialize or resume
    if not existing_files:
        # Need to create 0.wav from input
        if not os.path.exists(args.input):
            logger.error(f"Input file not found: {args.input}")
            sys.exit(1)

        audio = load_audio(args.input, args.sample_rate, logger)
        original_length = len(audio)
        logger.info(f"Original length: {original_length} samples ({original_length / args.sample_rate:.3f}s)")

        # Normalize
        audio = normalize_audio(audio, args.normalize, logger)

        # Append tail silence so 0.wav has same length as other files
        tail_silence = np.zeros((tail_samples, 2), dtype=np.float32)
        audio = np.vstack([audio, tail_silence])
        logger.info(f"  Added {tail_samples} samples ({args.tail}s) tail silence")

        # Write as 0.wav
        zero_path = os.path.join(args.output_dir, "0.wav")
        write_wav(zero_path, audio, args.sample_rate, logger)

        current_file = 0
    else:
        # Resume from existing files
        current_file = existing_files[-1]
        logger.info(f"Resuming from file {current_file}.wav")

        # Load 0.wav to get original length (subtract tail to get true original)
        zero_path = os.path.join(args.output_dir, "0.wav")
        zero_audio = load_audio(zero_path, args.sample_rate, logger)
        original_length = len(zero_audio) - tail_samples
        logger.info(f"Original length: {original_length} samples ({original_length / args.sample_rate:.3f}s)")

    # Calculate timing parameters
    max_delay_samples = int(args.max_delay * args.sample_rate)
    target_length = original_length + tail_samples

    # Delay handling for resume
    delay = None
    if current_file >= 1:
        # We have at least 1.wav, so we need to re-measure delay
        logger.info("Re-measuring delay...")
        zero_path = os.path.join(args.output_dir, "0.wav")
        zero_audio, _ = sf.read(zero_path, dtype="float32")

        # Perform test recording to measure delay
        logger.info("  Performing test recording to measure delay...")
        test_record_duration = max_delay_samples + original_length + tail_samples
        test_recorded = play_and_record(
            zero_audio,
            test_record_duration,
            args.sample_rate,
            args.buffer_size,
            device_index,
            logger,
        )
        delay = measure_delay(
            zero_audio,
            test_recorded,
            max_delay_samples,
            args.sample_rate,
            logger,
            debug=args.debug,
            debug_label="Resume Delay",
        )
        if delay > max_delay_samples:
            logger.error(
                f"Measured delay ({delay} samples, {delay / args.sample_rate:.4f}s) "
                f"exceeds max_delay ({max_delay_samples} samples, {args.max_delay}s)"
            )
            sys.exit(1)

    # Check if we've already reached the target
    if current_file >= args.iterations:
        logger.info(f"Already at iteration {current_file}, target is {args.iterations}")
        logger.info("Acoustic Taffy finished")
        return

    # Main iteration loop
    logger.info(f"Starting iteration loop: {current_file + 1} to {args.iterations}")

    try:
        for iteration in range(current_file + 1, args.iterations + 1):
            logger.info(f"Iteration {iteration}/{args.iterations}")

            # Load the most recent file (already normalized from previous iteration)
            prev_path = os.path.join(args.output_dir, f"{iteration - 1}.wav")
            audio = load_audio(prev_path, args.sample_rate, logger)

            # Determine recording duration
            if iteration == 1:
                # First iteration: use max_delay for recording (delay not yet known)
                record_duration = max_delay_samples + original_length + tail_samples
            else:
                # Subsequent iterations: use measured delay
                record_duration = delay + original_length + tail_samples

            # Play and record
            logger.info(f"  Recording {record_duration} samples ({record_duration / args.sample_rate:.3f}s)...")
            recorded = play_and_record(
                audio,
                record_duration,
                args.sample_rate,
                args.buffer_size,
                device_index,
                logger,
            )

            # Process the recording
            if iteration == 1:
                # Measure delay using cross-correlation with 0.wav
                zero_path = os.path.join(args.output_dir, "0.wav")
                zero_audio, _ = sf.read(zero_path, dtype="float32")

                delay = measure_delay(
                    zero_audio,
                    recorded,
                    max_delay_samples,
                    args.sample_rate,
                    logger,
                    debug=args.debug,
                    debug_label="System Delay",
                )

                # Validate delay
                if delay > max_delay_samples:
                    logger.error(
                        f"Measured delay ({delay} samples, {delay / args.sample_rate:.4f}s) "
                        f"exceeds max_delay ({max_delay_samples} samples, {args.max_delay}s)"
                    )
                    sys.exit(1)

            # Trim the delay from the beginning
            trimmed = recorded[delay:]

            # Ensure correct length (original_length + tail)
            if len(trimmed) > target_length:
                trimmed = trimmed[:target_length]
            elif len(trimmed) < target_length:
                # Pad with zeros if needed (shouldn't happen normally)
                padding = np.zeros((target_length - len(trimmed), 2), dtype=np.float32)
                trimmed = np.vstack([trimmed, padding])
                logger.warning(f"  Recording was short, padded with {len(padding)} samples of silence")

            # Normalize before writing
            trimmed = normalize_audio(trimmed, args.normalize, logger)

            # Write the output file
            out_path = os.path.join(args.output_dir, f"{iteration}.wav")
            write_wav(out_path, trimmed, args.sample_rate, logger)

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

    # Load first file to get sample rate and channels
    first_path = os.path.join(args.output_dir, f"{selected_numbers[0]}.wav")
    first_audio, file_sample_rate = sf.read(first_path, dtype="float32")
    if first_audio.ndim == 1:
        first_audio = np.column_stack((first_audio, first_audio))

    # Calculate silence samples using the file's sample rate
    pause_samples = int(args.pause * file_sample_rate)

    logger.info(f"Export mode:")
    logger.info(f"  Files found: {len(existing_files)} (0 to {max_file})")
    logger.info(f"  Skip: {skip} (using every {skip}th file)")
    logger.info(f"  Order: {args.order}")
    logger.info(f"  Files to concatenate: {len(selected_numbers)}")
    logger.info(f"  Pause between files: {args.pause}s")
    logger.info(f"  Sample rate: {file_sample_rate} Hz")

    # Build the concatenated audio
    chunks = [first_audio]
    silence = np.zeros((pause_samples, 2), dtype=np.float32)

    for i, file_num in enumerate(selected_numbers[1:], 1):
        # Add silence
        if pause_samples > 0:
            chunks.append(silence)

        # Load and add file
        file_path = os.path.join(args.output_dir, f"{file_num}.wav")
        audio, _ = sf.read(file_path, dtype="float32")
        if audio.ndim == 1:
            audio = np.column_stack((audio, audio))
        chunks.append(audio)

        if (i + 1) % 100 == 0:
            logger.info(f"  Processed {i + 1}/{len(selected_numbers)} files...")

    # Concatenate all chunks
    logger.info("  Concatenating...")
    output_audio = np.vstack(chunks)

    # Write output file
    output_path = args.output
    sf.write(output_path, output_audio, file_sample_rate, subtype="FLOAT")

    total_duration = len(output_audio) / file_sample_rate
    logger.info(f"  Wrote: {output_path}")
    logger.info(f"  Total duration: {total_duration:.2f}s ({total_duration / 60:.2f} minutes)")
    logger.info(f"  Files used: {len(selected_numbers)}")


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


if __name__ == "__main__":
    main()
