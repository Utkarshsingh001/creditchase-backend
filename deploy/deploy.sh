#!/bin/bash
# Redirect to main deploy script
exec "$(cd "$(dirname "$0")/.." && pwd)/deploy.sh" "$@"
