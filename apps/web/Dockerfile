FROM node:24.22.3-alpine3.24@sha256:116b800c3754b440ee0aa3ed2f20f5bf3d99a554bfd9adeea09ea8017f6e85f5 AS build
WORKDIR /app
RUN apk upgrade --no-cache \
    && rm -rf /usr/local/lib/node_modules /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/yarn /usr/local/bin/yarnpkg /opt/yarn-* \
    && wget -q -O /tmp/pnpm.tgz https://registry.npmjs.org/pnpm/-/pnpm-12.28.0.tgz \
    && echo '2824a6f869598d8b1eb81bf41d99718bd12d8e4497970262832c502bfbc7b5f6  /tmp/pnpm.tgz' | sha256sum -c - \
    && mkdir /opt/pnpm \
    && tar -xzf /tmp/pnpm.tgz --strip-components=1 -C /opt/pnpm \
    && printf '#!/bin/sh\nexec node /opt/pnpm/bin/pnpm.mjs "$@"\n' > /usr/local/bin/pnpm \
    && chmod 755 /usr/local/bin/pnpm \
    && rm /tmp/pnpm.tgz
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
RUN --mount=type=cache,target=/root/.local/share/pnpm/store pnpm install --frozen-lockfile
COPY . .
ARG NEXTMOVE_SITE_URL=http://127.0.0.1:3100
ENV NEXTMOVE_SITE_URL=$NEXTMOVE_SITE_URL NEXT_TELEMETRY_DISABLED=1
RUN pnpm build

FROM node:24.22.3-alpine3.24@sha256:116b800c3754b440ee0aa3ed2f20f5bf3d99a554bfd9adeea09ea8017f6e85f5
WORKDIR /app
RUN apk upgrade --no-cache \
    && rm -rf /usr/local/lib/node_modules /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/yarn /usr/local/bin/yarnpkg /opt/yarn-*
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
COPY --from=build --chown=node:node /app/.next/standalone ./
COPY --from=build --chown=node:node /app/.next/static ./.next/static
COPY --from=build --chown=node:node /app/public ./public
COPY --chown=node:node container-entrypoint.mjs ./
USER node
CMD ["node", "container-entrypoint.mjs"]
