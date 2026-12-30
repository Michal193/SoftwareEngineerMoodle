#!/bin/sh
set -eu

# The Core login connector requires TLS. Create a certificate for this container only.
umask 077
openssl req -x509 -newkey rsa:2048 -nodes -days 1 -subj '/CN=test-db' \
    -keyout /tmp/login-test.key -out /tmp/login-test.crt >/dev/null 2>&1
chown postgres:postgres /tmp/login-test.key /tmp/login-test.crt
exec docker-entrypoint.sh postgres -c ssl=on -c ssl_key_file=/tmp/login-test.key \
    -c ssl_cert_file=/tmp/login-test.crt
