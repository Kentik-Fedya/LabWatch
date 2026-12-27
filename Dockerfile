FROM golang:1.25-alpine AS windows-build
WORKDIR /src
COPY native/go.mod ./
RUN go mod download golang.org/x/sys
COPY native/ ./
RUN gofmt -w *.go && go test ./... && CGO_ENABLED=0 GOOS=windows GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o /out/LabWatch.exe .

FROM node:22-alpine AS scanner
WORKDIR /scan
RUN npm install --ignore-scripts --no-fund --no-audit jsqr@1.4.0 && mkdir /vendor && cp node_modules/jsqr/dist/jsQR.js /vendor/ && cp node_modules/jsqr/LICENSE* /vendor/

FROM python:3.12-slim AS catalog
WORKDIR /catalog
COPY build_catalog.py ./
RUN python build_catalog.py

FROM python:3.12-slim AS base
COPY native/apps.json /app/native/apps.json
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN groupadd -g 10001 labwatch && useradd -u 10001 -g 10001 -M labwatch
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

FROM base AS browser-test
RUN apt-get update -qq && apt-get install -y --no-install-recommends chromium-headless-shell fonts-liberation >/dev/null && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir playwright==1.56.0
COPY --from=windows-build /out/LabWatch.exe ./LabWatch.exe
COPY labwatch ./labwatch
COPY --from=catalog /catalog/winget.json ./labwatch/winget.json
COPY --from=scanner /vendor/ ./labwatch/web/
COPY railway_entry.py agent.py run.py ./
COPY tests/ui_smoke.py tests/ui_smoke.py
RUN CHROMIUM_BIN=/usr/bin/chromium-headless-shell python -B tests/ui_smoke.py && touch /tmp/verified

FROM base AS release
COPY --from=browser-test /tmp/verified /tmp/verified
RUN rm /tmp/verified
COPY labwatch ./labwatch
COPY --from=catalog /catalog/winget.json ./labwatch/winget.json
COPY --from=scanner /vendor/ ./labwatch/web/
COPY railway_entry.py agent.py run.py ./
COPY --from=windows-build /out/LabWatch.exe ./LabWatch.exe
EXPOSE 8080
CMD ["python", "railway_entry.py"]
