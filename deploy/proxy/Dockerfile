FROM nginxinc/nginx-unprivileged:1.27-alpine

COPY deploy/proxy/nginx.conf /etc/nginx/conf.d/default.conf
COPY apps/dashboard/index.html /usr/share/nginx/html/index.html

EXPOSE 8080
