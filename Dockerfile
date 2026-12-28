FROM debian:trixie-slim

# cowsay and fortune-mod make the page, fortunes-min has the quotes,
# netcat-openbsd listens on the port (the script needs its -N option),
# tini passes the stop signal on, so the container stops at once.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        cowsay fortune-mod fortunes-min netcat-openbsd tini \
    && rm -rf /var/lib/apt/lists/*

# Debian installs cowsay and fortune in /usr/games, which is not on PATH.
ENV PATH="/usr/games:${PATH}"

COPY --chmod=755 wisecow.sh /app/wisecow.sh

# A normal user instead of root. Kubernetes can check a number, not a name.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin wisecow
USER 10001

# The script creates a pipe file called "response" in the folder it runs in,
# so that folder has to be writable for the normal user.
WORKDIR /tmp

EXPOSE 4499
ENTRYPOINT ["tini", "--"]
CMD ["/app/wisecow.sh"]
