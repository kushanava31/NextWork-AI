#!/bin/sh
set -eu
umask 077
target=${1:?Provide a new absolute secret directory}
mkdir -m 700 "$target"
openssl rand -hex 32 > "$target/postgres_admin"
openssl rand -hex 32 > "$target/app_db_password"
openssl rand -base64 32 > "$target/session_key"
redis_password="$(openssl rand -hex 32)"
printf 'appendonly yes\nmaxmemory-policy noeviction\nrequirepass %s\n' "$redis_password" > "$target/redis.conf"
printf 'redis://:%s@redis:6379/0\n' "$redis_password" > "$target/redis_url"
# Compose mounts the files into containers running as separate Unix users. The
# host directory stays private and each service receives only named files.
chmod 444 "$target"/*
