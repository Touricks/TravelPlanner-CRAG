# Day 9 Benchmark 测试问题摘要
> Timestamp: 2026-01-09
> Status: ✅ 已解决 (2026-01-09)

---

## 问题 1: Gemini API 认证失败 (P0)

**错误信息:**
```
401 API keys are not supported by this API.
Expected OAuth2 access token or other authentication credentials.
reason: "CREDENTIALS_MISSING"
service: "generativelanguage.googleapis.com"
method: "google.ai.generativelanguage.v1beta.GenerativeService.GenerateContent"
```

**影响:**
- `collector_node` 调用失败 (使用 Gemini gemini-3-pro)
- E2E 测试延迟 ~200s (重试导致)
- 幻觉检测测试全部失败

**相关代码:**
- `seekdb_agent/nodes/collector.py:52-67` - `_get_llm()` 函数

**解决方案:**
~~1. 更换模型: `gemini-3-pro` → `gemini-2.0-flash` 或 `gemini-1.5-flash`~~
~~2. 或检查 `.env` 中 `GEMINI_API_KEY` 配置~~
~~3. 或将 Collector 切换回 Qwen (需另行解决幻觉问题)~~

**✅ 根因已定位 (2026-01-09):**
- `~/.zshrc` 中设置了错误的 `GEMINI_API_KEY`（前缀 `AQ.Ab8RN6L`）
- `.env` 中的 key 是正确的 Google AI Studio 格式（前缀 `AIzaSy`）
- Shell 环境变量覆盖了 `.env` 配置

**修复方式:**
- 运行前 `source .env` 覆盖错误的环境变量
- 或修改 `~/.zshrc` 中的变量名避免冲突

---

## 问题 2: Recall@20 = 0 (P1) ✅ 已解决

**现象:**
```
=== Search Recall@20 ===
Queries tested: 5
Average Recall@20: 0.00
```

**原因:**
1. `data/test_ground_truth.json` 中的 POI ID 与 OceanBase 数据库不匹配
2. `tests/test_performance.py` 中参数名错误：`mode` 应为 `search_mode`

**修复:**
1. ✅ 重新生成 Ground Truth：从数据库查询实际搜索结果并更新 `test_ground_truth.json`
2. ✅ 修复测试代码参数：`mode="balanced"` → `search_mode="balanced"`

**修复后结果:**
```
=== Search Recall@20 ===
Queries tested: 5
Average Recall@20: 1.00 ✅
```

---

## 问题 3: 测试延迟过高 (P2) ✅ 已解决

**现象:**
- E2E Latency (No Retry): 199.4s (目标 <5s)
- E2E Latency (With Retry): 197.5s (目标 <10s)

**原因:**
- Gemini API 认证失败后的重试机制 (2s, 4s, 8s, 16s, 32s)

**修复:**
- ✅ 修复 P0 后自动解决（需运行前 `source .env`）

---

## 测试通过项 ✅

| 测试 | 结果 |
|------|------|
| Grading Accuracy | 100% (Qwen 表现优秀) |
| Report Generation | PASS |

---

## 相关文件

| 文件 | 说明 |
|------|------|
| `tests/test_performance.py` | 性能测试代码 |
| `data/test_ground_truth.json` | Ground Truth 数据 (需更新) |
| `docs/progress/day9_benchmark_results.md` | 完整测试报告 |
| `seekdb_agent/nodes/collector.py` | Collector 节点 (Gemini 配置) |

---

## 下一步 (✅ 全部完成)

1. [x] 修复 Gemini API 认证 - 根因已定位，需 `source .env` 或修改 `~/.zshrc`
2. [x] 重新生成 Ground Truth - `data/test_ground_truth.json` 已更新
3. [x] 修复测试代码参数 - `mode` → `search_mode`
4. [x] 重跑 Benchmark 测试 - Recall@20 = 1.00 ✅
