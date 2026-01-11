#!/bin/bash
# Run tests inside Docker container

set -e

echo "Building test image..."
docker build -f Dockerfile.test -t video-detection-test .

echo ""
echo "Running tests..."
docker run --rm video-detection-test

echo ""
echo "Tests completed successfully!"
