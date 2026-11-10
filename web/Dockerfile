FROM node:22-alpine AS build
WORKDIR /app
COPY web/package.json web/tsconfig.json /app/
COPY web/src /app/src
COPY web/index.html /app/index.html
RUN npm install && npm run build

FROM nginx:1.27-alpine
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
