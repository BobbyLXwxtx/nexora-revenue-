FROM node:22-alpine AS dashboard-builder

WORKDIR /dashboard
COPY apps/dashboard/package.json ./package.json
RUN npm install --package-lock-only --ignore-scripts \
    && npm ci \
    && npm audit --audit-level=high
COPY apps/dashboard/auth.js ./auth.js
COPY apps/dashboard/dashboard.js ./dashboard.js
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27-alpine

COPY deploy/proxy/nginx.conf /etc/nginx/conf.d/default.conf
COPY apps/dashboard/index.html /usr/share/nginx/html/index.html
COPY apps/dashboard/auth-config.json.template /etc/nginx/templates/auth-config.json.template
COPY --from=dashboard-builder /dashboard/dist/dashboard.js /usr/share/nginx/html/dashboard.js

EXPOSE 8080
