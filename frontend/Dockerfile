FROM node:22-alpine AS ui-build
WORKDIR /build/react-ui
COPY react-ui/package.json ./
RUN npm install --no-audit --no-fund
COPY react-ui/ ./
COPY frontend/assets/ /build/frontend/assets/
RUN npm run build

FROM nginx:alpine
COPY frontend/ /usr/share/nginx/html/
RUN cp /usr/share/nginx/html/index.html /usr/share/nginx/html/legacy.html && \
    sed -i 's|</body>|<script src="/legacy-bridge.js?v=question-detail-v3"></script></body>|' /usr/share/nginx/html/legacy.html
COPY --from=ui-build /build/react-ui/dist/ /usr/share/nginx/html/
EXPOSE 80