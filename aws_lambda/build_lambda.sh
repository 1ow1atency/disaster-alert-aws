#!/usr/bin/env bash
# Builds incident_processor.zip = lambda_function.py + PyMySQL, ready to upload
# in the Lambda console ("Upload from" -> ".zip file").
# A ready-made zip is already included, so you only need this if you change the code.
set -euo pipefail
cd "$(dirname "$0")"
rm -rf build incident_processor.zip
mkdir build
pip install -r requirements.txt -t build --quiet
cp lambda_function.py build/
(cd build && zip -qr ../incident_processor.zip .)
rm -rf build
echo "Created aws_lambda/incident_processor.zip"
