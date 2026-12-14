package main

import (
	"testing"

	"workbuddy2api-hub/wb-gateway/internal/dispatch"
)

func accountsFixture() []dispatch.Account {
	return []dispatch.Account{
		{UID: "cn-acct-1", Realm: "cn", Enabled: true,
			Models: []string{"hy4flash-free", "hy3", "deepseek-v4.1-flash", "glm-5.3"}},
		{UID: "codearts-acct-1", Realm: "codearts", Enabled: true,
			Models: []string{"deepseek-v4.1-flash-1017", "kimi-k3.1-pro", "glm-5.3", "deepseek-v4.1-flash"}},
	}
}

func TestAutoRouteFreeModelGoesCN(t *testing.T) {
	for _, model := range []string{"hy4flash-free", "hy3", "hy4-preview-f", "hy4free"} {
		if got := autoRouteRealm(model, nil, accountsFixture(), nil, "codearts"); got != "cn" {
			t.Fatalf("%s routed to %q, want cn", model, got)
		}
	}
}

func TestAutoRouteCodeArtsOnlyModel(t *testing.T) {
	for _, model := range []string{"deepseek-v4.1-flash-1017", "kimi-k3.1-pro"} {
		if got := autoRouteRealm(model, nil, accountsFixture(), nil, "cn"); got != "codearts" {
			t.Fatalf("%s routed to %q, want codearts", model, got)
		}
	}
}

func TestAutoRouteSharedModelFollowsDefault(t *testing.T) {
	// glm-5.3 exists on both sides; the panel default decides.
	if got := autoRouteRealm("glm-5.3", nil, accountsFixture(), nil, "codearts"); got != "codearts" {
		t.Fatalf("shared model should follow default codearts, got %q", got)
	}
	if got := autoRouteRealm("glm-5.3", nil, accountsFixture(), nil, "cn"); got != "cn" {
		t.Fatalf("shared model should follow default cn, got %q", got)
	}
}

func TestAutoRouteUnknownModelFollowsDefault(t *testing.T) {
	if got := autoRouteRealm("never-heard-of-this", nil, accountsFixture(), nil, "codearts"); got != "codearts" {
		t.Fatalf("unknown model should follow default, got %q", got)
	}
}

func TestAutoRouteEmptyCatalogueFallsBack(t *testing.T) {
	// A cold process has no catalogues yet; routing must not guess.
	if got := autoRouteRealm("deepseek-v4.1-flash-1017", nil, nil, nil, "cn"); got != "cn" {
		t.Fatalf("empty catalogue should follow default, got %q", got)
	}
}

func TestAutoRouteUsesRouteModelsWhenAccountListEmpty(t *testing.T) {
	// Account has no Models but the per-route catalogue knows it.
	accts := []dispatch.Account{
		{UID: "a", Realm: "codearts", Enabled: true},
	}
	routes := map[string]map[string][]string{"a": {"chat": {"special-model"}}}
	if got := autoRouteRealm("special-model", nil, accts, routes, "cn"); got != "codearts" {
		t.Fatalf("route catalogue should have been used, got %q", got)
	}
}

func TestAutoRouteIgnoresDisabledAccounts(t *testing.T) {
	accts := []dispatch.Account{
		{UID: "a", Realm: "codearts", Enabled: false, Models: []string{"only-model"}},
	}
	if got := autoRouteRealm("only-model", nil, accts, nil, "cn"); got != "cn" {
		t.Fatalf("disabled account should not sway routing, got %q", got)
	}
}

func TestAutoRouteWhitelistPriority(t *testing.T) {
	// 2.2.7 的白名单优先规则：某个模型只在一个出口勾选 -> 去那个出口。
	exposed := map[string][]string{
		"cn":       {"hy4flash-free", "glm-5.4"},
		"codearts": {"GLM-5.2", "deepseek-v4.1-flash-1017"},
	}
	accts := []dispatch.Account{
		{UID: "cn1", Realm: "cn", Enabled: true, Models: []string{"glm-5.2", "glm-5.4", "hy4flash-free"}},
		{UID: "ca1", Realm: "codearts", Enabled: true, Models: []string{"GLM-5.2", "glm-5.4", "deepseek-v4.1-flash-1017"}},
	}
	// GLM-5.2：两边都能服务，但只有 codearts 勾选 -> codearts（否则 cn 会 11102）
	if got := autoRouteRealm("GLM-5.2", exposed, accts, nil, "cn"); got != "codearts" {
		t.Fatalf("GLM-5.2 should go codearts by whitelist priority, got %q", got)
	}
	// glm-5.4：只有 cn 勾选 -> cn
	if got := autoRouteRealm("glm-5.4", exposed, accts, nil, "codearts"); got != "cn" {
		t.Fatalf("glm-5.4 should go cn by whitelist priority, got %q", got)
	}
	// 两边都勾选（或都不在表里）的模型不受白名单影响，跟随 defaultRealm
	if got := autoRouteRealm("glm-5.3-flash", exposed, accts, nil, "cn"); got != "cn" {
		t.Fatalf("shared model should follow default, got %q", got)
	}
}
