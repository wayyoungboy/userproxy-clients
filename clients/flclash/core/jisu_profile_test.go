package core

import (
	"fmt"
	"path/filepath"
	"testing"
)

func TestJisuProfileRetainsProtocolFields(t *testing.T) {
	path := writeBaseProfile(t, `proxies:
  - {name: custom-vless, type: vless, server: 127.0.0.1, port: 443, uuid: 11111111-1111-1111-1111-111111111111, version: 255, uid: 18446744073709551615}
  - {name: custom-anytls, type: anytls, server: 127.0.0.1, port: 443, password: example-secret, uid: 18446744073709551615}
rules: ["MATCH,DIRECT"]
`)
	base, err := handleGetProfileBase(PathParams{Path: path})
	if err != nil {
		t.Fatal(err)
	}
	output := filepath.Join(t.TempDir(), "config.yaml")
	cfg, err := loadConfigWithBase(&SetupBase{Path: path, Overlay: overlayOf(t, base, nil, nil)}, output)
	if err != nil {
		t.Fatal(err)
	}
	for _, name := range []string{"custom-vless", "custom-anytls"} {
		if cfg.Proxies[name] == nil {
			t.Fatalf("missing proxy %s", name)
		}
	}
	raw, err := readRawConfig(output)
	if err != nil {
		t.Fatal(err)
	}
	if len(raw.Proxy) != 2 {
		t.Fatalf("proxy count = %d", len(raw.Proxy))
	}
	for _, proxy := range raw.Proxy {
		if fmt.Sprint(proxy["uid"]) != "18446744073709551615" {
			t.Fatalf("uid lost precision: %v", proxy["uid"])
		}
		if proxy["type"] == "vless" && fmt.Sprint(proxy["version"]) != "255" {
			t.Fatalf("lost version: %v", proxy["version"])
		}
	}
}
