#!/usr/bin/env python3
"""
Acoustic Taffy - Iterative audio transformation through physical space.
"""

import argparse
import logging
import os
import sys
from datetime import datetime

import numpy as np
import soundfile as sf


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

    # Input/Output
    parser.add_argument("--input", default="input.wav", help="Input audio file")
    parser.add_argument("--output-dir", default="output/", help="Output directory")
    parser.add_argument("--iterations", type=int, default=1000, help="Number of iterations to perform")

    # Audio settings
    parser.add_argument("--sample-rate", type=int, default=44100, help="Sample rate in Hz")
    parser.add_argument("--normalize", type=float, default=-6.0, help="Normalization level in dBFS")
    parser.add_argument("--tail", type=float, default=1.0, help="Tail duration in seconds")
    parser.add_argument("--max-delay", type=float, default=1.0, help="Maximum expected system delay in seconds")
    parser.add_argument("--buffer-size", type=int, default=512, help="Audio buffer size in samples")

    # Device selection
    parser.add_argument("--device", default=None, help="Audio device index or name")
    parser.add_argument("--list-devices", action="store_true", help="List available audio devices and exit")

    # Mode flags
    parser.add_argument("--setup", action="store_true", help="Run in setup mode to test and adjust gain levels")

    # Export mode
    parser.add_argument("--export", action="store_true", help="Run in export mode to concatenate iteration files")
    parser.add_argument("--export-output", default="export.wav", help="Output filename for concatenated audio")
    parser.add_argument(
        "--export-order", choices=["forward", "reverse"], default="forward", help="Order of concatenation"
    )
    parser.add_argument("--export-pause", type=float, default=0.1, help="Silent interval between files in seconds")
    parser.add_argument("--export-skip", type=int, default=1, help="Use every nth file")

    return parser.parse_args()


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


def main() -> None:
    args = parse_args()

    # Set up logging
    logger = setup_logging(args.output_dir)
    logger.info("=" * 60)
    logger.info("Acoustic Taffy starting")
    logger.info(f"  Arguments: {vars(args)}")

    # Handle --list-devices
    if args.list_devices:
        import sounddevice as sd

        print(sd.query_devices())
        return

    # Ensure output directory exists
    ensure_output_dir(args.output_dir, logger)

    # Find existing files
    existing_files = find_wav_files(args.output_dir)
    if existing_files:
        logger.info(f"Found {len(existing_files)} existing files (0-{existing_files[-1]})")
    else:
        logger.info("Output directory is empty")

    # Handle different modes
    if args.setup:
        logger.info("Setup mode not yet implemented")
        return

    if args.export:
        logger.info("Export mode not yet implemented")
        return

    # Normal operation mode
    if not existing_files:
        # Need to create 0.wav from input
        if not os.path.exists(args.input):
            logger.error(f"Input file not found: {args.input}")
            sys.exit(1)

        audio = load_audio(args.input, args.sample_rate, logger)
        logger.info(f"Loaded input file: {len(audio)} samples ({len(audio) / args.sample_rate:.3f}s)")

        # TODO: Normalize and write as 0.wav (Phase 4 & 5)
        logger.info("Normalization and file writing not yet implemented")
    else:
        # Resume from existing files
        last_file = existing_files[-1]
        logger.info(f"Resuming from file {last_file}.wav")
        # TODO: Load 0.wav and continue iteration loop (Phase 7)

    logger.info("Acoustic Taffy finished")


if __name__ == "__main__":
    main()
