FROM golang:1.25-alpine AS windows-build
WORKDIR /src
COPY native/go.mod ./
RUN go mod download golang.org/x/sys
COPY native/ ./
RUN gofmt -w *.go && go test ./... && CGO_ENABLED=0 GOOS=windows GOARCH=amd64 go build -trimpath -ldflags="-s -w" -o /out/LabWatch.exe .

FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
RUN groupadd -g 10001 labwatch && useradd -u 10001 -g 10001 -M labwatch
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY labwatch ./labwatch
COPY railway_entry.py agent.py run.py ./
COPY --from=windows-build /out/LabWatch.exe ./LabWatch.exe
EXPOSE 8080
CMD ["python", "railway_entry.py"]
