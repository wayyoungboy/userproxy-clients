package outbound

import "testing"

func TestJisuVlessVersionValidation(t *testing.T) {
	for _, tc := range []struct {
		version int
		uid     uint64
		valid   bool
	}{
		{0, 0, true}, {255, 123, true}, {255, 0, false}, {-1, 123, false}, {1, 123, false}, {256, 123, false},
	} {
		option := VlessOption{Name: "test", Server: "127.0.0.1", Port: 443, UUID: "11111111-1111-1111-1111-111111111111", Version: tc.version, UID: tc.uid}
		_, err := NewVless(option)
		if (err == nil) != tc.valid {
			t.Fatalf("version=%d uid=%d: %v", tc.version, tc.uid, err)
		}
	}
}
