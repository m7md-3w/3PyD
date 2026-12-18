#!/usr/bin/env bash
set -u

for file in "$@"; do
  abs_file="$(realpath -- "$file")"
  dir="$(dirname -- "$abs_file")"
  base="$(basename -- "$abs_file")"
  tmp="${dir}/.tmp_mono_${base}"

  ffmpeg -nostdin -y -i "$abs_file" -ac 1 -b:a 160k "$tmp" &&
    mv -f -- "$tmp" "$abs_file"
done
