#!/usr/bin/env bash
# Apply the same ordering rule on issue branches and host-managed branches.
exec python3 -IB "$(dirname "$0")/../../bin/auto_validation/__main__.py" staged
