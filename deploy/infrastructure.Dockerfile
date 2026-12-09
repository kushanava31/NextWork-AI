FROM pgvector/pgvector:pg16-trixie AS postgres
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*

FROM postgres:16-alpine3.24@sha256:6d14bd89e560af73e76c1ce98b4f1a655b54df8799135d84e857d2b5e9607da8 AS postgres-alpine-base
RUN apk upgrade --no-cache

FROM golang:1.27.3-alpine3.24@sha256:fa3d596898d9f126af7c01d14ee7597bab3f39cccf392ef36b69fe77cd681f18 AS gosu-build
# gosu 1.19, rebuilt with a patched Go standard library for the upstream entrypoint.
RUN CGO_ENABLED=0 GOTOOLCHAIN=local GOBIN=/out go install -trimpath -ldflags='-s -w' \
    github.com/tianon/gosu@6456aaa0f3c854d199d0f037f068eb97515b7513

FROM postgres-alpine-base AS pgvector-build
RUN apk add --no-cache build-base linux-headers curl
WORKDIR /build
# Build the same extension version as the Debian image using the Alpine server headers.
# Use pgvector's portable half-vector path because musl's headers lack FLT16_MAX.
RUN curl --fail --silent --show-error --location \
    https://codeload.github.com/pgvector/pgvector/tar.gz/5ffa949c3f286ec8fe3b37ec4c17dd24d2522afc \
    --output pgvector.tar.gz \
    && echo 'da29e434fa3eca443878bd6f7995b1ed9479130185a83d5e8dd7214e940dc247  pgvector.tar.gz' | sha256sum -c - \
    && tar -xzf pgvector.tar.gz --strip-components=1 \
    && make OPTFLAGS= PG_CPPFLAGS=-U__FLT16_MAX__ with_llvm=no -j2 \
    && make OPTFLAGS= PG_CPPFLAGS=-U__FLT16_MAX__ with_llvm=no DESTDIR=/export install

FROM postgres-alpine-base AS postgres-clearance
COPY --from=gosu-build /out/gosu /usr/local/bin/gosu
COPY --from=pgvector-build /export/usr/local/ /usr/local/

FROM redis:7.4-alpine AS redis
RUN apk upgrade --no-cache
