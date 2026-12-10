package main

import (
	"bytes"
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"strconv"
	"strings"
	"time"
)

// shortcut: 适配 APK 2.1.5；服务端变更协议时更新发现地址和公共传输参数。
const transportKeyHex = "235d722c552552393452393a4d69696300000000000000000000000000000000"
const transportIVHex = "21424a687d6425254a4e3744693a377e"

var discoveryURLs = []string{
	"https://sojj98374920ps.oss-ap-northeast-1.aliyuncs.com/serverV2t",
	"https://sourcejs-1318001931.cos.ap-hongkong.myqcloud.com/serverV2t",
	"https://bucket-cjk06p.s3.ap-southeast-1.amazonaws.com/serverV2t",
}

type apiClient struct {
	http    *http.Client
	machine string
}
type envelope struct {
	Ret  int             `json:"ret"`
	Msg  string          `json:"msg"`
	Data json.RawMessage `json:"data"`
}
type apiError struct{ message string }

func (e *apiError) Error() string { return e.message }

func encrypt(plain []byte) []byte {
	key, _ := hex.DecodeString(transportKeyHex)
	iv, _ := hex.DecodeString(transportIVHex)
	block, _ := aes.NewCipher(key)
	n := aes.BlockSize - len(plain)%aes.BlockSize
	plain = append(bytes.Clone(plain), bytes.Repeat([]byte{byte(n)}, n)...)
	out := make([]byte, len(plain))
	cipher.NewCBCEncrypter(block, iv).CryptBlocks(out, plain)
	return out
}
func decrypt(data []byte) ([]byte, error) {
	if len(data) == 0 || len(data)%aes.BlockSize != 0 {
		return nil, errors.New("invalid encrypted response length")
	}
	key, _ := hex.DecodeString(transportKeyHex)
	iv, _ := hex.DecodeString(transportIVHex)
	block, _ := aes.NewCipher(key)
	out := make([]byte, len(data))
	cipher.NewCBCDecrypter(block, iv).CryptBlocks(out, data)
	n := int(out[len(out)-1])
	if n == 0 || n > aes.BlockSize || !bytes.Equal(out[len(out)-n:], bytes.Repeat([]byte{byte(n)}, n)) {
		return nil, errors.New("invalid encrypted response padding")
	}
	return out[:len(out)-n], nil
}
func (c *apiClient) request(endpoint string, form url.Values, token string, output any) error {
	method := http.MethodGet
	var body io.Reader
	if form != nil {
		method = http.MethodPost
		if len(form) > 0 {
			body = bytes.NewReader(encrypt([]byte(form.Encode())))
		}
	}
	req, err := http.NewRequest(method, endpoint, body)
	if err != nil {
		return err
	}
	if form != nil {
		for key, value := range map[string]string{"terminal": "Android", "timestamp": strconv.FormatInt(time.Now().UnixMilli(), 10), "channelcode": "111111", "versioncode": "29", "platform": "49552daa7f67", "lang": "zh", "bundleid": "com.jsxzlive.nova.tool", "brand": "Google", "model": "Pixel 7", "osversion": "Android 13", "screen": "1080*2400", "machinecode": c.machine} {
			req.Header.Set(key, value)
		}
		if token != "" {
			req.Header.Set("authorization", token)
		}
	}
	resp, err := c.http.Do(req)
	if err != nil {
		return err
	}
	defer resp.Body.Close()
	if resp.StatusCode != http.StatusOK {
		return fmt.Errorf("server returned HTTP %d", resp.StatusCode)
	}
	data, err := io.ReadAll(io.LimitReader(resp.Body, 8*1024*1024+1))
	if err != nil {
		return err
	}
	if len(data) > 8*1024*1024 {
		return errors.New("server response too large")
	}
	plain, err := decrypt(data)
	if err != nil {
		return err
	}
	if form == nil {
		return json.Unmarshal(plain, output)
	}
	var result envelope
	if err = json.Unmarshal(plain, &result); err != nil {
		return errors.New("server returned invalid JSON")
	}
	if result.Ret != 1 {
		return &apiError{fmt.Sprintf("API error %d: %s", result.Ret, result.Msg)}
	}
	return json.Unmarshal(result.Data, output)
}
func (c *apiClient) discover(endpoints []string) ([]string, error) {
	for _, endpoint := range endpoints {
		var config struct {
			Data struct {
				Servers []string `json:"apiServers2"`
			} `json:"data"`
		}
		if err := c.request(endpoint+"?t="+strconv.FormatInt(time.Now().UnixMilli(), 10), nil, "", &config); err != nil {
			continue
		}
		var servers []string
		for _, s := range config.Data.Servers {
			u, err := url.Parse(s)
			if err == nil && (u.Scheme == "http" || u.Scheme == "https") && u.Hostname() != "" && u.User == nil && u.RawQuery == "" && u.Fragment == "" {
				servers = append(servers, strings.TrimRight(s, "/"))
			}
		}
		if len(servers) > 0 {
			return servers, nil
		}
	}
	return nil, errors.New("cannot discover API servers; check network connectivity")
}
func (c *apiClient) nodes(servers []string, account, password string) ([]map[string]json.RawMessage, error) {
	var last error
	for _, server := range servers {
		var login struct {
			Token string `json:"token"`
		}
		err := c.request(server+"/api/v2/user/passport/loginByAccount", url.Values{"account": {account}, "password": {password}}, "", &login)
		if err != nil {
			var apiErr *apiError
			if errors.As(err, &apiErr) {
				return nil, err
			}
			last = err
			continue
		}
		if login.Token == "" {
			return nil, errors.New("login response has no token")
		}
		var result struct {
			Nodes []map[string]json.RawMessage `json:"nodes"`
		}
		if err = c.request(server+"/api/v2/hall/servers", url.Values{"route": {"0"}}, login.Token, &result); err != nil {
			return nil, err
		}
		return result.Nodes, nil
	}
	return nil, fmt.Errorf("cannot reach API servers: %w", last)
}
func configuration(nodes []map[string]json.RawMessage, username, password, secret string) (map[string]any, error) {
	if username == "" || password == "" || secret == "" {
		return nil, errors.New("PROXY_USERNAME, PROXY_PASSWORD and CONTROLLER_SECRET must be set")
	}
	if strings.Contains(username, ":") || strings.ContainsAny(username+password, "\r\n") {
		return nil, errors.New("invalid proxy authentication value")
	}
	var proxies []map[string]json.RawMessage
	var names, us []string
	seen := map[string]bool{}
	for _, raw := range nodes {
		var available bool
		if value, ok := raw["available"]; ok {
			if err := json.Unmarshal(value, &available); err != nil {
				return nil, errors.New("invalid node availability")
			}
			if !available {
				continue
			}
		}
		var name, host, protocol, nation string
		var class, port int
		if json.Unmarshal(raw["name"], &name) != nil || json.Unmarshal(raw["server"], &host) != nil || json.Unmarshal(raw["type"], &protocol) != nil || json.Unmarshal(raw["port"], &port) != nil || json.Unmarshal(raw["node_class"], &class) != nil || name == "" || host == "" || port < 1 || port > 65535 || (protocol != "vless" && protocol != "anytls") {
			return nil, errors.New("server returned an invalid node")
		}
		name += "_" + strconv.Itoa(class)
		if seen[name] {
			return nil, errors.New("server returned duplicate node names")
		}
		seen[name] = true
		if uid, err := strconv.ParseUint(strings.TrimSpace(string(raw["uid"])), 10, 64); err != nil || uid == 0 {
			return nil, errors.New("server returned an invalid uid")
		}
		node := make(map[string]json.RawMessage, len(raw))
		for k, v := range raw {
			node[k] = v
		}
		for _, k := range []string{"id", "available", "node_status", "delay", "name_en", "nation", "labels", "filters", "icon", "node_class"} {
			delete(node, k)
		}
		node["name"], _ = json.Marshal(name)
		proxies = append(proxies, node)
		names = append(names, name)
		_ = json.Unmarshal(raw["nation"], &nation)
		if nation == "us" {
			us = append(us, name)
		}
	}
	if len(proxies) == 0 {
		return nil, errors.New("account has no available nodes")
	}
	var groups []map[string]any
	choices := names
	var rules []string
	if len(us) > 0 {
		groups = append(groups, map[string]any{"name": "US", "type": "select", "proxies": us})
		choices = append([]string{"US"}, names...)
		for _, domain := range []string{"googleapis.com", "googleusercontent.com", "accounts.google.com", "antigravity.google", "antigravity.google.com"} {
			rules = append(rules, "DOMAIN-SUFFIX,"+domain+",US")
		}
	}
	groups = append(groups, map[string]any{"name": "PROXY", "type": "select", "proxies": choices})
	for _, cidr := range []string{"10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "127.0.0.0/8", "169.254.0.0/16", "100.64.0.0/10"} {
		rules = append([]string{"IP-CIDR," + cidr + ",DIRECT,no-resolve"}, rules...)
	}
	for _, cidr := range []string{"::1/128", "fc00::/7", "fe80::/10"} {
		rules = append([]string{"IP-CIDR6," + cidr + ",DIRECT,no-resolve"}, rules...)
	}
	rules = append(rules, "MATCH,PROXY")
	return map[string]any{
		"mixed-port": 14869, "allow-lan": true, "bind-address": "*",
		"external-controller": "0.0.0.0:14870", "secret": secret,
		"authentication": []string{username + ":" + password},
		"mode":           "rule", "log-level": "info",
		"profile": map[string]bool{"store-selected": true},
		"dns": map[string]any{
			"enable":                  true,
			"nameserver":              []string{"https://doh.pub/dns-query", "https://dns.alidns.com/dns-query"},
			"proxy-server-nameserver": []string{"system"},
		},
		"proxies": proxies, "proxy-groups": groups, "rules": rules,
	}, nil
}
func writeConfig(path string, config map[string]any) error {
	data, err := json.Marshal(config)
	if err != nil {
		return err
	}
	// Normalize escaped slashes for YAML readers without rounding integer UIDs.
	decoder := json.NewDecoder(bytes.NewReader(data))
	decoder.UseNumber()
	var normalized any
	if err = decoder.Decode(&normalized); err != nil {
		return err
	}
	data, err = json.MarshalIndent(normalized, "", "  ")
	if err != nil {
		return err
	}
	dir := filepath.Dir(path)
	if err = os.MkdirAll(dir, 0700); err != nil {
		return err
	}
	f, err := os.CreateTemp(dir, ".config-*.tmp")
	if err != nil {
		return err
	}
	defer os.Remove(f.Name())
	if _, err = f.Write(append(data, '\n')); err != nil {
		f.Close()
		return err
	}
	if err = f.Sync(); err != nil {
		f.Close()
		return err
	}
	if err = f.Close(); err != nil {
		return err
	}
	if old, err := os.ReadFile(path); err == nil {
		backup := path + ".bak." + strconv.FormatInt(time.Now().UnixNano(), 10)
		if err = os.WriteFile(backup, old, 0600); err != nil {
			return err
		}
	} else if !os.IsNotExist(err) {
		return err
	}
	return os.Rename(f.Name(), path)
}
func machineCode(path string) (string, error) {
	if b, err := os.ReadFile(path); err == nil {
		s := strings.TrimSpace(string(b))
		b, err := hex.DecodeString(s)
		if err != nil || len(b) != 16 {
			return "", errors.New("invalid stored machine code")
		}
		return s, nil
	} else if !os.IsNotExist(err) {
		return "", err
	}
	var data [16]byte
	if _, err := rand.Read(data[:]); err != nil {
		return "", err
	}
	s := hex.EncodeToString(data[:])
	return s, os.WriteFile(path, []byte(s), 0600)
}
func run() error {
	account := flag.String("account", "", "Jisu account email (password is read from stdin)")
	output := flag.String("out", "/config/config.yaml", "output config path")
	flag.Parse()
	if *account == "" {
		return errors.New("--account is required")
	}
	pass, err := io.ReadAll(io.LimitReader(os.Stdin, 4097))
	if err != nil {
		return err
	}
	if len(pass) > 4096 {
		return errors.New("password input too long")
	}
	password := strings.TrimRight(string(pass), "\r\n")
	if password == "" {
		return errors.New("password must not be empty")
	}
	if err = os.MkdirAll(filepath.Dir(*output), 0700); err != nil {
		return err
	}
	machine, err := machineCode(filepath.Join(filepath.Dir(*output), "machinecode"))
	if err != nil {
		return err
	}
	client := &apiClient{http: &http.Client{Timeout: 20 * time.Second}, machine: machine}
	servers, err := client.discover(discoveryURLs)
	if err != nil {
		return err
	}
	nodes, err := client.nodes(servers, *account, password)
	if err != nil {
		return err
	}
	config, err := configuration(nodes, os.Getenv("PROXY_USERNAME"), os.Getenv("PROXY_PASSWORD"), os.Getenv("CONTROLLER_SECRET"))
	if err != nil {
		return err
	}
	if err = writeConfig(*output, config); err != nil {
		return err
	}
	fmt.Printf("Saved %d nodes to %s\n", len(config["proxies"].([]map[string]json.RawMessage)), *output)
	return nil
}
func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "Configuration failed:", err)
		os.Exit(1)
	}
}
