FROM pgvector/pgvector:pg16-trixie@sha256:e6d8e5e37ceb25639628e11ca011b90ff6f2b7beb9c2698b2575f3b0038a4c30 AS postgres
RUN apt-get update && apt-get upgrade -y && rm -rf /var/lib/apt/lists/*

FROM postgres:16-alpine3.24@sha256:6d14bd89e560af73e76c1ce98b4f1a655b54df8799135d84e857d2b5e9607da8 AS postgres-alpine-base
RUN apk upgrade --no-cache

FROM golang:1.27.5-alpine3.24@sha256:b06f2e2c1335c73a9a528db388690cf5190e2d93d1352bfe962ddd2cfc21b968 AS gosu-build
# Pin gosu and its patched Linux support dependency. Go verifies modules with
# the public checksum database. The resulting binary is the only copied file.
ENV CGO_ENABLED=0 GOTOOLCHAIN=local
WORKDIR /build
RUN go mod init nextwork.local/gosu-build \
    && go get github.com/tianon/gosu@29b939aa5bd4dc588af765b8248f6e39150d2565 golang.org/x/sys@v0.44.0 \
    && go build -trimpath -ldflags='-s -w' -o /out/gosu github.com/tianon/gosu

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

FROM redis:7.4-alpine@sha256:7f7d30b7fdd09467bac58198a1f166dd69789d348d4fe859cccb20e0cf287fbe AS redis
RUN apk upgrade --no-cache
