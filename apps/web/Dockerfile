# Web image. Build context: the repository root (the lock file lives there).

FROM node:22-alpine AS build
WORKDIR /repo
COPY package.json package-lock.json ./
COPY apps/web/package.json apps/web/
RUN npm ci
COPY apps/web apps/web
RUN npm run build --workspace apps/web

FROM node:22-alpine
ARG GIT_SHA=unknown
ENV NODE_ENV=production GIT_SHA=$GIT_SHA HOSTNAME=0.0.0.0 PORT=3000
WORKDIR /app
# The standalone output keeps the workspace layout, so the server is at apps/web/server.js.
COPY --from=build /repo/apps/web/.next/standalone ./
COPY --from=build /repo/apps/web/.next/static apps/web/.next/static
COPY --from=build /repo/apps/web/public apps/web/public
USER node
EXPOSE 3000
HEALTHCHECK --interval=15s --timeout=3s --start-period=10s --retries=3 \
  CMD ["wget", "-q", "-O", "/dev/null", "http://127.0.0.1:3000/healthz"]
CMD ["node", "apps/web/server.js"]
