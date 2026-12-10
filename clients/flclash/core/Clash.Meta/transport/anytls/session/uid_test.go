package session

import (
	"context"
	"io"
	"math"
	"net"
	"strconv"
	"sync/atomic"
	"testing"
	"time"

	"github.com/metacubex/mihomo/transport/anytls/padding"
	"github.com/metacubex/mihomo/transport/anytls/util"
)

func TestUIDSettingsOnWire(t *testing.T) {
	for _, uid := range []uint64{0, 123, math.MaxUint64} {
		t.Run(strconv.FormatUint(uid, 10), func(t *testing.T) {
			local, remote := net.Pipe()
			defer remote.Close()
			deadline := time.Now().Add(3 * time.Second)
			if err := local.SetDeadline(deadline); err != nil {
				t.Fatal(err)
			}
			if err := remote.SetDeadline(deadline); err != nil {
				t.Fatal(err)
			}
			var scheme atomic.Pointer[padding.PaddingFactory]
			if !padding.UpdatePaddingScheme([]byte("stop=0"), &scheme) {
				t.Fatal("invalid test padding")
			}
			client := NewClient(context.Background(), func(context.Context) (net.Conn, error) { return local, nil }, &scheme, "mihomo/test", time.Minute, time.Minute, 0, false, uid)
			defer client.Close()
			result := make(chan error, 1)
			go func() {
				stream, err := client.CreateStream(context.Background())
				if err == nil {
					_, err = stream.Write([]byte("x"))
				}
				result <- err
			}()
			var header rawHeader
			if _, err := io.ReadFull(remote, header[:]); err != nil {
				t.Fatal(err)
			}
			if header.Cmd() != cmdSettings || header.StreamID() != 0 {
				t.Fatalf("unexpected settings frame: %x", header)
			}
			payload := make([]byte, header.Length())
			if _, err := io.ReadFull(remote, payload); err != nil {
				t.Fatal(err)
			}
			settings := util.StringMapFromBytes(payload)
			if settings["v"] != "2" {
				t.Fatalf("missing protocol version: %v", settings)
			}
			actual, present := settings["uid"]
			if uid == 0 {
				if present {
					t.Fatal("standard AnyTLS must omit uid")
				}
			} else if !present || actual != strconv.FormatUint(uid, 10) {
				t.Fatalf("incorrect uid: %q", actual)
			}
			if _, err := io.ReadFull(remote, header[:]); err != nil {
				t.Fatal(err)
			}
			if header.Cmd() != cmdSYN || header.StreamID() != 1 || header.Length() != 0 {
				t.Fatalf("unexpected stream frame: %x", header)
			}
			if _, err := io.ReadFull(remote, header[:]); err != nil {
				t.Fatal(err)
			}
			if header.Cmd() != cmdPSH || header.StreamID() != 1 || header.Length() != 1 {
				t.Fatalf("unexpected data frame: %x", header)
			}
			var data [1]byte
			if _, err := io.ReadFull(remote, data[:]); err != nil {
				t.Fatal(err)
			}
			if data[0] != 'x' {
				t.Fatal("incorrect stream payload")
			}
			if err := <-result; err != nil {
				t.Fatal(err)
			}
		})
	}
}
