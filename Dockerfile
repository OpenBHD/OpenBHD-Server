FROM docker.io/library/debian:bookworm-slim@sha256:89752e4ca018819124905ecbc6990f385c0e2aab3b7cf7ccb104d7ad3fc5ab5b AS base

FROM base AS builder
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl g++ make \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
RUN curl --fail --location --retry 3 --proto '=https' \
    https://codeload.github.com/OpenBHD/OpenBHD/tar.gz/0aeaba6e25e69f28085af1257bf27ef7ba5e3a0f -o engine.tar.gz \
    && echo '087076bbc6d67697390d3f53fe95b31417b11cff23943879f522eb102bcf78cb  engine.tar.gz' | sha256sum -c - \
    && mkdir engine && tar -xzf engine.tar.gz --strip-components=1 -C engine && rm engine.tar.gz
COPY host/build.sh host/main.cpp host/admin.hpp ./host/
RUN sh host/build.sh /build/engine

FROM base AS runtime
RUN apt-get update && apt-get install -y --no-install-recommends python3 libstdc++6 \
    && rm -rf /var/lib/apt/lists/* && install -d -o 10001 -g 10001 -m 0700 /state
WORKDIR /opt/openbhd
COPY --from=builder /build/dist/openbhd-host ./dist/openbhd-host
COPY --from=builder /build/engine/LICENSE ./LICENSE.engine
COPY LICENSE server.py control.py ./
ENV HOME=/state
USER 10001:10001
EXPOSE 17480/tcp
ENTRYPOINT ["python3", "-Bu", "server.py", "--headless", "--game", "/game", "--bind", "0.0.0.0", "--port", "17480", "--state", "/state"]
CMD ["--players", "2", "--mission", "BH01"]
