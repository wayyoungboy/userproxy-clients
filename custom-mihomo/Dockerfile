FROM golang:1.26.5-alpine3.24 AS build
ARG GOPROXY=https://goproxy.cn,https://proxy.golang.org,direct
ENV GOPROXY=$GOPROXY
RUN apk add --no-cache python3
WORKDIR /src
COPY clients/flclash/core/Clash.Meta/go.mod clients/flclash/core/Clash.Meta/go.sum ./
RUN go mod download
COPY clients/flclash/core/Clash.Meta/ ./
COPY custom-mihomo/source/cmd/jisu-config/ ./cmd/jisu-config/
COPY custom-mihomo/standalone-overlay.py /build/standalone-overlay.py
RUN python3 /build/standalone-overlay.py /src /build/overlay
RUN go test -p 4 -timeout 120s ./transport/vless ./transport/anytls/... ./cmd/jisu-config \
    && go test -p 4 -timeout 120s ./adapter/outbound -run '^TestJisuVlessVersionValidation$'
RUN CGO_ENABLED=0 go build -p 4 -overlay /build/overlay/overlay.json -tags with_gvisor -trimpath -buildvcs=false \
    -ldflags '-s -w -X github.com/metacubex/mihomo/constant.Version=v1.19.34-jisu.2' -o /out/mihomo . \
    && CGO_ENABLED=0 go build -trimpath -buildvcs=false -ldflags '-s -w' -o /out/jisu-config ./cmd/jisu-config

FROM alpine:3.24.1
RUN apk add --no-cache ca-certificates curl python3 py3-yaml py3-cryptography
COPY --from=build /out/mihomo /mihomo
COPY --from=build /out/jisu-config /jisu-config
COPY server/ /app/
WORKDIR /config
ENTRYPOINT ["/mihomo"]
CMD ["-d", "/config"]
RUN python3 -m unittest discover -s /app -v
