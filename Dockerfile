FROM docker.io/library/debian:bookworm-slim@sha256:8fc23199a66929a35c183c2592c022cd5a99f07fd512fc0e1b9cee4b7329fe2c AS base

FROM base AS builder
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl libcurl4-openssl-dev g++ make \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
RUN curl --fail --location --retry 3 --proto '=https' \
    https://codeload.github.com/OpenBHD/OpenBHD/tar.gz/6d273572835ab00250c7c3a6092933d6fb161547 -o engine.tar.gz \
    && echo '9f18b722742606fa5edf8d2876ef7692fce22ef075c5333f6243fde85de78810  engine.tar.gz' | sha256sum -c - \
    && mkdir engine && tar -xzf engine.tar.gz --strip-components=1 -C engine && rm engine.tar.gz
COPY host/build.sh host/main.cpp host/admin.hpp host/sandbox.hpp host/crash.hpp host/bots.hpp ./host/
RUN sh host/build.sh /build/engine

FROM base AS runtime
LABEL org.opencontainers.image.source="https://github.com/OpenBHD/OpenBHD-Server" org.opencontainers.image.licenses="MIT"
RUN apt-get update && apt-get install -y --no-install-recommends python3 libstdc++6 libcurl4 ca-certificates \
    && rm -rf /var/lib/apt/lists/* && install -d -o 10001 -g 10001 -m 0700 /state
ENV XDG_STATE_HOME=/state
WORKDIR /opt/openbhd
COPY --from=builder /build/dist/openbhd-host ./dist/openbhd-host
COPY --from=builder /build/engine/LICENSE ./LICENSE.engine
COPY LICENSE server.py control.py rotation.py ./
ENV HOME=/state
USER 10001:10001
EXPOSE 17480/tcp
ENTRYPOINT ["python3", "-Bu", "server.py", "--headless", "--game", "/game", "--bind", "0.0.0.0", "--port", "17480", "--state", "/state"]
CMD ["--players", "2", "--mission", "BH01"]
