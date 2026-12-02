## 改动内容

<!-- 一句话说明这个 PR 做了什么 -->

## 为什么

<!-- 关联 Issue、用户问题或数据缺口 -->

## 类型

- [ ] 课程数据 / 字幕 JSONL
- [ ] 采集脚本 / 数据处理
- [ ] 前端 / 页面
- [ ] API / Worker / 数据库
- [ ] 文档 / 贡献流程
- [ ] 其他

## 验证

- [ ] `python3 -m unittest discover -s tests -p "test_*.py" -v`
- [ ] `node --check app.js && node --check account.js`
- [ ] `node --test workers/guozhen-api/test/worker.test.mjs`
- [ ] `python3 tests/e2e_smoke.py`
- [ ] 手工验证（说明步骤）

## 数据类改动补充

- 平台 / 授权方式：
- 新增或修改课程数：
- 字幕条数 / 时间戳范围：
- 多分P映射（B站）：
- 抽查结果（至少 1 条字幕命中 + 跳转落点）：

## 影响范围

<!-- 是否修改公共接口、数据库字段、部署配置；调用方是否已同步 -->

## 检查清单

- [ ] 没有提交 `.env`、数据库、导出产物或 `public/`
- [ ] 免费 / 付费 / 未知状态填写正确
- [ ] 新增字段或接口已更新文档与测试
- [ ] 没有为了让测试通过而弱化已有断言
