# netbird@main.service binds unix:///var/run/netbird/main.sock rather than the
# CLI's default /var/run/netbird.sock.
export NB_DAEMON_ADDR=unix:///var/run/netbird/main.sock
