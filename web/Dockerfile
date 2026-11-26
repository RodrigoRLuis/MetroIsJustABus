FROM node:22-alpine AS build
WORKDIR /app
COPY web/package.json web/tsconfig.json web/vite.config.ts /app/
COPY web/src /app/src
COPY web/index.html /app/index.html
RUN npm install && npm run build

FROM nginx:1.27-alpine
COPY web/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
