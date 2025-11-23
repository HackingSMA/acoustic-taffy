#!/bin/bash

set -e

VENV_DIR="venv"

# Create virtual environment if it doesn't exist
if [ ! -d "$VENV_DIR" ]; then
    echo "Creating virtual environment..."
    python3 -m venv "$VENV_DIR"
fi

# Activate virtual environment
source "$VENV_DIR/bin/activate"

# Upgrade pip
echo "Upgrading pip..."
pip install --upgrade pip

# Install package in editable mode
echo "Installing acoustic-taffy..."
pip install -e .

echo ""
echo "Setup complete. Activate the virtual environment with:"
echo "  source venv/bin/activate"
echo ""
echo "Run with:"
echo "  python -m taffy --help"
echo "  taffy --help"
