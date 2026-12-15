package main

import (
	"encoding/json"
	"net"
	"net/http"
	"net/url"
	"os"
	"sort"
	"strings"
	"time"

	"workbuddy2api-hub/wb-gateway/internal/dispatch"
)

// Resident clients retain model discovery while the management worker restarts.
func (d *deepEngine) catalog(w http.ResponseWriter, r *http.Request) {
	p := d.policy.Load()
	fail := func(status int, msg string) { nativeError(streamWriter{w}, "chat", status, false, msg) }
	if !p.current() {
		fail(503, "policy unavailable")
		return
	}
	if p.denied(r.RemoteAddr) {
		fail(403, "access denied")
		return
	}
	realm := r.Header.Get("X-Realm")
	if realm == "" {
		realm = r.URL.Query().Get("realm")
	}
	// PATCHED-BY-OPS (2026-12-15): 不指定 realm 且 Key 未绑出口时，不再退回
	// 默认出口——让 /v1/models 汇总所有出口的模型（多出口共存）。dispatch.Catalog
	// 对 realm=="" 遍历全部账号；绑定了出口的 Key 仍由 k.Realm 覆盖。
	cfg := p.Config
	cfg.Accounts = nil
	for _, a := range p.Accounts {
		if a.Realm == "embeddings" {
			continue
		}
		if byRoute, ok := p.RouteModels[a.UID]; ok {
			a.Models = byRoute["chat"]
		}
		if len(a.Models) > 0 {
			cfg.Accounts = append(cfg.Accounts, a)
		}
	}
	if p.local != nil {
		cfg = p.local.filter(p, cfg)
	}
	secret := deepSecret(r)
	models, ok := dispatch.Catalog(cfg, secret, realm, p.Aliases)
	// PATCHED-BY-OPS (2026-12-15): 本地面板（免登录环回会话）没有 API Key 也
	// 没有 X-Panel-Token；dashboard 启动时用空凭据请求 /v1/models，原来会 401，
	// 前端把 401 当会话失效重新弹出登录框。对环回同源的面板请求放行目录，
	// 返回当前出口账号池实际配置的模型（与面板 token 路径一致）。安全校验
	// 与 Python _panel_ok 对齐：WB_PANEL_LOOPBACK_OPEN + loopback peer/Host +
	// 同源 Origin/Sec-Fetch-Site。
	// 注意：即使 secret 非空也要兜底——浏览器 localStorage 可能残留旧 API Key，
	// dashboard 会把它带在 /v1/models 上；无效 Key 不应让本地免登录面板误判
	// “会话失效”。仅限 loopback 同源面板请求，推理接口不受影响。
	if !ok && panelLoopbackAllowed(r) {
		ids := map[string]bool{}
		now := time.Now().Unix()
		for _, a := range cfg.Accounts {
			if !a.Enabled || a.Expires > 0 && a.Expires <= now ||
				realm != "" && a.Realm != realm {
				continue
			}
			for _, m := range a.Models {
				if m == "" || strings.ContainsAny(m, "*?[]") {
					continue
				}
				ids[m] = true
			}
		}
		for alias, target := range p.Aliases {
			if ids[target] && alias != "" {
				ids[alias] = true
			}
		}
		models = make([]string, 0, len(ids))
		for id := range ids {
			models = append(models, id)
		}
		sort.Strings(models)
		ok = true
	}
	if !ok {
		fail(401, "invalid API key")
		return
	}
	data := make([]map[string]string, 0, len(models))
	for _, id := range models {
		data = append(data, map[string]string{"id": id, "object": "model", "owned_by": "workbuddy"})
	}
	w.Header().Set("Cache-Control", "no-store")
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(map[string]any{"object": "list", "data": data})
}

// panelLoopbackAllowed mirrors the Python worker's loopback panel trust used
// by the local dashboard (WB_PANEL_LOOPBACK_OPEN=1). Deliberately narrow:
// loopback peer, loopback Host, and same-origin Origin / Sec-Fetch-Site.
func panelLoopbackAllowed(r *http.Request) bool {
	switch strings.ToLower(strings.TrimSpace(os.Getenv("WB_PANEL_LOOPBACK_OPEN"))) {
	case "1", "on", "true", "yes":
	default:
		return false
	}
	host, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil {
		host = r.RemoteAddr
	}
	if host != "127.0.0.1" && host != "::1" && host != "[::1]" {
		return false
	}
	// Go net/http moves the Host header into r.Host and removes it from r.Header.
	rawHost := r.Host
	if rawHost == "" {
		rawHost = r.Header.Get("Host")
	}
	rawHost = strings.ToLower(strings.TrimSpace(rawHost))
	hostOnly := rawHost
	if strings.HasPrefix(rawHost, "[") {
		if i := strings.Index(rawHost, "]"); i > 0 {
			hostOnly = rawHost[:i+1]
		}
	} else if i := strings.Index(rawHost, ":"); i >= 0 {
		hostOnly = rawHost[:i]
	}
	if hostOnly != "127.0.0.1" && hostOnly != "localhost" && hostOnly != "[::1]" {
		return false
	}
	if origin := strings.ToLower(strings.TrimSpace(r.Header.Get("Origin"))); origin != "" {
		u, err := url.Parse(origin)
		if err != nil {
			return false
		}
		switch strings.ToLower(u.Hostname()) {
		case "127.0.0.1", "localhost", "::1":
		default:
			return false
		}
	}
	if site := strings.ToLower(strings.TrimSpace(r.Header.Get("Sec-Fetch-Site"))); site != "" &&
		site != "same-origin" && site != "same-site" && site != "none" {
		return false
	}
	return true
}
