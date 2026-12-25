#!/bin/sh
# Starts the server in the container. The inventory must be writable, but the server needs no other rights.
set -e
program=/app/.venv/bin/component-inventory
if [ "$(id -u)" = 0 ]; then
    # Some network drives do not know owners. They are often writable anyway.
    chown -R 1000:1000 /data 2>/dev/null || true
    exec setpriv --reuid=1000 --regid=1000 --clear-groups --no-new-privs "$program" --server "$@"
fi
exec "$program" --server "$@"
