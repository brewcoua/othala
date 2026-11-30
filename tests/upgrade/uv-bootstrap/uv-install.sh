#!/bin/sh
# Stands in for https://astral.sh/uv/install.sh: honours the same UV_INSTALL_DIR
# and installs the uv binary the image kept from the distribution's package.
set -eu
mkdir -p "$UV_INSTALL_DIR"
cp /opt/uv-artifact/uv "$UV_INSTALL_DIR/uv"
chmod 0755 "$UV_INSTALL_DIR/uv"
