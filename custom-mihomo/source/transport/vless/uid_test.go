package vless

import (
	"bytes"
	"encoding/binary"
	"io"
	"net"
	"testing"
	"time"
)

func TestAPKUIDFraming(t *testing.T) {
	for _, version := range []byte{0, 255} {
		t.Run(map[byte]string{0: "standard", 255: "apk"}[version], func(t *testing.T) {
			client, err := NewClient("11111111-1111-1111-1111-111111111111", nil)
			if err != nil {
				t.Fatal(err)
			}
			client.Version = version
			client.UID = 0x0102030405060708
			local, remote := net.Pipe()
			defer local.Close()
			local.SetDeadline(time.Now().Add(3 * time.Second))
			remote.SetDeadline(time.Now().Add(3 * time.Second))
			defer remote.Close()
			conn, err := newConn(local, client, &DstAddr{AddrType: AtypIPv4, Addr: []byte{1, 2, 3, 4}, Port: 443})
			if err != nil {
				t.Fatal(err)
			}
			expected := append([]byte{version}, bytes.Repeat([]byte{0x11}, 16)...)
			if version == 255 {
				expected = binary.BigEndian.AppendUint64(expected, client.UID)
			}
			expected = append(expected, 0, CommandTCP, 1, 187, AtypIPv4, 1, 2, 3, 4, 'x')
			errors := make(chan error, 1)
			go func() { _, e := conn.Write([]byte("x")); errors <- e }()
			got := make([]byte, len(expected))
			if _, err = io.ReadFull(remote, got); err != nil {
				t.Fatal(err)
			}
			if !bytes.Equal(got, expected) {
				t.Fatalf("header mismatch: %x != %x", got, expected)
			}
			if err = <-errors; err != nil {
				t.Fatal(err)
			}
			go func() { _, e := remote.Write([]byte{version, 0, 'y'}); errors <- e }()
			got = make([]byte, 1)
			if _, err = io.ReadFull(conn, got); err != nil {
				t.Fatal(err)
			}
			if got[0] != 'y' {
				t.Fatalf("response payload mismatch")
			}
			if err = <-errors; err != nil {
				t.Fatal(err)
			}
		})
	}
}
