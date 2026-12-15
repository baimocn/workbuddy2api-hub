package main

// Offline chat IDs from wb_catalog.py, excluding the virtual presets and
// default-* entries filtered by wb_classic_catalog. Never use wildcard access.
var diskChatModels = map[string][]string{
	"cn": {
		// PATCHED-BY-OPS (2026-12-15): 对齐上游 product-config-cn.json 的
		// agents[0].models（WorkBuddy 当前官方模型清单，去掉 fast/balanced/
		// deep 三个虚拟预设）。既不是只留最近用到的 6 个，也不含上游表里
		// 早已淘汰的 deepseek-v3 / kimi-k2.5 / glm-4.6 等历史 ID。
		"hy4std",
		"hy4flash-free",
		"hy4flash",
		"minimax-m4",
		"deepseek-v4.1-flash",
		"glm-5.4",
		"glm-5.3",
		"glm-5.3-flash",
		"glm-5.2",
		"space-bunny",
		"minimax-m3.1-flash",
		"kimi-k3.1-pro",
		"kimi-k3-1",
		"kimi-k2.8-preview",
		"deepseek-v4-pro",
		"step-5",
		"mimo-v2.6-pro",
	},
	"intl": {
		"deepseek-v4.1-flash",
		"deepseek-v4.1-flash-sg",
		"glm-5.3-flash",
		"gpt-6-astra",
		"hy4-preview",
		"gpt-5.6-sol",
		"gpt-5.6-terra",
		"gpt-5.6-luna",
		"glm-5.3",
		"minimax-m3.1-flash",
		"kimi-k3.1-pro",
		"kimi-k3.1-pro-highspeed",
		"kimi-k3",
		"grok-4.7",
		"gemini-3.8-flash",
		"gpt-6-sol",
		"gpt-6-luna",
		"gpt-6.1-sol",
		// PATCHED-BY-OPS (2026-12-15): 补齐白名单里用到的模型。
		"deepseek-v4.1-flash-1017",
	},
}
