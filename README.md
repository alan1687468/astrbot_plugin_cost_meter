# astrbot_plugin_cost_meter (花多少钱了)

基于 AstrBot 核心底层 `provider_stats` 的真实 Token 用量与花费统计插件。只读数据库，安全稳定。

## ✨ 特性
- 📊 **真实统计**：精确抓取模型实际消耗的 Prompt/Cached/Output Token。
- 💰 **多模型计价**：支持为 DeepSeek、Gemini 等各大提供商自定义定价规则。
- ⏱️ **单日与月度花费**：指令一键查看今天花了多少钱、日均消耗与剩余预算。
- 🚨 **预算限额提醒**：设置 `daily_budget_cny`，达到设定比例或超额时自动在会话中提醒。

## 📥 安装
在 AstrBot 控制台插件市场中安装，或直接 clone 本仓库到 `data/plugins/` 目录。

## 💬 指令
- `/花费` 或 `花了多少`：查看今日/本月 Token 消耗与花费统计
- `/月花费`：查看本月详细账单

## ⚙️ 配置
在插件配置中可自定义：
- `daily_budget_cny`：每天预算硬上限（默认 8.0 元）
- `prices`：各模型的百万 Token 单价配置 JSON

## 📬 联系方式
- QQ：1248931591
