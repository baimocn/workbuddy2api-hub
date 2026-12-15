package main

// Offline chat IDs from wb_catalog.py, excluding the virtual presets and
// default-* entries filtered by wb_classic_catalog. Never use wildcard access.
var diskChatModels = map[string][]string{
	"cn": {
		// PATCHED-BY-OPS (2026-12-15): 只保留当前实际在用的 6 个模型。
		// 原静态表是上游全量历史目录（40+ 个，deepseek-v3 / kimi-k2.5 /
		// glm-4.6 等早已淘汰），会污染面板目录与自动分流判断。
		"deepseek-v4.1-flash",
		"glm-5.3",
		"glm-5.3-flash",
		"glm-5.4",
		"hy4flash-free",
		"minimax-m4",
		"step-5",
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
