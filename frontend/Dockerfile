FROM node:24.22.1-trixie-slim@sha256:43b9ba1142b8dcf33fa8f922ca1be85714adc444e0586c7cf7726daaeabc1bea AS build
WORKDIR /app
RUN chown node:node /app
USER 1000
COPY --chown=node:node package.json package-lock.json ./
RUN npm ci
COPY --chown=node:node . .
RUN npm run build

FROM nginx:1.31.11-alpine3.24@sha256:25a0ee122bb000ec1286aa01f6dd34c8e01fb1a2c730e723398c513093cdc2c8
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
