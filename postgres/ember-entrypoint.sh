#!/usr/bin/env bash
# Starts PostgreSQL through the official image's docker-entrypoint.sh, with Ember's sensor when EMBER_NODE is set
# (../README.md, "Settings"). A mistake in Ember's settings never stops the database: it starts without Ember.
set -Eeuo pipefail

start() {
	exec docker-entrypoint.sh "$@"
}

# usage: start_without REASON [ARG...]
start_without() {
	echo "ember: $1; starting PostgreSQL without Ember" >&2
	shift
	start "$@"
}

# Whether the command starts the server, rather than a shell, `postgres --version` or a single-user session.
is_server() {
	[ "${1:-}" = postgres ] || return 1
	case "${2:-}" in
	--single | --boot | --check) return 1 ;;
	esac
	local arg
	for arg; do
		case "$arg" in
		-'?' | --help | --describe-config | -V | --version) return 1 ;;
		esac
	done
}

# Copies the key to a directory in memory that only the postgres user can read, and prints the copy's path.
copy_key() {
	local dir
	dir=$(mktemp -d /dev/shm/ember.XXXXXX) &&
		chown postgres:postgres "$dir" &&
		install -m 0400 -o postgres -g postgres "$1" "$dir/key" &&
		echo "$dir/key"
}

if [[ "${1:-}" == -* ]]; then
	set -- postgres "$@"
fi
if [ -n "${EMBER_KEY+set}" ]; then
	echo "ember: ignoring EMBER_KEY: mount the connection key as a file (EMBER_KEY_FILE)" >&2
	unset EMBER_KEY
fi
is_server "$@" || start "$@"
if [ -z "${EMBER_NODE:-}" ]; then
	[ -z "${EMBER_ADDRESSES:-}${EMBER_API_URL:-}${EMBER_KEY_FILE:-}" ] || start_without "EMBER_NODE is not set" "$@"
	start "$@"
fi
[ -n "${EMBER_ADDRESSES:-}" ] || start_without "EMBER_ADDRESSES is not set" "$@"

# Creates a new database without the sensor, so setup scripts and passwords are not captured. For an existing one it
# only corrects the owner of its files, which reading the configuration below needs.
docker-ensure-initdb.sh "$@"

as_postgres=()
if [ "$(id -u)" = 0 ]; then
	as_postgres=(gosu postgres)
fi

key=${EMBER_KEY_FILE:-/run/secrets/ember_key}
[[ "$key" == /* ]] || start_without "EMBER_KEY_FILE is not an absolute path" "$@"
if ! "${as_postgres[@]}" test -f "$key" || ! "${as_postgres[@]}" test -r "$key"; then
	if [ "$(id -u)" != 0 ] || [ ! -f "$key" ] || ! key=$(copy_key "$key"); then
		start_without "cannot read the connection key (EMBER_KEY_FILE, default /run/secrets/ember_key)" "$@"
	fi
fi

# The libraries the server would load without Ember, from its files, ALTER SYSTEM and these arguments.
if ! libraries=$("${as_postgres[@]}" postgres "${@:2}" -C shared_preload_libraries); then
	start_without "cannot read shared_preload_libraries" "$@"
fi
case ",${libraries//[[:space:]\"]/}," in
*,ember,*) ;;
*) libraries=${libraries:+$libraries,}ember ;;
esac

settings=(
	-c "shared_preload_libraries=$libraries"
	-c "ember.key_file=$key"
	-c "ember.node=$EMBER_NODE"
	-c "ember.addresses=$EMBER_ADDRESSES"
)
if [ -n "${EMBER_API_URL:-}" ]; then
	settings+=(-c "ember.api_url=$EMBER_API_URL")
fi
start "$@" "${settings[@]}"
