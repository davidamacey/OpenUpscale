FROM node:26.15.1-trixie-slim@sha256:a74d637856659a6f5bb7e8e815a0c9c0be1901711ae0d0279c1e8a53e8d0c27e AS build
WORKDIR /app
RUN chown node:node /app
USER 1000
COPY --chown=node:node package.json package-lock.json ./
RUN npm ci
COPY --chown=node:node . .
RUN npm run build

FROM nginx:1.31.10-alpine3.24@sha256:7fc0fb4af7bf006aeb31aea88069976060f8f0a0a86b667126742cc17f4e31ae
# Security fixes that the pinned image predates.
RUN apk upgrade --no-cache
# A whole nginx.conf, with its pid and temporary files in /tmp, so that any user ID can run it.
LABEL org.opencontainers.image.source=https://github.com/davidamacey/OpenUpscale \
    org.opencontainers.image.licenses=AGPL-3.0-only
COPY nginx/nginx.conf /etc/nginx/nginx.conf
COPY --from=build /app/build /usr/share/nginx/html
# The nginx user of the base image.
USER 101:101
EXPOSE 8080
HEALTHCHECK CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:8080/"]
ENTRYPOINT []
CMD ["nginx", "-g", "daemon off;"]
