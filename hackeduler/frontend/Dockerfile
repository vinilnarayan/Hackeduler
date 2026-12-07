FROM node:22-alpine AS build
WORKDIR /src
COPY package.json package-lock.json ./
RUN npm ci
COPY . .
RUN npm run build

FROM nginx:1.27-alpine
# nginx fills ${HACKEDULER_ALLOWED_HOSTS_RE} into the template at start-up (only HACKEDULER_* variables are replaced)
COPY default.conf.template /etc/nginx/templates/default.conf.template
COPY security-headers.conf /etc/nginx/snippets/security-headers.conf
ENV NGINX_ENVSUBST_FILTER=^HACKEDULER_ HACKEDULER_ALLOWED_HOSTS_RE=.*
COPY --from=build /src/dist /usr/share/nginx/html
EXPOSE 8080
