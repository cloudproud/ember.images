# The official PostgreSQL image with Ember's sensor installed, but loaded only when ember-entrypoint.sh finds it
# configured. BASE is a line of `bases`; the build context `sensor` is the unpacked sensor release for its major version.
ARG BASE=postgres:17
FROM ${BASE}
LABEL org.opencontainers.image.source="https://github.com/cloudproud/ember.images" \
      org.opencontainers.image.description="The official PostgreSQL image with the Ember sensor"
# The sender verifies the edge API against the system's roots, and the official image has none.
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates && rm -rf /var/lib/apt/lists/*
RUN --mount=type=bind,from=sensor,target=/tmp/ember /tmp/ember/install.sh
COPY --chmod=0755 ember-entrypoint.sh /usr/local/bin/
ENTRYPOINT ["ember-entrypoint.sh"]
# Setting ENTRYPOINT clears the base image's CMD.
CMD ["postgres"]
