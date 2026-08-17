package netx

import (
	"context"
	"errors"
	"net"
	"net/http"
	"net/url"
	"strings"
	"time"
)

// IsLoopbackURL accepts only absolute HTTP(S) URLs whose host resolves to a
// loopback address. The function performs syntactic validation only; the
// custom transport in NewLoopbackClient repeats the resolution check at dial
// time to prevent DNS rebinding and proxy escape.
func IsLoopbackURL(raw string) bool {
	u, err := url.Parse(strings.TrimSpace(raw))
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Hostname() == "" || u.User != nil {
		return false
	}
	host := strings.TrimSpace(strings.Trim(u.Hostname(), "[]"))
	if strings.EqualFold(host, "localhost") {
		return true
	}
	ip := net.ParseIP(host)
	return ip != nil && ip.IsLoopback()
}

// NewLoopbackClient returns an HTTP client that never uses environment proxy
// settings, permits only loopback DNS resolutions, and rejects every redirect. It intentionally does not weaken TLS validation.
func NewLoopbackClient(timeout time.Duration) *http.Client {
	if timeout <= 0 {
		timeout = 10 * time.Second
	}
	dialer := &net.Dialer{Timeout: timeout}
	transport := &http.Transport{
		Proxy: nil,
		DialContext: func(ctx context.Context, network, address string) (net.Conn, error) {
			host, port, err := net.SplitHostPort(address)
			if err != nil {
				return nil, err
			}
			ips, err := net.DefaultResolver.LookupIP(ctx, "ip", host)
			if err != nil || len(ips) == 0 {
				return nil, errors.New("loopback endpoint resolution failed")
			}
			for _, ip := range ips {
				if !ip.IsLoopback() {
					return nil, errors.New("loopback endpoint resolved to a non-loopback address")
				}
			}
			return dialer.DialContext(ctx, network, net.JoinHostPort(ips[0].String(), port))
		},
		ForceAttemptHTTP2: true,
	}
	return &http.Client{
		Transport: transport,
		Timeout:   timeout,
		CheckRedirect: func(req *http.Request, via []*http.Request) error {
			return errors.New("redirects are prohibited for loopback agent calls")
		},
	}
}

// LoopbackHTTPClient is the compatibility name used by discovery and
// route-attestation code. It preserves the stricter NewLoopbackClient
// transport contract.
func LoopbackHTTPClient(timeout time.Duration) *http.Client {
	return NewLoopbackClient(timeout)
}
