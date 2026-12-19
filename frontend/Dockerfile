FROM node:24-alpine AS build
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ .
COPY fixtures/ /app/fixtures/
ARG NEXT_PUBLIC_AGENTFLIGHT_API_URL=http://localhost:8000/api/v1
ENV NEXT_PUBLIC_AGENTFLIGHT_API_URL=$NEXT_PUBLIC_AGENTFLIGHT_API_URL
RUN npm run build
FROM nginx:1.29-alpine
COPY frontend/nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/frontend/out /usr/share/nginx/html
EXPOSE 80
