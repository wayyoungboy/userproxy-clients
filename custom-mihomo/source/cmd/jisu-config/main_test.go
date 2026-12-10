package main

import (
	"encoding/hex"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/metacubex/mihomo/common/yaml"
)

func testNode() map[string]json.RawMessage {
	var n map[string]json.RawMessage
	_ = json.Unmarshal([]byte(`{"name":"US-test","nation":"us","node_class":1,"available":true,"server":"example.invalid","type":"vless","port":443,"uuid":"11111111-1111-1111-1111-111111111111","version":255,"uid":18446744073709551615}`), &n)
	return n
}
func TestAPKCrypto(t *testing.T) {
	asset, err := hex.DecodeString("96216063062ecb18a5312912d169f7d5481bf593385114f2bedf9d5d8edddf319048e7d6ece21692ef0179c2cf2ab746fc7a244b90ff648f25e4a1014aea02d87e6d4e876d537b8c4e5759269e566002addc6dacf43467a10b84360f5f392c5ab5e5681895a165217cec8dd3dbf3f5a9b8dbb1f3a1e9bba4a58bf092e9251686")
	if err != nil {
		t.Fatal(err)
	}
	plain, err := decrypt(asset)
	if err != nil {
		t.Fatal(err)
	}
	var config map[string]any
	if json.Unmarshal(plain, &config) != nil || config["channelCode"] != "111111" {
		t.Fatal("cannot decrypt real APK configuration")
	}
	for _, s := range []string{"", "a", strings.Repeat("x", 16)} {
		b, err := decrypt(encrypt([]byte(s)))
		if err != nil || string(b) != s {
			t.Fatalf("round trip failed: %v", err)
		}
	}
	for _, data := range [][]byte{nil, {1}, make([]byte, 16)} {
		if _, err := decrypt(data); err == nil {
			t.Fatal("accepted malformed ciphertext")
		}
	}
}
func TestLoginAndConfig(t *testing.T) {
	var server *httptest.Server
	server = httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var payload any
		switch r.URL.Path {
		case "/discovery":
			payload = map[string]any{"data": map[string]any{"apiServers2": []string{server.URL}}}
		case "/api/v2/user/passport/loginByAccount":
			if r.Header.Get("machinecode") == "" || r.Header.Get("platform") != "49552daa7f67" {
				t.Error("missing client headers")
			}
			b, _ := io.ReadAll(r.Body)
			b, err := decrypt(b)
			if err != nil {
				t.Error(err)
			}
			form, err := url.ParseQuery(string(b))
			if err != nil || form.Get("account") != "test@example.invalid" || form.Get("password") != "unit-test-password" {
				t.Error("incorrect login body")
			}
			payload = map[string]any{"ret": 1, "data": map[string]any{"token": "unit-test-token"}}
		case "/api/v2/hall/servers":
			if r.Header.Get("authorization") != "unit-test-token" {
				t.Error("missing authorization")
			}
			payload = map[string]any{"ret": 1, "data": map[string]any{"nodes": []map[string]json.RawMessage{testNode()}}}
		default:
			t.Error("unexpected request path")
			w.WriteHeader(404)
			return
		}
		b, err := json.Marshal(payload)
		if err != nil {
			t.Error(err)
		}
		_, _ = w.Write(encrypt(b))
	}))
	defer server.Close()
	c := &apiClient{http: server.Client(), machine: "11111111111111111111111111111111"}
	servers, err := c.discover([]string{server.URL + "/discovery"})
	if err != nil {
		t.Fatal(err)
	}
	ns, err := c.nodes(servers, "test@example.invalid", "unit-test-password")
	if err != nil {
		t.Fatal(err)
	}
	config, err := configuration(ns, "proxy", "unit-proxy-password", "unit-controller-secret")
	if err != nil {
		t.Fatal(err)
	}
	if config["allow-lan"] != true || config["bind-address"] != "*" {
		t.Fatal("LAN access disabled")
	}
	dns := config["dns"].(map[string]any)
	if dns["enable"] != true || strings.Join(dns["proxy-server-nameserver"].([]string), ",") != "system" {
		t.Fatal("proxy endpoint DNS must use the system resolver")
	}
	ps := config["proxies"].([]map[string]json.RawMessage)
	if string(ps[0]["uid"]) != "18446744073709551615" {
		t.Fatal("UID lost precision")
	}
	if _, ok := ps[0]["nation"]; ok {
		t.Fatal("metadata leaked into proxy configuration")
	}
	if !strings.Contains(strings.Join(config["rules"].([]string), "\n"), "googleapis.com,US") {
		t.Fatal("Google does not use US group")
	}
}
func TestInvalidConfiguration(t *testing.T) {
	for _, field := range []string{"uid", "server", "port", "type"} {
		n := testNode()
		delete(n, field)
		if _, err := configuration([]map[string]json.RawMessage{n}, "proxy", "password", "secret"); err == nil {
			t.Fatalf("accepted missing %s", field)
		}
	}
	if _, err := configuration([]map[string]json.RawMessage{testNode()}, "proxy", "", "secret"); err == nil {
		t.Fatal("accepted empty proxy password")
	}
	n := testNode()
	n["available"] = json.RawMessage("false")
	if _, err := configuration([]map[string]json.RawMessage{n}, "proxy", "password", "secret"); err == nil {
		t.Fatal("accepted account without available nodes")
	}
}
func TestAtomicConfigAndMachineCode(t *testing.T) {
	dir := t.TempDir()
	p := filepath.Join(dir, "config.yaml")
	if err := os.WriteFile(p, []byte("old"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := writeConfig(p, map[string]any{"invalid": make(chan int)}); err == nil {
		t.Fatal("accepted invalid JSON")
	}
	old, _ := os.ReadFile(p)
	if string(old) != "old" {
		t.Fatal("invalid config destroyed existing config")
	}
	if err := writeConfig(p, map[string]any{"mixed-port": 14869}); err != nil {
		t.Fatal(err)
	}
	info, _ := os.Stat(p)
	if info.Mode().Perm() != 0600 {
		t.Fatal("config permissions are not private")
	}
	backups, _ := filepath.Glob(p + ".bak.*")
	if len(backups) != 1 {
		t.Fatal("missing backup")
	}
	b, _ := os.ReadFile(backups[0])
	if string(b) != "old" {
		t.Fatal("incorrect backup")
	}
	p = filepath.Join(dir, "machinecode")
	a, err := machineCode(p)
	if err != nil {
		t.Fatal(err)
	}
	bcode, err := machineCode(p)
	if err != nil || a != bcode {
		t.Fatal("machine identity changed")
	}
}

func TestEscapedServerFieldsAreValidYAML(t *testing.T) {
	path := filepath.Join(t.TempDir(), "config.yaml")
	cfg := map[string]any{"public-key-sha256": json.RawMessage(`"test\/public\/key="`), "uid": json.RawMessage(`18446744073709551615`)}
	if err := writeConfig(path, cfg); err != nil {
		t.Fatal(err)
	}
	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var decoded map[string]any
	if err = yaml.Unmarshal(data, &decoded); err != nil {
		t.Fatalf("generated config is not valid YAML: %v", err)
	}
	if decoded["public-key-sha256"] != "test/public/key=" {
		t.Fatal("key was changed")
	}
	if !strings.Contains(string(data), "18446744073709551615") {
		t.Fatal("UID lost precision")
	}
}
