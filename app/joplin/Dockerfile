FROM node:24-bookworm-slim
ARG JOPLIN_VERSION=3.7.1
RUN apt-get update && apt-get install -y --no-install-recommends python3 make g++ pkg-config libsecret-1-dev ca-certificates && npm install -g "joplin@${JOPLIN_VERSION}" && npm cache clean --force && rm -rf /var/lib/apt/lists/*
WORKDIR /opt/bridge
COPY bridge.cjs ./
ENV HOME=/joplin NODE_ENV=production LANG=C.UTF-8
USER 10001:10001
CMD ["node","/opt/bridge/bridge.cjs"]
