package provider

import (
	"context"
	"fmt"
	"sync/atomic"
	"testing"
	"time"

	"github.com/metacubex/mihomo/common/utils"
	C "github.com/metacubex/mihomo/constant"
)

type fakeHealthProxy struct {
	C.Proxy
	name      string
	calls     atomic.Int32
	delay     time.Duration
	inFlight  *atomic.Int32
	maxFlight *atomic.Int32
}

func (f *fakeHealthProxy) Name() string {
	return f.name
}

func (f *fakeHealthProxy) AliveForTestUrl(string) bool {
	return true
}

func (f *fakeHealthProxy) LastDelayForTestUrl(string) uint16 {
	return 42
}

func (f *fakeHealthProxy) URLTest(ctx context.Context, _ string, _ utils.IntRanges[uint16]) (uint16, error) {
	if f.inFlight != nil && f.maxFlight != nil {
		cur := f.inFlight.Add(1)
		for {
			prev := f.maxFlight.Load()
			if cur <= prev || f.maxFlight.CompareAndSwap(prev, cur) {
				break
			}
		}
		defer f.inFlight.Add(-1)
	}
	f.calls.Add(1)
	if f.delay > 0 {
		select {
		case <-time.After(f.delay):
		case <-ctx.Done():
			return 0, ctx.Err()
		}
	}
	return 42, nil
}

func newFakeProxies(count int, delay time.Duration, inFlight, maxFlight *atomic.Int32) ([]*fakeHealthProxy, []C.Proxy) {
	fakes := make([]*fakeHealthProxy, count)
	proxies := make([]C.Proxy, count)
	for i := 0; i < count; i++ {
		fakes[i] = &fakeHealthProxy{
			name:      fmt.Sprintf("node-%d", i),
			delay:     delay,
			inFlight:  inFlight,
			maxFlight: maxFlight,
		}
		proxies[i] = fakes[i]
	}
	return fakes, proxies
}

func waitForTotalCalls(t *testing.T, fakes []*fakeHealthProxy, target int32, timeout time.Duration) {
	t.Helper()
	deadline := time.Now().Add(timeout)
	for time.Now().Before(deadline) {
		var total int32
		for _, f := range fakes {
			total += f.calls.Load()
		}
		if total >= target {
			return
		}
		time.Sleep(10 * time.Millisecond)
	}
	var total int32
	for _, f := range fakes {
		total += f.calls.Load()
	}
	t.Fatalf("timed out waiting for %d URLTest calls, got %d", target, total)
}

func TestLazyHealthCheckSkipsStartupAndChecksOnFirstTouch(t *testing.T) {
	fakes, proxies := newFakeProxies(3, 0, nil, nil)
	hc := NewHealthCheck(proxies, "https://cp.cloudflare.com/generate_204", 2000, 10, true, nil)
	defer hc.close()

	go hc.process()
	time.Sleep(80 * time.Millisecond)
	for _, f := range fakes {
		if got := f.calls.Load(); got != 0 {
			t.Fatalf("lazy startup check ran unexpectedly: proxy %s calls=%d", f.name, got)
		}
	}

	hc.touch()
	waitForTotalCalls(t, fakes, int32(len(fakes)), 2*time.Second)

	hc.touch()
	time.Sleep(80 * time.Millisecond)
	for _, f := range fakes {
		if got := f.calls.Load(); got != 1 {
			t.Fatalf("immediate repeat touch triggered extra check: proxy %s calls=%d", f.name, got)
		}
	}
}

func TestNonLazyHealthCheckChecksOnStartup(t *testing.T) {
	fakes, proxies := newFakeProxies(3, 0, nil, nil)
	hc := NewHealthCheck(proxies, "https://cp.cloudflare.com/generate_204", 2000, 10, false, nil)
	defer hc.close()

	go hc.process()
	waitForTotalCalls(t, fakes, int32(len(fakes)), 2*time.Second)
}

func TestHealthCheckConcurrencyLimit(t *testing.T) {
	var inFlight, maxFlight atomic.Int32
	fakes, proxies := newFakeProxies(12, 30*time.Millisecond, &inFlight, &maxFlight)
	hc := NewHealthCheck(proxies, "https://cp.cloudflare.com/generate_204", 2000, 10, true, nil)
	defer hc.close()

	hc.check()
	for _, f := range fakes {
		if got := f.calls.Load(); got != 1 {
			t.Fatalf("proxy %s expected 1 call, got %d", f.name, got)
		}
	}
	if peak := maxFlight.Load(); peak == 0 || peak > defaultHealthCheckConcurrency {
		t.Fatalf("peak concurrent URLTest calls = %d, want 1..%d", peak, defaultHealthCheckConcurrency)
	}
}

func TestSetProxiesRespectsLazy(t *testing.T) {
	fakes1, proxies1 := newFakeProxies(2, 0, nil, nil)
	fakes2, proxies2 := newFakeProxies(2, 0, nil, nil)
	hc := NewHealthCheck(proxies1, "https://cp.cloudflare.com/generate_204", 2000, 10, true, nil)
	defer hc.close()

	bp := &baseProvider{
		name:        "lazy-test",
		proxies:     proxies1,
		healthCheck: hc,
	}
	// Simulate an expired touch, then update proxies: must not probe while idle and must clear lastTouch.
	hc.lastTouch.Store(time.Now().Add(-time.Minute))
	bp.setProxies(proxies2)
	time.Sleep(80 * time.Millisecond)
	for _, f := range append(fakes1, fakes2...) {
		if got := f.calls.Load(); got != 0 {
			t.Fatalf("setProxies probed untouched/expired lazy provider: %s calls=%d", f.name, got)
		}
	}
	if !hc.lastTouch.Load().IsZero() {
		t.Fatalf("expected expired lastTouch to be cleared on setProxies")
	}

	// First touch after proxy update should probe the new proxies.
	hc.touch()
	waitForTotalCalls(t, fakes2, int32(len(fakes2)), 2*time.Second)
}
